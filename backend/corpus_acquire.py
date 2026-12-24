"""Bounded, provider-native candidate collection; no search result grants PDF rights."""
import csv,io,os,html,re
from collections import Counter
import httpx
from backend.slr import BASE,PacedClient,require,sha,failure,canonical,doi_value
from backend.deep_discovery import read_response
from backend.corpus_search import create,MAX_ROWS,MAX_BYTES

EP="https://www.ebi.ac.uk/europepmc/webservices/rest/search"
OA="https://api.openalex.org/works"
DBLP="https://api.dblp.org/v1/search/publ/api"
S2="https://api.semanticscholar.org/graph/v1/paper/search"
AIRE="https://api.openaire.eu/graph/v3/research-products"
PROVIDERS=("Crossref","Crossref title","Europe PMC","OpenAlex","DBLP","Semantic Scholar","OpenAIRE")
PAGE=100

def work_id(value):
    if not isinstance(value,str):return None
    return value.rsplit("/",1)[-1] if re.fullmatch(r"(?:https://openalex.org/)?W[0-9]{1,20}",value) else None

def request(provider,query,lo,hi,cursor,page,oa_key,ss_key):
    date=f"from-pub-date:{lo}-01-01,until-pub-date:{hi}-12-31"
    if provider.startswith("Crossref"):
        field="title" if provider=="Crossref title" else "bibliographic"
        return BASE+"/works",{"query."+field:query,"filter":date,"rows":PAGE,"cursor":cursor,"select":"DOI,title,abstract"},{}
    if provider=="Europe PMC":
        return EP,{"query":f"({query}) AND FIRST_PDATE:[{lo}-01-01 TO {hi}-12-31]","pageSize":PAGE,
                   "cursorMark":cursor,"format":"json","resultType":"core"},{}
    if provider=="DBLP":
        return DBLP,{"q":query,"format":"json","h":PAGE,"f":page*PAGE,"c":0,"app":"AgentStudio_2.0"},{}
    if provider=="Semantic Scholar":
        require(page<10,"Semantic Scholar relevance API limit")
        return S2,{"query":query,"year":f"{lo}-{hi}","fields":"externalIds,title,abstract,year","limit":PAGE,"offset":page*PAGE},({"x-api-key":ss_key} if ss_key else {})
    if provider=="OpenAIRE":
        return AIRE,{"search":query,"type":"publication","fromPublicationYear":lo,"toPublicationYear":hi,
                     "page":page+1,"pageSize":PAGE},{}
    require(provider=="OpenAlex","Unknown search provider")
    params={"search":query,"filter":f"from_publication_date:{lo}-01-01,to_publication_date:{hi}-12-31",
            "per_page":PAGE,"select":"id,doi,title,abstract_inverted_index,publication_year,referenced_works"}
    # Public basic pagination is documented for bounded searches; only keyed
    # clients use cursor pagination past the first page.
    params.update({"cursor":cursor,"api_key":oa_key} if oa_key else {"page":page+1})
    return OA,params,{}

def parse(provider,x):
    nxt=None
    if provider.startswith("Crossref"):
        items=x["message"]["items"];nxt=x["message"].get("next-cursor");total=x["message"]["total-results"]
        extract=lambda t:((t.get("title") or [""])[0],t.get("abstract",""),t.get("DOI",""),None)
    elif provider=="Europe PMC":
        items=x["resultList"]["result"];nxt=x.get("nextCursorMark");total=x["hitCount"]
        extract=lambda t:(t.get("title",""),t.get("abstractText",""),t.get("doi",""),None)
    elif provider=="DBLP":
        h=x["result"]["hits"];items=h.get("hit",[]);total=int(h["@total"])
        def extract(t):
            v=t["info"];year=v.get("year")
            # DBLP is title-centric; an empty abstract is an explicit gap.
            return v.get("title",""),"",v.get("doi",""),int(year) if str(year).isdigit() else None
    elif provider=="Semantic Scholar":
        items=x["data"];total=x["total"]
        extract=lambda t:(t.get("title",""),t.get("abstract",""),(t.get("externalIds") or {}).get("DOI",""),None)
    elif provider=="OpenAIRE":
        items=x["results"];total=x["header"]["numFound"]
        def extract(t):
            ids={doi_value(p.get("value")) for p in (t.get("pids") or []) if isinstance(p,dict) and p.get("scheme","").lower()=="doi"}
            ids.discard(None)
            # A version-cluster with ambiguous DOI identity is retained without
            # assigning one DOI arbitrarily. Descriptions are screening metadata.
            descriptions=[d for d in (t.get("descriptions") or []) if isinstance(d,str)]
            return t.get("mainTitle",""),max(descriptions,key=len,default=""),next(iter(ids)) if len(ids)==1 else "",None
    else:
        items=x["results"];nxt=x["meta"].get("next_cursor");total=x["meta"]["count"]
        def extract(t):
            inv=t.get("abstract_inverted_index") or {}
            tokens={i:w for w,pos in inv.items() for i in pos if type(i) is int and 0<=i<5000}
            return t.get("title","")," ".join(tokens[i] for i in sorted(tokens)),t.get("doi",""),t.get("publication_year")
    require(isinstance(items,list) and len(items)<=PAGE and type(total) is int and total>=len(items),"Malformed page")
    return items,total,nxt,extract

