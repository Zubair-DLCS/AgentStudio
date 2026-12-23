"""Bounded, auditable, opt-in federated metadata discovery.

No provider search hit is evidence or permission to access full text.
"""
import argparse
import json
import os
from pathlib import Path
import re
from urllib.parse import quote

import httpx
from backend.deep_discovery import read_response, verify
from backend.slr import (PacedClient, canonical, doi_value, failure, require,
                         search_parameters, search_rows, sha, validate_protocol)

PROVIDERS=("Crossref","Europe PMC","Semantic Scholar","DataCite")
ALLOCATION={"Crossref":20,"Europe PMC":15,"Semantic Scholar":10,"DataCite":5}
# Each arm has 3 x 50 nominal rows. Crossref first 20 rows in each lane
# are shared between arms so ranking drift cannot bias the comparison.
BASELINE_ROWS=50


def validate_groups(groups):
    require(isinstance(groups,list) and 2<=len(groups)<=4 and all(
        isinstance(g,list) and 1<=len(g)<=8 and all(
            isinstance(t,str) and 1<=len(t)<=80 and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]*",t)
            for t in g) for g in groups),"Invalid topic concepts")
    return groups


def boolean_query(groups, field):
    return " AND ".join(field+":("+" OR ".join('"'+t+'"' for t in g)+")" for g in validate_groups(groups))


def request(provider, q, groups, years, limit):
    require(provider in PROVIDERS and type(limit) is int and 1<=limit<=50,"Invalid provider budget")
    lo,hi=years
    if provider=="Crossref":
        return search_parameters({"query":q,"rows":limit},lo,hi)
    if provider=="Europe PMC":
        return search_parameters({"database":provider,"query":boolean_query(groups,"TITLE_ABS"),"rows":limit},lo,hi)
    if provider=="DataCite":
        return "https://api.datacite.org/dois", {
            "query":boolean_query(groups,"titles.title")+f" AND publicationYear:[{lo} TO {hi}]",
            "page[size]":limit, "disable-facets":"true"}
    return "https://api.semanticscholar.org/graph/v1/paper/search", {
        "query":q,"limit":limit,"year":f"{lo}-{hi}","fields":"externalIds,year,title"}


def parse(provider, response, limit):
    body=read_response(response)
    if provider in ("Crossref","Europe PMC"):
        items,total,field=search_rows(provider,response)
        extract=lambda x:x.get(field)
    elif provider=="DataCite":
        items,total=body["data"],body["meta"]["total"]
        def extract(x):
            attrs=x.get("attributes")
            if not isinstance(attrs,dict):
                return None
            d=doi_value(attrs.get("doi"))
            # The JSON:API resource ID and DOI attribute must agree.
            return d if d and doi_value(x.get("id"))==d else None
    else:
        items,total=body["data"],body["total"]
        def extract(x):
            ids=x.get("externalIds")
            return ids.get("DOI") if isinstance(ids,dict) else None
    require(isinstance(items,list) and len(items)<=limit and all(isinstance(x,dict) for x in items)
            and type(total) is int and total>=len(items),"Malformed provider search response")
    return [doi_value(extract(x)) for x in items],total


def datacite_hold(doi, client, prior):
    """Exact DataCite identity, never automatic eligibility of non-arXiv records."""
    try:
        r=client.get("https://api.datacite.org/dois/"+quote(doi,safe="/"))
        body=read_response(r)["data"]
        attrs=body["attributes"]
        title=attrs["titles"][0]["title"]
        require(doi_value(body.get("id"))==doi_value(attrs.get("doi"))==doi
                and attrs.get("state")=="findable" and isinstance(title,str) and title.strip(),
                "DataCite identity or findability mismatch")
        return {"status":"metadata_review_required","reason":"datacite_exact_identity_manual_type_and_retraction_review",
                "metadata":{"doi":doi,"title":title,"year":attrs.get("publicationYear"),
                            "source":"DataCite","metadata_response_sha256":sha(r.content)},
                "prior_registry_error":prior}
    except Exception as exc:
        return dict(prior,datacite_lookup=failure(exc))


