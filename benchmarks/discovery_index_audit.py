"""Post-hoc identifier and query-index diagnostic; never used for discovery.

Uses known relevant identifiers deliberately. Exact title probes are oracle
diagnostics, not retrieval results, and must never be added to the search pool.
"""
import argparse
from collections import Counter
import html
import json
from pathlib import Path
import re
from urllib.parse import quote

import httpx
from backend import discovery_v5 as v5
from backend.deep_discovery import read_response
from backend.slr import BASE, PacedClient, canonical, doi_value, failure, norm, require, sha
from benchmarks.discovery_v5 import COHORT, checked_labels, plan
from benchmarks.published_review_discovery import DATASET_COMMIT
from benchmarks.doi_corrections import RECONCILIATION

PROBE_COUNT=12
NOTICE=("Post-hoc oracle diagnostic of previously evaluated public DOI positives. "
        "Exact identifiers and titles intentionally used ONLY in this diagnostic; "
        "no probe is genuine discovery. A missed title match is not proof of index absence.")

def registry_record(doi, client, p):
    x,r,chain=v5.registry_lookup(doi,client)
    titles=x.get("title")
    require(isinstance(titles,list) and titles and isinstance(titles[0],str) and titles[0].strip(),
            "Missing exact title")
    title=html.unescape(titles[0])
    abstract=x.get("abstract","")
    abstract=html.unescape(re.sub(r"<[^>]*>"," ",abstract)) if isinstance(abstract,str) else ""
    years=x.get("published",{}).get("date-parts",[[]])
    year=years[0][0] if years and years[0] else None
    lo,hi=p["eligibility"]["year_range"]
    return {"doi":doi,"status":"alias_resolved" if chain else "registered",
            "canonical_doi":doi_value(x["DOI"]),"alias_chain":chain,"title":title[:500],"year":year,
            "date_in_range":type(year) is int and lo<=year<=hi,
            "type":x.get("type"),"type_eligible":x.get("type") in p["eligibility"]["eligible_types"],
            "abstract_present":bool(abstract.strip()),
            "title_block_count":v5.concept_count(title,p["blocks"]),
            "title_abstract_block_count":v5.concept_count(title+" "+abstract,p["blocks"]),
            "response_sha256":sha(r.content)}

def alternate_registry(doi, clients):
    """Diagnostic only; never inject exact benchmark DOI into discovery."""
    out=[]
    for provider,url in (("DataCite","https://api.datacite.org/dois/"+quote(doi,safe="/")),
                         ("Crossref agency",BASE+"/works/"+quote(doi,safe="/")+"/agency")):
        if provider not in clients:continue
        log={"provider":provider,"status":"unavailable"}
        try:
            r=clients[provider].get(url,follow_redirects=False)
            log.update(http_status=r.status_code,response_sha256=sha(r.content))
            body=read_response(r)
            if provider=="DataCite":
                data=body["data"];attrs=data["attributes"]
                require(doi_value(data["id"])==doi_value(attrs["doi"])==doi
                        and attrs["state"]=="findable","Alternate registry identity mismatch")
                title=attrs["titles"][0]["title"]
                require(isinstance(title,str) and title.strip(),"Missing title")
                log.update(status="exact_index_match",title=title[:500])
            else:
                item=body["message"]
                require(doi_value(item["DOI"])==doi,"Agency identity mismatch")
                log.update(status="agency_identified",agency=item["agency"]["id"])
        except Exception as exc:log.update(**failure(exc))
        out.append(log)
    if "DOI resolver" in clients:
        log={"provider":"DOI resolver","status":"unavailable"}
        try:
            r=clients["DOI resolver"].get("https://doi.org/"+quote(doi,safe="/"),follow_redirects=False)
            log.update(http_status=r.status_code,response_sha256=sha(r.content))
            # A gateway 404 is not proof of non-registration.
            if r.status_code==404 and "doi not found" in r.text.casefold() and doi.casefold() in r.text.casefold():
                log["status"]="resolver_confirmed_not_found"
            elif r.status_code in (301,302,303,307,308) and r.headers.get("location"):
                log.update(status="resolver_redirect_available",location_sha256=sha(r.headers["location"]))
        except Exception as exc:log.update(**failure(exc))
        out.append(log)
    return out


def title_probe(row,client,provider):
    # Never send markup, provider syntax or unbounded arbitrary titles.
    query=" ".join(norm(row["title"]).split()[:14])[:220]
    if not query:return {"doi":row["doi"],"status":"no_title"}
    lane={"provider":provider,"query":query}
    url,params=v5.request(lane,[1900,2100],0)
    if provider.startswith("Crossref"):
        params["rows"]=10;params.pop("filter")
    else:params["h"]=10
    log={"doi":row["doi"],"provider":provider,"status":"failed"}
    try:
        r=client.get(url,params=params)
        log.update(http_status=r.status_code,response_content_type=r.headers.get("content-type","")[:100],
                   response_sha256=sha(r.content))
        rows,total,_=v5.parse_page(provider,r)
        require(len(rows)<=10,"Probe row budget exceeded")
        matches=[i+1 for i,(d,t) in enumerate(rows) if d==row["doi"]]
        log.update(status="matched" if matches else "not_in_top10",rank=matches[0] if matches else None)
    except Exception as exc:log.update(**failure(exc))
    return log

