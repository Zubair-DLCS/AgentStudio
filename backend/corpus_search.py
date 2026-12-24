"""Corpus-first screening: all imported records retained, ranked, never auto-included.
The corpus is a declared search universe, not a claim of exhaustive global retrieval.
No model calls, provider credentials or gold labels are required to rank it.
"""
from collections import Counter
import csv, io, json, re, secrets, time
from contextlib import closing
from dataclasses import dataclass

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer, CountVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import normalize

from backend.slr import canonical, doi_value, norm, require, sha, validate_protocol
from backend.storage import connect

VERSION="corpus-v2"
MAX_ROWS=20000
MAX_BYTES=30_000_000
BATCH=20

@dataclass(frozen=True)
class Document:
    id: str
    title: str
    abstract: str
    doi: str | None = None


def sanitize(s, limit):
    return str(s or "").replace("\x00"," ")[:limit].strip()


def export_rows(data, fmt):
    require(isinstance(data,bytes) and 0<len(data)<=MAX_BYTES,"Invalid upload size")
    text=data.decode("utf-8-sig")
    rows=[]
    if fmt=="csv":
        reader=csv.DictReader(io.StringIO(text))
        columns={str(k).strip().lower():k for k in (reader.fieldnames or [])}
        require("title" in columns or "abstract" in columns or "document title" in columns,
                "CSV requires title or abstract column")
        def field(row,*names):
            return next((row.get(columns[n]) for n in names if n in columns and row.get(columns[n])), "")
        for row in reader:
            rows.append((field(row,"title","document title"),field(row,"abstract"),field(row,"doi","digital object identifier")))
            require(len(rows)<=MAX_ROWS,"Too many records")
    elif fmt=="ris":
        fields={};tag=None
        for line in text.splitlines():
            m=re.match(r"^([A-Z0-9]{2})  - ?(.*)$",line)
            if not m:
                if tag in ("AB","N2","TI","T1"):fields[tag]=fields.get(tag,"")+" "+line
                continue
            tag,value=m.groups()
            if tag=="TY":
                require(not fields,"Nested RIS record")
            if tag=="ER":
                rows.append((fields.get("TI",fields.get("T1","")),fields.get("AB",fields.get("N2","")),fields.get("DO","")))
                require(len(rows)<=MAX_ROWS,"Too many records")
                fields={};tag=None
            else:fields[tag]=value
        require(not fields,"Unterminated RIS record")
    else:raise ValueError("Unsupported format")
    require(rows,"No records")
    return rows

def merge_rows(rows):
    # Preserve every origin; only exact normalized DOI permits a merge.
    result=[];seen={};duplicates=[];field_sources={}
    for i,(title,abstract,d) in enumerate(rows):
        d=doi_value(d); title=sanitize(title,1500);abstract=sanitize(abstract,16000)
        if d and d in seen:
            j=seen[d];old=result[j]
            duplicates.append({"row":i,"duplicate_of":int(old.id)})
            # Fill gaps, not overwrite conflicting nonempty metadata.
            if not old.title and title:field_sources[old.id]["title"]=i
            if not old.abstract and abstract:field_sources[old.id]["abstract"]=i
            result[j]=Document(old.id,old.title or title,old.abstract or abstract,d)
            continue
        if d:seen[d]=len(result)
        result.append(Document(str(i),title,abstract,d))
        field_sources[str(i)]={"title":i if title else None,"abstract":i if abstract else None}
    return result,duplicates,field_sources

def parse_export(data,fmt):
    rows=export_rows(data,fmt)
    docs,duplicates,_=merge_rows(rows)
    return docs,duplicates,len(rows)


def _vectorize(docs, query):
    # Repeated title supplies modest field weighting; no reviewer labels in fit.
    texts=[(d.title+" "+d.title+" "+d.abstract).strip() or "empty_document_placeholder" for d in docs]
    word=TfidfVectorizer(ngram_range=(1,2),min_df=1,max_features=100000,
                         sublinear_tf=True,stop_words="english",dtype=np.float32)
    char=TfidfVectorizer(analyzer="char_wb",ngram_range=(3,5),min_df=1,max_features=100000,
                         sublinear_tf=True,dtype=np.float32)
    try: w=word.fit_transform(texts)
    except ValueError:
        word.set_params(stop_words=None);w=word.fit_transform(["empty_document_placeholder "+t for t in texts])
    c=char.fit_transform([t or "empty" for t in texts])
    x=normalize(hstack([w,c*.5],format="csr"))
    q=normalize(hstack([word.transform([query]),char.transform([query])*.5],format="csr"))
    scores=(x @ q.T).toarray().ravel()
    return x,scores