def discover(protocol, groups_by_lane, clients, *, semantic_key=None, notify=None):
    validate_protocol(protocol)
    require(not protocol["seed_dois"] and len(protocol["queries"])==3 and all(
        q.get("database","Crossref")=="Crossref" and q["rows"]==50 for q in protocol["queries"]),
        "Federated comparison requires three 50-row Crossref lanes, no seeds")
    require(isinstance(groups_by_lane,list) and len(groups_by_lane)==3,"Three concept lanes required")
    for groups in groups_by_lane:
        validate_groups(groups)
    require(set(clients)==set(PROVIDERS),"All provider clients required")
    notify=notify or (lambda *_:None)
    origins,searches={},[]
    budgets={arm:0 for arm in ("crossref_baseline","federated")}
    for i,q in enumerate(protocol["queries"]):
        for provider in PROVIDERS:
            limit=BASELINE_ROWS if provider=="Crossref" else ALLOCATION[provider]
            url,params=request(provider,q["query"],groups_by_lane[i],protocol["year_range"],limit)
            log={"provider":provider,"lane":i,"params":params,"requested":limit,"returned":0,"status":"failed"}
            searches.append(log)
            try:
                headers={"x-api-key":semantic_key} if provider=="Semantic Scholar" and semantic_key else {}
                r=clients[provider].get(url,params=params,headers=headers)
                dois,total=parse(provider,r,limit)
                log.update(status="completed",returned=len(dois),invalid_dois=sum(d is None for d in dois),
                           total=total,response_sha256=sha(r.content))
                if provider=="Crossref":
                    budgets["crossref_baseline"]+=len(dois)
                    budgets["federated"]+=min(len(dois),ALLOCATION[provider])
                else:
                    budgets["federated"]+=len(dois)
                for rank,d in enumerate(dois):
                    if not d:
                        continue
                    arms=["crossref_baseline"] if provider=="Crossref" else []
                    if provider!="Crossref" or rank<ALLOCATION[provider]:
                        arms.append("federated")
                    origins.setdefault(d,[]).append({"provider":provider,"lane":i,"rank":rank,"arms":arms})
            except Exception as exc:
                # No key or full request URL in logged errors.
                log.update(failure(exc))
    records=[]
    for i,d in enumerate(sorted(origins)):
        notify("registry_verification",f"{i+1}/{len(origins)}")
        # A DataCite/arXiv DOI is verified through the existing exact route.
        # Other DOIs retain the existing Crossref registry check; one source
        # failure must not be reinterpreted as eligibility or irrelevance.
        client=clients["DataCite"] if d.startswith("10.48550/arxiv.") else clients["Crossref"]
        record=verify(d,protocol,client)
        if record["status"]=="metadata_unavailable" and client is not clients["DataCite"] and any(
                o["provider"]=="DataCite" for o in origins[d]):
            record=datacite_hold(d,clients["DataCite"],record)
        records.append(dict(doi=d,origins=origins[d],**record))
    complete={arm:all(s["status"]=="completed" for s in searches if arm=="federated" or s["provider"]=="Crossref")
              for arm in budgets}
    return {"protocol":protocol,"protocol_sha256":sha(canonical(protocol)),"topic_concepts":groups_by_lane,
            "nominal_rows_per_arm":150,"actual_rows":budgets,"allocation_per_lane":ALLOCATION,
            "searches":searches,"records":records,"arm_search_complete":complete,
            "execution_complete":all(complete.values()),
            "notice":"Metadata-only, bounded comparison. Search hits do not establish source licensing, eligibility, claim support or research readiness."}


def run_live(protocol,groups,notify=None):
    # Separate pacers per distinct provider; do not evade provider cooldown.
    with httpx.Client(timeout=30,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.7"}) as c:
        clients = {provider: PacedClient(c) for provider in PROVIDERS}
        # Anonymous access is especially rate-limited. Respect provider cooldowns;
        # never rotate keys, switch identities, or silently substitute rows.
        clients["Semantic Scholar"] = PacedClient(
            c, min_interval=10, max_cooldown=120, attempts=4, retry_base=15)
        return discover(protocol,groups,clients,
                        semantic_key=os.getenv("SEMANTIC_SCHOLAR_API_KEY"),notify=notify)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--protocol",type=Path,required=True)
    p.add_argument("--concepts",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    require(not a.output.exists(),"Do not overwrite output")
    require(a.protocol.stat().st_size<=64000 and a.concepts.stat().st_size<=64000,"Oversized input")
    result=run_live(json.loads(a.protocol.read_bytes()),json.loads(a.concepts.read_bytes()))
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="records"}),flush=True)
    if not result["execution_complete"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
