"""Exploratory paired search-field experiment on previously used reviews.

Only the Crossref query field changes; identical query strings, date filters,
and budgets. Labels never generate search terms or seed identifiers.
"""
import argparse
import json
from pathlib import Path

import httpx
from backend.deep_discovery import verify
from backend.federated_search import parse
from backend.slr import PacedClient, canonical, failure, require, search_parameters, sha, validate_protocol
from benchmarks.published_review_discovery import DATASET_COMMIT, REVIEWS, labels_from_csv, protocol

ARMS={"bibliographic":"query.bibliographic","title":"query.title"}
NOTICE="Previously evaluated development reviews, not an untouched holdout. DOI-subset discovery only; unknown labels remain unknown. No scientific readiness threshold."


def discover(plan, client, notify=lambda *_:None):
    validate_protocol(plan)
    require(len(plan["queries"])==3 and all(q["rows"]==50 for q in plan["queries"])
            and not plan["seed_dois"], "Three unseeded 50-row queries required")
    origins, searches = {}, []
    for arm,field in ARMS.items():
        for lane,q in enumerate(plan["queries"]):
            url,params=search_parameters(q,*plan["year_range"])
            query=params.pop("query.bibliographic")
            params[field]=query
            log={"arm":arm,"lane":lane,"params":params,"requested":50,
                 "returned":0,"status":"failed"}
            searches.append(log)
            try:
                r=client.get(url,params=params)
                dois,total=parse("Crossref",r,50)
                log.update(status="completed",returned=len(dois),
                           invalid_dois=sum(d is None for d in dois),
                           total=total,response_sha256=sha(r.content))
                for rank,doi in enumerate(dois):
                    if doi:
                        origins.setdefault(doi,[]).append({"arm":arm,"lane":lane,"rank":rank})
            except Exception as exc:
                log.update(failure(exc))
    records=[]
    for i,doi in enumerate(sorted(origins)):
        notify("registry_verification",f"{i+1}/{len(origins)}")
        records.append(dict(doi=doi,origins=origins[doi],**verify(doi,plan,client)))
    return {"protocol":plan,"protocol_sha256":sha(canonical(plan)),"nominal_rows_per_arm":150,
            "searches":searches,"records":records,
            "execution_complete":all(s["status"]=="completed" for s in searches)}


def score(report, labels):
    positives={d for d,v in labels.items() if v==1}
    negatives={d for d,v in labels.items() if v==0}
    require(positives and negatives,"Unscoreable external labels")
    results={}
    for arm in ARMS:
        rows=[r for r in report["records"] if any(o["arm"]==arm for o in r["origins"])]
        ids={r["doi"] for r in rows}
        verified={r["doi"] for r in rows if "metadata" in r}
        retained={r["doi"] for r in rows if r["status"]=="retrieval_deferred"}
        searches=[s for s in report["searches"] if s["arm"]==arm]
        results[arm]={"known_positive_denominator":len(positives),
                      "actual_rows":sum(s["returned"] for s in searches),
                      "search_complete":all(s["status"]=="completed" for s in searches),
                      "unique_dois":len(ids),"known_excluded":len(ids&negatives),
                      "unknown":len(ids-set(labels)),
                      "discovered":len(ids&positives),"verified":len(verified&positives),
                      "retained":len(retained&positives),
                      "discovered_recall":len(ids&positives)/len(positives),
                      "retained_recall":len(retained&positives)/len(positives)}
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",choices=REVIEWS,required=True)
    p.add_argument("--labels",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    require(not a.output.exists(),"Do not overwrite results")
    spec=REVIEWS[a.review]
    with httpx.Client(timeout=30,follow_redirects=False,
                      headers={"User-Agent":"AgentStudioResearch/0.8"}) as c:
        report=discover(protocol(spec,"expanded"),PacedClient(c),
                        notify=lambda stage,msg:print(stage,msg,flush=True))
    data=a.labels.read_bytes()
    counts,labels,conflicts=labels_from_csv(data,spec["blob"])
    result={"review":a.review,"dataset_commit":DATASET_COMMIT,"label_blob":spec["blob"],
            "label_sha256":sha(data),"label_counts":counts,"conflicts":conflicts,"notice":NOTICE,
            "metrics":score(report,labels),"report":report,"execution_complete":report["execution_complete"]}
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="report"}),flush=True)
    if not result["execution_complete"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