def audit(review, labels, clients, notify=lambda *_:None):
    p=plan(review); positives=sorted(d for d,v in labels.items() if v==1)
    rows=[]
    for i,d in enumerate(positives):
        notify("exact_registry",f"{i+1}/{len(positives)}")
        try:rows.append(registry_record(d,clients["Crossref"],p))
        except Exception as exc:
            row=dict(doi=d,status="unavailable",**failure(exc))
            if row.get("http_status")==404:
                row["alternate_registry"]=alternate_registry(d,clients)
                if d in RECONCILIATION:
                    correction=RECONCILIATION[d]
                    proof={"original":d,**correction,"status":"documented_registry_unresolved"}
                    if correction["candidate"]:
                        try:
                            verified=registry_record(correction["candidate"],clients["Crossref"],p)
                            require(verified["canonical_doi"]==correction["candidate"] and
                                    norm(verified["title"])==norm(correction["title"]) and
                                    verified["year"]==correction["year"],"Canonical title/year mismatch")
                            proof.update(status="documented_canonical_verified",registry_sha256=verified["response_sha256"])
                        except Exception as reconciliation_exc:proof.update(**failure(reconciliation_exc))
                    row["documented_reconciliation"]=proof
            rows.append(row)
    indexed=[r for r in rows if r["status"]=="registered"]
    sample=sorted(indexed,key=lambda r:sha(r["doi"]))[:PROBE_COUNT]
    probes=[]
    for r in sample:
        probes.append(title_probe(r,clients["Crossref"],"Crossref title"))
        if p["domain"]=="computing":probes.append(title_probe(r,clients["DBLP"],"DBLP"))
    aliases=[r for r in rows if r["status"]=="alias_resolved"]
    block_n=len(p["blocks"])
    counts={"denominator":len(positives),"crossref_registered":len(indexed),
            "alias_resolved":len(aliases),
            "alternate_exact_index_matches":sum(any(a["status"]=="exact_index_match" for a in r.get("alternate_registry",[])) for r in rows),
            "missing_or_unavailable":len(positives)-len(indexed)-len(aliases),
            "in_year_range":sum(r["date_in_range"] for r in indexed),
            "eligible_type":sum(r["type_eligible"] for r in indexed),
            "abstract_present":sum(r["abstract_present"] for r in indexed),
            "title_all_blocks":sum(r["title_block_count"]==block_n for r in indexed),
            "title_any_block":sum(r["title_block_count"]>=1 for r in indexed),
            "title_or_abstract_all_blocks":sum(r["title_abstract_block_count"]==block_n for r in indexed),
            "title_or_abstract_any_block":sum(r["title_abstract_block_count"]>=1 for r in indexed)}
    reconciled=[r["documented_reconciliation"] for r in rows if "documented_reconciliation" in r]
    counts["resolver_confirmed_not_found"]=sum(any(a["status"]=="resolver_confirmed_not_found"
        for a in r.get("alternate_registry",[])) for r in rows)
    counts["documented_canonical_verified"]=sum(r["status"]=="documented_canonical_verified" for r in reconciled)
    counts["documented_but_registry_unresolved"]=sum(r["status"]!="documented_canonical_verified" for r in reconciled)
    summary={pname:dict(Counter(r["status"] for r in probes if r["provider"]==pname))
             for pname in sorted({r["provider"] for r in probes})}
    return {"review":review,"notice":NOTICE,"counts":counts,"title_probes":summary,
            "registry_records":rows,"probes":probes,"documented_reconciliation":reconciled,
            "unavailable_records":[r for r in rows if r["status"]=="unavailable"],
            "alias_records":[{"doi":r["doi"],"canonical_doi":r["canonical_doi"],"alias_chain":r["alias_chain"]} for r in aliases],"execution_complete":not any(
                r["status"]=="unavailable" for r in rows) and not any(r["status"]=="failed" for r in probes)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",choices=COHORT,required=True)
    p.add_argument("--labels",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args();require(not args.output.exists(),"Do not overwrite")
    data=args.labels.read_bytes();counts,labels,conflicts=checked_labels(data,args.review)
    with httpx.Client(timeout=20,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.9.1-audit"}) as c:
        clients={k:PacedClient(c,min_interval=2,max_cooldown=60) for k in ("Crossref","DBLP","DataCite","DOI resolver")}
        clients["Crossref agency"]=clients["Crossref"]
        result=audit(args.review,labels,clients,lambda stage,msg:print(stage,msg,flush=True))
    result.update(dataset_commit=DATASET_COMMIT,label_sha256=sha(data),label_counts=counts,
                  label_blob=COHORT[args.review]["blob"],plan_sha256=sha(canonical(plan(args.review))))
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("registry_records","probes")}),flush=True)
    if not result["execution_complete"]:raise SystemExit(1)

if __name__=="__main__":main()