def bm25(docs,query):
    texts=[d.title+" "+d.abstract for d in docs]
    v=CountVectorizer(stop_words="english")
    try:m=v.fit_transform(texts).tocsc()
    except ValueError:return np.zeros(len(docs))
    lengths=np.asarray(m.sum(axis=1)).ravel()
    denom=1.2*(.25+.75*lengths/max(1,lengths.mean()))
    scores=np.zeros(len(docs))
    for j in v.transform([query]).indices:
        col=m[:,j].tocoo();df=col.nnz
        scores[col.row]+=np.log(1+(len(docs)-df+.5)/(df+.5))*(2.2*col.data)/(col.data+denom[col.row])
    return scores


def rank_order(scores, excluded=()):
    idx=np.arange(len(scores)); order=np.lexsort((idx,-scores))
    excluded=set(excluded)
    return [int(i) for i in order if int(i) not in excluded]


class CorpusRanker:
    """Deterministic ranking + supervised feedback; no automatic inclusion."""
    def __init__(self, docs, question):
        require(0<len(docs)<=MAX_ROWS and isinstance(question,str) and 5<=len(question)<=1500,"Invalid corpus/question")
        self.docs=docs
        self.x,self.query_score=_vectorize(docs,question)
        self.bm25=bm25(docs,question)
        self.lexical=self._rrf(self.query_score)+self._rrf(self.bm25)

    @staticmethod
    def _rrf(scores):
        order=rank_order(scores); out=np.zeros(len(scores))
        out[order]=1/(61+np.arange(len(scores)))
        return out

    def rank(self, decisions):
        require(all(type(i) is int and 0<=i<len(self.docs) and type(v) is int and v in (0,1)
                    for i,v in decisions.items()),"Invalid feedback")
        if len(set(decisions.values()))<2:
            return rank_order(self.lexical,decisions)
        ids=sorted(decisions);labels=[decisions[i] for i in ids]
        # Training contains only explicitly supplied/revealed decisions.
        clf=LogisticRegression(C=10,class_weight="balanced",solver="liblinear",random_state=0,max_iter=300)
        clf.fit(self.x[ids],labels)
        probability=clf.decision_function(self.x)
        pos=[i for i in ids if decisions[i]==1]
        centroid=np.asarray(self.x[pos].mean(axis=0)).ravel()
        similarity=np.asarray(self.x @ centroid).ravel()
        # Rank fusion rather than uncalibrated probability/lexical arithmetic.
        score=self._rrf(probability)*3+self._rrf(similarity)+self.lexical*.25
        return rank_order(score,decisions)


def _db():
    db=connect()
    db.execute("""CREATE TABLE IF NOT EXISTS corpus_projects (
        id TEXT PRIMARY KEY, created REAL NOT NULL, source TEXT NOT NULL,
        question TEXT NOT NULL, manifest TEXT NOT NULL, documents TEXT NOT NULL,
        decisions TEXT NOT NULL)""")
    return db


def _key(token):
    require(isinstance(token,str) and re.fullmatch(r"[0-9a-f]{64}",token),"Invalid project token")
    return sha(token)


def create(data,fmt,source,question,acquisition=None):
    return create_many([(data,fmt,source)],question,acquisition)

