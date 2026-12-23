"""High-recall, bounded discovery ledger. Never downloads or accepts papers.
Concept blocks, domain routes, interleaved pagination, candidate ranking,
and verified-source backward citation traversal. No model or gold labels.
"""
import argparse
from collections import defaultdict
from fractions import Fraction
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit

import httpx
from backend.deep_discovery import read_response, verify as strict_verify
from backend.slr import (BASE, VERSION, PacedClient, canonical, doi_value, failure,
                         phrase_in, require, sha, validate_protocol)

SCHEMA = "agentstudio-discovery-v5"
DOMAINS = ("computing", "medicine", "environment", "general")
ROWS, PAGES, VERIFY_LIMIT, GRAPH_SEEDS, GRAPH_EDGES, GRAPH_VERIFY = 50, 3, 60, 3, 25, 20
EP = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
DBLP = "https://api.dblp.org/v1/search/publ/api"
ENGINE_VERSION = "5.3"
REVIEW = re.compile(r"\b(review|survey|meta[- ]analysis|mapping study|bibliometric)\b", re.I)
NOTICE = ("Candidate discovery, not a completed systematic review. Unverified records, unknown eligibility, "
          "and unavailable metadata remain explicit. No PDF permission or evidence is inferred.")

def checked_plan(plan):
    # Validate the inherited screening fields without executing a legacy query.
    require(isinstance(plan,dict) and isinstance(plan.get("eligibility"),dict), "Invalid eligibility")
    legacy = plan["eligibility"]
    require(legacy.get("protocol")==VERSION and legacy.get("queries")==[] and legacy.get("seed_dois")==[], "No hidden query or seed")
    temp = dict(legacy, queries=[{"query":"concept validation","rows":1}])
    validate_protocol(temp)
    return validate_shape(plan)

def validate_shape(plan):
    require(set(plan) == {"schema","domain","blocks","eligibility","blocked_graph_dois"}
            and plan["schema"] == SCHEMA and plan["domain"] in DOMAINS, "Invalid discovery plan")
    blocks = plan["blocks"]
    require(isinstance(blocks,list) and 2 <= len(blocks) <= 3 and all(
        isinstance(b,list) and 1 <= len(b) <= 4 and all(isinstance(t,str) and
        2 <= len(t) <= 70 and t[0].isalnum() and all(c.isalnum() or c in " -" for c in t) and t == t.strip() for t in b)
        and len(set(t.lower() for t in b))==len(b) for b in blocks), "Invalid concept blocks")
    excluded=plan["blocked_graph_dois"]
    require(isinstance(excluded,list) and len(excluded)<=10 and len(set(excluded))==len(excluded)
            and all(isinstance(d,str) and doi_value(d)==d for d in excluded), "Invalid graph exclusions")
    return plan

def lanes(plan):
    checked_plan(plan)
    blocks=plan["blocks"]
    # The first block denotes the central topic; later blocks refine it.
    # Alternate synonyms and deliberately relax secondary outcomes in some
    # lanes. This improves diversity without reading labels or hit text.
    primary=tuple(b[0] for b in blocks)
    first_alt=tuple(b[min(1,len(b)-1)] for b in blocks)
    text=" ".join(primary); alternate=" ".join(first_alt)
    boolean=" AND ".join("TITLE_ABS:("+" OR ".join('"'+t+'"' for t in b)+")" for b in blocks)
    core="TITLE_ABS:("+" OR ".join('"'+t+'"' for t in blocks[0])+")"
    native=("DBLP",text) if plan["domain"]=="computing" else ("Europe PMC",boolean)
    raw=[("Crossref title",text),native,("Crossref bibliographic",alternate)]
    # Deep lanes cover alternative outcomes and the topic without an outcome
    # term. A sparse title is not sufficient evidence of exclusion.
    raw += [("Crossref title",blocks[0][0]),("Crossref title",blocks[0][min(1,len(blocks[0])-1)]),
            ("Crossref bibliographic"," ".join([blocks[0][-1],*primary[1:]])),
            ("Crossref bibliographic"," ".join([*primary[:-1],blocks[-1][-1]]))]
    raw += [("DBLP",alternate) if plan["domain"]=="computing" else ("Europe PMC",core)]
    return [{"provider":p,"query":q} for p,q in list(dict.fromkeys(raw))[:8]]

def request(lane, years, page, cursor=None):
    p,q=lane["provider"],lane["query"]
    lo,hi=years
    if p.startswith("Crossref "):
        field=p.split()[-1]
        return BASE+"/works",{"query."+field:q,"rows":ROWS,"offset":page*ROWS,
            "filter":f"from-pub-date:{lo}-01-01,until-pub-date:{hi}-12-31",
            "select":"DOI,title,published,type"}
    if p=="DBLP":
        return DBLP,{"q":q,"format":"json","h":ROWS,"f":page*ROWS,"c":0,"app":"AgentStudio_0.9.2"}
    require(p=="Europe PMC","Invalid lane")
    return EP,{"query":f"({q}) AND FIRST_PDATE:[{lo}-01-01 TO {hi}-12-31]",
               "pageSize":ROWS,"format":"json","resultType":"lite","cursorMark":cursor or "*"}

