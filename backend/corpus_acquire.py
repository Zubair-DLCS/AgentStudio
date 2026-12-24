"""Explicit, bounded dataset acquisition; no search result is licensed evidence."""
import csv,io,os,html,re
import httpx
from backend.slr import BASE,PacedClient,require,sha,failure,canonical
from backend.deep_discovery import read_response
from backend.corpus_search import create,MAX_ROWS

EP="https://www.ebi.ac.uk/europepmc/webservices/rest/search"
OA="https://api.openalex.org/works"
PAGE=100

def collect(specs,question,clients,oa_key=None):
    require(isinstance(specs,list) and 1<=len(specs)<=6,"Invalid source plan")
    rows=[];ledger=[]
    for s in specs:
        provider=s["provider"];query=s["query"];lo,hi=s["years"];pages=s["pages"]
        require(provider in ("Crossref","Europe PMC","OpenAlex") and provider in clients
                and isinstance(query,str) and 3<=len(query)<=500 and type(lo) is int and type(hi) is int
                and 1900<=lo<=hi<=2100 and type(pages) is int and 1<=pages<=20,"Invalid source plan")
    for idx,s in enumerate(specs):
        provider=s["provider"];query=s["query"];lo,hi=s["years"];pages=s["pages"]
        cursor="*";seen=set();cursors={cursor}
        for page in range(pages):
            entry={"source":idx,"provider":provider,"query":query,"years":[lo,hi],"page":page+1,"status":"failed"}
            ledger.append(entry)
            try:
                if provider=="Crossref":
                    url=BASE+"/works";params={"query.bibliographic":query,"filter":f"from-pub-date:{lo}-01-01,until-pub-date:{hi}-12-31",
                                               "rows":PAGE,"cursor":cursor,"select":"DOI,title,abstract"}
                elif provider=="Europe PMC":
                    url=EP;params={"query":f"({query}) AND FIRST_PDATE:[{lo}-01-01 TO {hi}-12-31]",
                                  "pageSize":PAGE,"cursorMark":cursor,"format":"json","resultType":"core"}
                else:
                    require(bool(oa_key),"OpenAlex credentials not configured")
                    url=OA;params={"search":query,"filter":f"from_publication_date:{lo}-01-01,to_publication_date:{hi}-12-31",
                                  "per_page":PAGE,"cursor":cursor,"select":"doi,title,abstract_inverted_index","api_key":oa_key}
                r=clients[provider].get(url,params=params,follow_redirects=False);entry.update(http_status=r.status_code,response_sha256=sha(r.content))
                x=read_response(r)
                if provider=="Crossref":
                    items=x["message"]["items"];nxt=x["message"].get("next-cursor");total=x["message"]["total-results"]
                    extract=lambda t:((t.get("title") or [""])[0],t.get("abstract",""),t.get("DOI",""))
                elif provider=="Europe PMC":
                    items=x["resultList"]["result"];nxt=x.get("nextCursorMark");total=x["hitCount"]
                    extract=lambda t:(t.get("title",""),t.get("abstractText",""),t.get("doi",""))
                else:
                    items=x["results"];nxt=x["meta"].get("next_cursor");total=x["meta"]["count"]
                    def extract(t):
                        inv=t.get("abstract_inverted_index") or {}
                        tokens={i:w for w,pos in inv.items() for i in pos if type(i) is int and 0<=i<5000}
                        return t.get("title","")," ".join(tokens[i] for i in sorted(tokens)),t.get("doi","")
                require(isinstance(items,list) and len(items)<=PAGE and type(total) is int and total>=len(items),"Malformed page")
                signature=sha(canonical(items));require(signature not in seen,"Repeated result page");seen.add(signature)
                parsed=[]
                for t in items:
                    title,abstract,doi=extract(t)
                    parsed.append((str(title or "")[:1500],html.unescape(re.sub(r"<[^>]*>"," ",str(abstract or "")))[:16000],doi or ""))
                require(len(rows)+len(parsed)<=MAX_ROWS,"Corpus budget exceeded")
                entry.update(status="completed",returned=len(parsed),total=total,row_start=len(rows),row_end=len(rows)+len(parsed))
                rows.extend(parsed)
                if len(items)<PAGE or (page+1)*PAGE>=total:entry["stop"]="exhausted";break
                require(isinstance(nxt,str) and nxt and nxt not in cursors,"Missing or repeated cursor")
                cursor=nxt;cursors.add(cursor)
                if page+1==pages:entry["stop"]="budget"
            except Exception as exc:
                entry.update(status="failed",**failure(exc));break
    require(rows,"No records collected")
    f=io.StringIO();w=csv.writer(f);w.writerow(["title","abstract","doi"]);w.writerows(rows)
    report={"ledger":ledger,"execution_complete":all(x["status"]=="completed" for x in ledger),
            "all_sources_exhausted":all(any(x["source"]==i and x.get("stop")=="exhausted" for x in ledger) for i in range(len(specs)))}
    return create(f.getvalue().encode(), "csv","Declared provider queries",question,report)

def live(specs,question):
    with httpx.Client(timeout=25,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/2.0"}) as c:
        clients={p:PacedClient(c,min_interval=2,max_cooldown=60) for p in ("Crossref","Europe PMC","OpenAlex")}
        return collect(specs,question,clients,os.getenv("OPENALEX_API_KEY"))