def collect(specs,question,clients,oa_key=None,ss_key=None):
    require(isinstance(specs,list) and 1<=len(specs)<=8,"Invalid source plan")
    for s in specs:
        p,q=s["provider"],s["query"];lo,hi=s["years"];pages=s["pages"]
        require(p in PROVIDERS and p in clients and isinstance(q,str) and 3<=len(q)<=500 and type(lo) is int and type(hi) is int
                and 1900<=lo<=hi<=2100 and type(pages) is int and 1<=pages<=20 and (p!="Semantic Scholar" or pages<=10),"Invalid source plan")
    require(sum(s["pages"] for s in specs)*PAGE<=MAX_ROWS,"Corpus row budget exceeded")
    rows=[];ledger=[];bytes_estimate=0;rate_limited=set();references=Counter();seed_ids=set();seen_work_ids=set()
    for idx,s in enumerate(specs):
        p,q=s["provider"],s["query"];lo,hi=s["years"];pages=s["pages"]
        cursor="*";seen=set();cursors={cursor};offset=p in ("DBLP","Semantic Scholar","OpenAIRE") or (p=="OpenAlex" and not oa_key)
        for page in range(pages):
            entry={"source":idx,"provider":p,"query":q,"years":[lo,hi],"page":page+1,"status":"failed"}
            ledger.append(entry)
            if p in rate_limited:
                entry.update(status="failed",error_type="ProviderRateLimit",stop="provider_circuit_open")
                break
            try:
                url,params,headers=request(p,q,lo,hi,cursor,page,oa_key,ss_key)
                kwargs={"params":params,"follow_redirects":False}
                if headers:kwargs["headers"]=headers
                r=clients[p].get(url,**kwargs);entry.update(http_status=r.status_code,response_sha256=sha(r.content))
                # Never retain response bodies (they may echo credentials).
                for header in ("Retry-After","X-RateLimit-Remaining","X-RateLimit-Credits-Remaining"):
                    value=r.headers.get(header,"")
                    if value.isascii() and value.isdecimal() and len(value)<12:
                        entry.setdefault("rate_limit_headers",{})[header]=int(value)
                if r.status_code==429:
                    rate_limited.add(p)
                items,total,nxt,extract=parse(p,read_response(r))
                if p=="OpenAlex":
                    for t in items:
                        ident=work_id(t.get("id"))
                        if ident:seen_work_ids.add(ident)
                    # References of first-page results, before labels or screening.
                    if page==0:
                        for t in items[:30]:
                            ident=work_id(t.get("id"))
                            if not ident or ident in seed_ids:continue
                            seed_ids.add(ident)
                            references.update({work_id(x) for x in (t.get("referenced_works") or []) if work_id(x)})
                signature=sha(canonical(items));require(signature not in seen,"Repeated result page");seen.add(signature)
                parsed=[];filtered=0
                for t in items:
                    title,abstract,doi,year=extract(t)
                    if year is not None and not lo<=year<=hi:
                        filtered+=1;continue
                    parsed.append((str(title or "")[:1500],html.unescape(re.sub(r"<[^>]*>"," ",str(abstract or "")))[:16000],str(doi or "")))
                new_size=sum(len(v.encode()) for row in parsed for v in row)+len(parsed)*16
                if bytes_estimate+new_size>MAX_BYTES//2:
                    entry.update(status="completed",stop="storage_budget",returned=0,provider_returned=len(items),total=total,row_start=len(rows),row_end=len(rows));break
                bytes_estimate+=new_size
                entry.update(status="completed",returned=len(parsed),provider_returned=len(items),date_filtered=filtered,total=total,row_start=len(rows),row_end=len(rows)+len(parsed))
                rows.extend(parsed)
                if not items or (page*PAGE+len(items)>=total) or (offset and len(items)<PAGE):
                    entry["stop"]="exhausted";break
                if not offset:
                    require(isinstance(nxt,str) and nxt and nxt not in cursors,"Missing or repeated cursor")
                    cursor=nxt;cursors.add(cursor)
                if page+1==pages:entry["stop"]="budget"
            except Exception as exc:
                entry.update(status="failed",**failure(exc))
                if p=="OpenAlex" and isinstance(exc,TimeoutError):
                    rate_limited.add(p)
                break
    expansion={"method":"one-hop backwards citation traversal; rank by independent seed count",
               "seed_work_count":len(seed_ids),"reference_ids_seen":len(references),"limit":600,
               "available":bool(seed_ids),"requested":0,"returned":0}
    # Work IDs are derived solely from public search responses. The bounded
    # expansion preserves raw DOI and source origin records; no benchmark
    # labels, reviewed identifiers or review article seed DOI is consulted.
    if references and "OpenAlex" not in rate_limited:
        ids=sorted((w for w in references if w not in seen_work_ids),key=lambda w:(-references[w],w))[:600]
        budget=min(len(ids),MAX_ROWS-len(rows))
        ids=ids[:max(0,budget)]
        lo=min(s["years"][0] for s in specs);hi=max(s["years"][1] for s in specs)
        for start in range(0,len(ids),100):
            batch=ids[start:start+100]
            entry={"source":len(specs),"provider":"OpenAlex citation traversal","query":"ranked references",
                   "years":[lo,hi],"page":start//100+1,"status":"failed","requested_work_ids":batch}
            ledger.append(entry);expansion["requested"]+=len(batch)
            try:
                params={"filter":"openalex:"+"|".join(batch)+f",from_publication_date:{lo}-01-01,to_publication_date:{hi}-12-31",
                        "per_page":100,"select":"id,doi,title,abstract_inverted_index,publication_year"}
                if oa_key:params["api_key"]=oa_key
                r=clients["OpenAlex"].get(OA,params=params,follow_redirects=False)
                entry.update(http_status=r.status_code,response_sha256=sha(r.content))
                items,total,_,extract=parse("OpenAlex",read_response(r))
                parsed=[]
                for t in items:
                    require(work_id(t.get("id")) in batch,"Citation traversal identity mismatch")
                    title,abstract,doi,year=extract(t)
                    if type(year) is not int or not lo<=year<=hi:continue
                    parsed.append((str(title or "")[:1500],str(abstract or "")[:16000],str(doi or "")))
                new_size=sum(len(v.encode()) for row in parsed for v in row)+len(parsed)*16
                if bytes_estimate+new_size>MAX_BYTES//2:
                    entry.update(status="completed",stop="storage_budget",returned=0);break
                entry.update(status="completed",returned=len(parsed),total=total,
                             row_start=len(rows),row_end=len(rows)+len(parsed))
                rows.extend(parsed);bytes_estimate+=new_size;expansion["returned"]+=len(parsed)
            except Exception as exc:
                entry.update(**failure(exc));break
    elif references:
        expansion["stop"]="provider_rate_limited"
    require(rows,"No records collected")
    f=io.StringIO();w=csv.writer(f);w.writerow(["title","abstract","doi"]);w.writerows(rows)
    report={"ledger":ledger,"citation_expansion":expansion,"execution_complete":all(x["status"]=="completed" for x in ledger),
            "all_sources_exhausted":all(any(x["source"]==i and x.get("stop")=="exhausted" for x in ledger) for i in range(len(specs)))}
    return create(f.getvalue().encode(),"csv","Declared provider queries",question,report)

def live(specs,question):
    with httpx.Client(timeout=25,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/2.0"}) as c:
        clients={p:PacedClient(c,min_interval=2,max_cooldown=60) for p in PROVIDERS}
        clients["Crossref title"]=clients["Crossref"]
        clients["OpenAlex"]=PacedClient(c,min_interval=3,max_cooldown=120,attempts=3,retry_base=10)
        return collect(specs,question,clients,os.getenv("OPENALEX_API_KEY"),os.getenv("SEMANTIC_SCHOLAR_API_KEY"))
