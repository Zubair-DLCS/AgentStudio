"""Fixed, external ASReview benchmark; screening *conditional on supplied corpus*."""
import argparse,csv,hashlib,importlib.metadata,json,math,os,subprocess,tempfile
from pathlib import Path
import numpy as np
from backend.corpus_search import Document,CorpusRanker,rank_order

COMMIT="4281b4d6f842c0ba028015a81c0bbe7863bc1d69"
COHORTS={
 "hall":{"sha":"3b919799487a3b2958567a543d3ac1dd62243afcabdf5137a5f426cf42aad637","n":8911,"positive":104,"query":"software fault prediction performance software engineering defect prediction"},
 "ptsd":{"sha":"e57d89a7791b40ce4db58facc1540e6b90ff2692ae5e04daaa76a894bd92acd8","n":5782,"positive":38,"query":"posttraumatic stress disorder PTSD trajectories latent growth mixture longitudinal"},
 "virus":{"sha":"1e6c5aa8d28699f1a1d006775ec84ac22b27d684349cd45b160d894b9b865704","n":2481,"positive":120,"query":"virus metagenomics in farm animals livestock viral metagenomic sequencing"},
}
SEEDS=(17,42,123)
BATCH=20

def metrics(order,labels):
    n=len(labels); positives=int(labels.sum())
    assert len(set(order))==len(order) and all(0<=i<n for i in order)
    seen=set(order); order=list(order)+[i for i in range(n) if i not in seen]
    hit=np.cumsum(labels[order]); k=int(np.searchsorted(hit,math.ceil(.95*positives)))+1
    return {"n":n,"positive":positives,"reviewed_at_95":k,"wss_at_95":.95-k/n,
            "recall_at_10pct":float(hit[math.ceil(.1*n)-1]/positives),
            "recall_at_20pct":float(hit[math.ceil(.2*n)-1]/positives),
            "recall_at_50pct":float(hit[math.ceil(.5*n)-1]/positives)}

def run_agent(ranker,labels,prior):
    order=list(prior);seen={i:int(labels[i]) for i in prior}
    while len(order)<len(labels) and sum(seen.values())<int(labels.sum()):
        batch=ranker.rank(seen)[:BATCH]
        if not batch:break
        order.extend(batch);seen.update({i:int(labels[i]) for i in batch})
    return order

def run_asreview(path,labels,prior,seed,temp):
    import asreview
    exe=Path(os.sys.executable).with_name("asreview")
    target=temp/f"asreview-{seed}.asreview"
    cmd=[str(exe),"simulate",str(path),"-s",str(target),"-m","nb","-q","max","-b","double","-e","tfidf",
         "--prior_idx",*map(str,prior),"--seed",str(seed),"--n_instances",str(BATCH)]
    with (temp/f"asreview-{seed}.log").open("w") as log:
        subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=900)
    with asreview.open_state(target) as state:
        rows=state.get_labeled()
    ids=[int(x) for x in rows["record_id"]]
    assert len(ids)==len(set(ids)) and set(prior)<=set(ids) and all(0<=i<len(labels) for i in ids)
    assert all(int(y)==int(labels[i]) for i,y in zip(ids,rows["label"]))
    assert sum(labels[ids])==sum(labels),"ASReview did not complete positive recovery"
    return list(prior)+[i for i in ids if i not in prior]

def evaluate(name,source):
    spec=COHORTS[name];data=source.read_bytes()
    assert hashlib.sha256(data).hexdigest()==spec["sha"]
    with source.open(encoding="utf-8-sig",newline="") as f: rows=list(csv.DictReader(f))
    labels=np.array([int(r["included"]) for r in rows])
    assert len(rows)==spec["n"] and int(labels.sum())==spec["positive"] and set(labels)=={0,1}
    docs=[Document(str(i),r.get("title") or "",r.get("abstract") or "") for i,r in enumerate(rows)]
    ranker=CorpusRanker(docs,spec["query"])
    result={"cohort":name,"source_commit":COMMIT,"source_sha256":spec["sha"],"records":len(rows),"positives":int(labels.sum()),
            "scope":"screening prioritization within frozen candidate corpus, not end-to-end discovery",
            "query":spec["query"],"batch":BATCH,"asreview_version":importlib.metadata.version("asreview"),
            "sklearn_version":importlib.metadata.version("scikit-learn"),
            "bm25":metrics(rank_order(ranker.bm25),labels),"agentstudio_query":metrics(ranker.rank({}),labels),"trials":[]}
    with tempfile.TemporaryDirectory() as td:
        temp=Path(td);path=temp/"corpus.csv"
        # Fixed row identity; keep all source records, no label-based filtering.
        with path.open("w",newline="",encoding="utf-8") as f:
            w=csv.writer(f);w.writerow(["title","abstract","included"])
            for d,y in zip(docs,labels):w.writerow([d.title or "empty_document_placeholder",d.abstract,int(y)])
        for seed in SEEDS:
            rng=np.random.default_rng(seed)
            prior=[int(rng.choice(np.flatnonzero(labels==1))),int(rng.choice(np.flatnonzero(labels==0)))]
            a=run_agent(ranker,labels,prior);b=run_asreview(path,labels,prior,seed,temp)
            trial={"seed":seed,"prior_rows":prior,"agentstudio_feedback":metrics(a,labels),"asreview":metrics(b,labels)}
            result["trials"].append(trial);print(json.dumps(trial),flush=True)
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument("--cohort",choices=COHORTS,required=True);p.add_argument("--data",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();assert not a.output.exists()
    r=evaluate(a.cohort,a.data);a.output.write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
if __name__=="__main__":main()