def parse_page(provider, r):
    x=read_response(r)
    cursor=None
    if provider.startswith("Crossref "):
        m=x["message"]; rows=m["items"]; total=m["total-results"]
        def extract(v):
            ts=v.get("title") or []
            return v.get("DOI"),ts[0] if isinstance(ts,list) and ts else ""
    elif provider=="Europe PMC":
        rows=x["resultList"]["result"];total=x["hitCount"];cursor=x.get("nextCursorMark")
        def extract(v):return v.get("doi"),v.get("title","")
    elif provider=="DBLP":
        h=x["result"]["hits"]; rows=h.get("hit",[]); total=int(h["@total"])
        def extract(v):
            info=v.get("info",{})
            return info.get("doi"),info.get("title","")
    else:
        raise ValueError("Invalid provider")
    require(isinstance(rows,list) and len(rows)<=ROWS and all(isinstance(v,dict) for v in rows)
            and type(total) is int and total>=len(rows), "Malformed search page")
    out=[]
    for row in rows:
        d,t=extract(row)
        out.append((doi_value(d),t[:500] if isinstance(t,str) else ""))
    return out,total,cursor

def add(records, d, title, origin):
    if not d:return
    r=records.setdefault(d,{"doi":d,"titles":[],"origins":[],"status":"unverified_candidate"})
    if title and title not in r["titles"] and len(r["titles"])<3:r["titles"].append(title)
    r["origins"].append(origin)

def concept_count(title, blocks):
    return sum(any(phrase_in(title,t) for t in b) for b in blocks)

def ranked(records,blocks):
    def key(r):
        coverage=max([concept_count(t,blocks) for t in r["titles"]] or [0])
        best={}
        for o in r["origins"]:
            if o["kind"]=="search":
                # Crossref title and bibliographic are one registry.
                p=o["provider"].split()[0] if o["provider"].startswith("Crossref") else o["provider"]
                rank=o["page"]*ROWS+o["rank"]
                best[p]=min(best.get(p,rank),rank)
        score=sum((Fraction(1,61+n) for n in best.values()),Fraction())
        return (-coverage,-score,r["doi"])
    return sorted(records.values(),key=key)