def create_many(exports,question,acquisition=None):
    require(isinstance(question,str) and 5<=len(question)<=1500 and isinstance(exports,list)
            and 1<=len(exports)<=10 and sum(len(x[0]) for x in exports)<=MAX_BYTES,"Invalid corpus/question")
    raw=[];inputs=[]
    for data,fmt,source in exports:
        require(isinstance(source,str) and 1<=len(source)<=500,"Invalid source")
        rows=export_rows(data,fmt)
        inputs.append({"source":source,"format":fmt,"sha256":sha(data),"row_start":len(raw),"row_end":len(raw)+len(rows)})
        raw.extend(rows)
        require(len(raw)<=MAX_ROWS,"Too many records")
    docs,duplicates,field_sources=merge_rows(raw)
    rows=[d.__dict__ for d in docs]
    manifest={"version":VERSION,"source":inputs[0]["source"] if len(inputs)==1 else "Multiple exports",
              "input_sha256":inputs[0]["sha256"] if len(inputs)==1 else sha(canonical(inputs)),
              "inputs":inputs,"corpus_sha256":sha(canonical(rows)),
              "records_imported":len(raw),"unique_records":len(rows),"duplicate_rows":duplicates,
              "metadata_field_sources":field_sources,"missing_text":sum(not d.title and not d.abstract for d in docs),
              "missing_abstract":sum(not d.abstract for d in docs),"missing_doi":sum(not d.doi for d in docs),
              "search_universe":"user_supplied_export","global_coverage_verified":False}
    if acquisition is not None:
        manifest["acquisition"]=acquisition
        manifest["search_universe"]="bounded_provider_search"
    # Hash metadata provenance separately from normalized screening records.
    manifest["manifest_sha256"]=sha(canonical(manifest))
    token=secrets.token_hex(32)
    with closing(_db()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        require(db.execute("SELECT count(*) FROM corpus_projects").fetchone()[0]<50,"Corpus storage full")
        db.execute("INSERT INTO corpus_projects VALUES(?,?,?,?,?,?,?)",(_key(token),time.time(),manifest["source"],question,
            canonical(manifest),canonical(rows),"{}"))
    return token,manifest

def read(token):
    with closing(_db()) as db:
        row=db.execute("SELECT question,manifest,documents,decisions FROM corpus_projects WHERE id=?",(_key(token),)).fetchone()
    if row is None:raise KeyError("Unknown project")
    question,manifest,docs,decisions=row
    docrows=json.loads(docs);m=json.loads(manifest)
    require(sha(canonical(docrows))==m["corpus_sha256"],"Corpus integrity mismatch")
    if "manifest_sha256" in m:
        require(sha(canonical({k:v for k,v in m.items() if k!="manifest_sha256"}))==m["manifest_sha256"],"Manifest integrity mismatch")
    return question,m,[Document(**d) for d in docrows],json.loads(decisions)


def next_batch(token,limit=20):
    require(type(limit) is int and 1<=limit<=100,"Invalid batch size")
    question,manifest,docs,decisions=read(token)
    by_id={d.id:i for i,d in enumerate(docs)}
    ranker=CorpusRanker(docs,question)
    feedback={by_id[k]:v["label"] for k,v in decisions.items()}
    ids=ranker.rank(feedback)[:limit]
    return {"manifest":manifest,"reviewed":len(decisions),"remaining":len(docs)-len(decisions),
            "records":[docs[i].__dict__ for i in ids],"automatic_exclusion":False}


def decide(token,record_id,label,reason):
    require(type(label) is int and label in (0,1) and isinstance(reason,str) and 1<=len(reason.strip())<=1000,"Invalid reviewer decision")
    with closing(_db()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT documents,decisions FROM corpus_projects WHERE id=?",(_key(token),)).fetchone()
        if row is None:raise KeyError("Unknown project")
        docs,decisions=json.loads(row[0]),json.loads(row[1])
        require(record_id in {d["id"] for d in docs} and record_id not in decisions,"Unknown or already reviewed record")
        decisions[record_id]={"label":label,"reason":reason,"decided_at":time.time()}
        db.execute("UPDATE corpus_projects SET decisions=? WHERE id=?",(canonical(decisions),_key(token)))


def evidence_provenance(token,record_ids,protocol):
    question,manifest,docs,decisions=read(token)
    require(isinstance(record_ids,list) and 1<=len(record_ids)<=20 and len(set(record_ids))==len(record_ids),"Invalid selection")
    by_id={d.id:d for d in docs}
    require(all(k in by_id and by_id[k].doi and decisions.get(k,{}).get("label")==1 for k in record_ids),
            "Select explicit positive decisions with DOI only")
    require(protocol.get("research_question")==question,"Evidence question must match corpus question")
    p=validate_protocol(dict(protocol,queries=[],seed_dois=[by_id[k].doi for k in record_ids]))
    provenance={"corpus_sha256":manifest["corpus_sha256"],"manifest_sha256":manifest.get("manifest_sha256"),
                "decisions_sha256":sha(canonical(decisions)),"selected":[{"record_id":k,"doi":by_id[k].doi} for k in record_ids]}
    return p,provenance

def followup(token,record_ids,protocol):
    return evidence_provenance(token,record_ids,protocol)[0]

def delete(token):
    with closing(_db()) as db,db:
        return db.execute("DELETE FROM corpus_projects WHERE id=?",(_key(token),)).rowcount==1