def verification_order(ordered, lanes):
    """Half topical rank; half round-robin lane rank, then fill any remainder."""
    ids=[r["doi"] for r in ordered[:VERIFY_LIMIT//2]]
    seen=set(ids)
    pools=[]
    for i in range(len(lanes)):
        entries=[]
        for row in ordered:
            ranks=[o["page"]*ROWS+o["rank"] for o in row["origins"]
                   if o["kind"]=="search" and o["lane"]==i]
            if ranks:entries.append((min(ranks),row["doi"]))
        pools.append(iter(sorted(entries)))
    while len(ids)<VERIFY_LIMIT and pools:
        live=[]
        for pool in pools:
            for _,d in pool:
                if d not in seen:
                    ids.append(d);seen.add(d);live.append(pool)
                    break
            if len(ids)==VERIFY_LIMIT:break
        pools=live
    for row in ordered:
        if len(ids)>=VERIFY_LIMIT:break
        if row["doi"] not in seen:ids.append(row["doi"]);seen.add(row["doi"])
    return ids


def alias_target(response):
    """Accept only a registry work endpoint, never a publisher/foreign redirect."""
    location = response.headers.get("location")
    target = None
    if location:
        u = urlsplit(location)
        require((not u.scheme and not u.netloc) or
                (u.scheme == "https" and u.netloc == "api.crossref.org"),
                "Untrusted registry redirect")
        require(not u.query and not u.fragment, "Unexpected redirect parameters")
        match = re.fullmatch(r"/(?:v1/)?works/(.+)", u.path)
        require(match is not None, "Invalid registry redirect route")
        target = doi_value(unquote(match.group(1)))
        require(target is not None, "Invalid redirect DOI")
    # Some Crossref 301 responses include the prime record in the body.
    if response.content and len(response.content) <= 8_000_000:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict) and isinstance(body.get("message"), dict):
            body_doi = doi_value(body["message"].get("DOI"))
            if body_doi:
                require(target is None or target == body_doi, "Conflicting redirect DOI")
                target = body_doi
    require(target is not None, "Missing registry alias target")
    return target


def registry_lookup(doi, client):
    """Return exact response and explicit permanent alias evidence, if any.
    Requests are rebuilt against the trusted registry, never blindly followed.
    No change to production PDF, screening or exact-identity gates.
    """
    require(doi_value(doi) == doi, "Invalid DOI")
    current = doi
    seen = {doi}
    chain = []
    for _ in range(4):
        # Enforce no automatic redirects even when the caller enables them.
        r = client.get(BASE + "/works/" + quote(current, safe="/"), follow_redirects=False)
        if r.status_code not in (301, 308):
            item = read_response(r)["message"]
            require(doi_value(item.get("DOI")) == current, "Registry DOI mismatch")
            return item, r, chain
        target = alias_target(r)
        require(target not in seen, "Registry alias cycle")
        require(len(chain) < 3, "Registry alias hop budget exceeded")
        chain.append({"requested_doi":current,"target_doi":target,
                      "http_status":r.status_code,"response_sha256":sha(r.content),
                      "location_sha256":sha(r.headers.get("location",""))})
        seen.add(target)
        current = target
    raise ValueError("Registry alias hop budget exceeded")


def verify(doi, protocol, client):
    result = strict_verify(doi, protocol, client)
    if result.get("http_status") not in (301, 308) or doi.startswith("10.48550/arxiv."):
        return result
    try:
        item, r, chain = registry_lookup(doi, client)
        require(chain and doi_value(item.get("DOI")) != doi, "Alias not independently confirmed")
        titles = item.get("title")
        require(isinstance(titles,list) and titles and isinstance(titles[0],str)
                and titles[0].strip(), "Missing canonical title")
        return {"status":"metadata_alias_review_required",
                "reason":"registry_alias_requires_identity_review",
                "alias_resolution":{"canonical_doi":doi_value(item["DOI"]),
                                    "chain":chain,"canonical_response_sha256":sha(r.content)}}
    except Exception as exc:
        return {"status":"metadata_unavailable","alias_attempt":True,**failure(exc)}


def references(seed, client):
    r=client.get(BASE+"/works/"+quote(seed,safe="/"))
    m=read_response(r)["message"]
    require(doi_value(m.get("DOI"))==seed,"Reference source identity mismatch")
    rows=m.get("reference",[])
    require(isinstance(rows,list) and len(rows)<=10000 and all(isinstance(x,dict) for x in rows),"Malformed references")
    ids=list(dict.fromkeys(d for row in rows if (d:=doi_value(row.get("DOI"))) and d!=seed))
    return ids[:GRAPH_EDGES],{"response_sha256":sha(r.content),"available_dois":len(ids),"truncated":len(ids)>GRAPH_EDGES}

def discover(plan,clients,notify=lambda *_:None, *, strategy=None):
    checked_plan(plan)
    ls=strategy.lanes(plan) if strategy else lanes(plan); p=plan["eligibility"]; years=p["year_range"]
    pages=strategy.pages if strategy else PAGES
    records={}; searches=[]; inactive=set(); cursors={}; signatures=defaultdict(set)
    first150=set()
    # Interleave all lanes before any gets a second page. Preserve short pages,
    # repeat detection, raw row counts, and failures rather than resampling.
    for page in range(pages):
        for i,l in enumerate(ls):
            if i in inactive:continue
            provider=l["provider"]; client=clients["Crossref"] if provider.startswith("Crossref") else clients[provider]
            url,params=(strategy.request if strategy else request)(l,years,page,cursors.get(i))
            log={"lane":i,"provider":provider,"page":page,"params":params,"requested":ROWS,"returned":0,"status":"failed"}
            searches.append(log)
            notify("search",f"{provider} lane {i+1}, page {page+1}")
            try:
                r=client.get(url,params=params)
                log.update(http_status=r.status_code,
                           response_content_type=r.headers.get("content-type","")[:100],
                           response_sha256=sha(r.content))
                rows,total,cursor=(strategy.parse if strategy else parse_page)(provider,r)
                sig=sha(canonical([d for d,t in rows]))
                require(sig not in signatures[i],"Repeated search page")
                signatures[i].add(sig)
                log.update(status="completed",returned=len(rows),total=total,response_sha256=sha(r.content),
                           invalid_dois=sum(d is None for d,t in rows))
                feature_body=r.json() if strategy else None
                for rank,(d,t) in enumerate(rows):
                    origin={"kind":"search","provider":provider,"lane":i,"page":page,"rank":rank,
                            "response_sha256":log["response_sha256"]}
                    if strategy:origin.update(strategy.features(provider,feature_body,rank,t,plan["blocks"]))
                    add(records,d,t,origin)
                    if page==0 and i<3 and d:first150.add(d)
                if len(rows)<ROWS or (page+1)*ROWS>=total:
                    inactive.add(i);log["stop"]="exhausted_or_short_page"
                elif provider=="Europe PMC":
                    if not isinstance(cursor,str) or not cursor or cursor==cursors.get(i):
                        log.update(status="failed",error_type="MissingOrRepeatedCursor");inactive.add(i)
                    else:cursors[i]=cursor
            except Exception as exc:
                log.update(status="failed",**failure(exc));inactive.add(i)
    pregraph=set(records)
    ordered=(strategy.ranked if strategy else ranked)(records,plan["blocks"])
    initial_ids=verification_order(ordered,ls)
    for i,d in enumerate(initial_ids):
        notify("verify",f"{i+1}/{len(initial_ids)}")
        records[d].update(verify(d,p,clients["Crossref"]))
    graph=[]; seeds=[]
    blocked=set(plan["blocked_graph_dois"])
    for d in initial_ids:
        r=records[d]; title=r.get("metadata",{}).get("title","")
        if (r["status"]=="retrieval_deferred" and d not in blocked and not REVIEW.search(title)
                and (strategy.graph_eligible(r,plan["blocks"]) if strategy else concept_count(title,plan["blocks"])==len(plan["blocks"]))
                and not d.startswith("10.48550/arxiv.")):
            seeds.append(d)
            if len(seeds)==GRAPH_SEEDS:break
    graph_new=[]
    for d in seeds:
        log={"seed":d,"status":"failed"};graph.append(log)
        try:
            targets,info=references(d,clients["Crossref"])
            log.update(info,status="completed",selected=len(targets))
            for rank,target in enumerate(targets):
                if target not in records:graph_new.append(target)
                add(records,target,"",{"kind":"reference","seed":d,"rank":rank,"response_sha256":info["response_sha256"]})
        except Exception as exc:log.update(**failure(exc))
    for d in graph_new[:GRAPH_VERIFY]:
        notify("graph_verify",d)
        records[d].update(verify(d,p,clients["Crossref"]))
    unavailable=sum(r["status"]=="metadata_unavailable" for r in records.values())
    return {"schema":SCHEMA,"engine_version":strategy.version if strategy else ENGINE_VERSION,"plan":plan,"plan_sha256":sha(canonical(plan)),"lane_sha256":sha(canonical(ls)),"notice":NOTICE,
            "budget":{"rows_per_page":ROWS,"pages_per_lane":pages,"lanes":len(ls),
                      "nominal_search_rows":len(ls)*ROWS*pages,"initial_exact":VERIFY_LIMIT,
                      "graph_seeds":GRAPH_SEEDS,"graph_edges_per_seed":GRAPH_EDGES,"graph_exact":GRAPH_VERIFY},
            "lanes":ls,"searches":searches,"matched_budget_dois":sorted(first150),
            "search_candidate_dois":sorted(pregraph),"initial_verified_attempts":initial_ids,
            "graph_seeds":seeds,"graph_searches":graph,"graph_new_dois":graph_new,
            "records":list(records.values()),"metadata_unavailable":unavailable,
            "metadata_aliases":[dict(doi=r["doi"],**r["alias_resolution"]) for r in records.values()
                                if r["status"]=="metadata_alias_review_required"],
            "metadata_failures":[{"doi":r["doi"],"error_type":r.get("error_type"),"http_status":r.get("http_status")}
                                 for r in records.values() if r["status"]=="metadata_unavailable"],
            "execution_complete":all(s["status"]=="completed" for s in searches+graph) and not unavailable,
            "review_ready":False}

def run_live(plan,notify=lambda *_:None):
    with httpx.Client(timeout=20,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.9"}) as c:
        clients={p:PacedClient(c,max_cooldown=60) for p in ("Crossref","Europe PMC","DBLP")}
        return discover(plan,clients,notify)

def followup(report,dois):
    # Treat a submitted report as untrusted. Downstream legacy run always
    # independently verifies exact DOI, screening and licensing again.
    p=checked_plan(report["plan"])["eligibility"]
    require(report["plan_sha256"]==sha(canonical(report["plan"])),"Changed discovery plan")
    allowed={r["doi"] for r in report["records"] if r["status"]=="retrieval_deferred"
             and r.get("metadata",{}).get("doi")==r["doi"]}
    require(isinstance(dois,list) and 1<=len(dois)<=20 and len(set(dois))==len(dois)
            and all(d in allowed for d in dois),"Select verified candidates only")
    return validate_protocol(dict(p,seed_dois=dois))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    require(a.plan.stat().st_size<=64000 and not a.output.exists(),"Invalid plan or output exists")
    report=run_live(json.loads(a.plan.read_bytes()),lambda stage,msg:print(stage,msg,flush=True))
    a.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({"plan_sha256":report["plan_sha256"],"candidates":len(report["records"]),
                      "execution_complete":report["execution_complete"]}),flush=True)
    if not report["execution_complete"]:raise SystemExit(1)

if __name__=="__main__": main()
