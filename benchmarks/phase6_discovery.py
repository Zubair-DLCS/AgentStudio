"""Frozen fresh-review comparison: first pages, deep pages, citation expansion."""
import argparse
import json
from pathlib import Path
import httpx
from backend.deep_discovery import discover
from backend.slr import PacedClient, require, sha
from benchmarks.published_review_discovery import DATASET_COMMIT, labels_from_csv, protocol

COHORT={
    "Chueca_2023":{"blob":"b4b2979636607923215c9ca4bb202ff089e049d4",
        "review_doi":"10.1016/j.infsof.2023.107330","question":"What software engineering practices support industry-scale computer game development?",
        "queries":["software engineering computer game development industry","game software engineering development practices","video game software engineering process"],
        "years":[1900,2024],"include":["game","games","gaming"],
        "seed_groups":[["game","games","gaming"],["software","development","engineering","design"]]},
    "Fejza_2023":{"blob":"31591ceebd091e7eb7364c397bd275072130cd5f",
        "review_doi":"10.3389/fimmu.2023.1270981","question":"How do extracellular matrix molecules interact with immune checkpoint inhibitors in cancer?",
        "queries":["extracellular matrix immune checkpoint inhibitors cancer","tumor extracellular matrix immunotherapy checkpoint","extracellular matrix immune checkpoint cancer treatment"],
        "years":[1900,2023],"include":["cancer","tumor","tumour","checkpoint","immunotherapy","matrix"],
        "seed_groups":[["matrix","stromal","stroma"],["checkpoint","immunotherapy","immune"]]},
    "Harms_2024":{"blob":"9298d047344683f7d1d7344611a0b4daea920689",
        "review_doi":"10.1186/s42854-024-00066-2","question":"How does urban planning with nature support sustainability transformations?",
        "queries":["urban planning nature sustainability transformation","nature based solutions sustainable cities planning","urban green infrastructure sustainability transitions"],
        "years":[1900,2024],"include":["urban","city","cities","nature","green","sustainability"],
        "seed_groups":[["urban","city","cities"],["nature","green","ecosystem","ecological"]]},
}


def score(report, labels):
    positives={d for d,v in labels.items() if v==1}
    negatives={d for d,v in labels.items() if v==0}
    require(positives and negatives,"Unscoreable labels")
    results={}
    for name in ("first_pages","deep_pages","citation_expanded"):
        rows=[r for r in report["records"] if name=="citation_expanded" or any(
            o["kind"]=="query" and (name=="deep_pages" or o["page"]==1) for o in r["origins"])]
        found={r["doi"] for r in rows}
        verified={r["doi"] for r in rows if "metadata" in r}
        retained={r["doi"] for r in rows if r["status"]=="retrieval_deferred"}
        results[name]={"records":len(rows),"known_included_discovered":len(found&positives),
                       "known_included_verified":len(verified&positives),
                       "known_included_retained":len(retained&positives),
                       "known_excluded_discovered":len(found&negatives),"unknown":len(found-set(labels)),
                       "discovered_recall":len(found&positives)/len(positives),
                       "verified_recall":len(verified&positives)/len(positives),
                       "retained_recall":len(retained&positives)/len(positives)}
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",choices=COHORT,required=True)
    p.add_argument("--labels",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    require(not a.output.exists(),"Do not overwrite")
    spec=COHORT[a.review]
    plan=protocol(spec,"expanded")
    with httpx.Client(timeout=30,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.6"}) as client:
        report=discover(plan,PacedClient(client),pages=2,seed_groups=spec["seed_groups"],notify=lambda stage,msg:print(stage,msg,flush=True))
    data=a.labels.read_bytes()
    counts,labels,conflicts=labels_from_csv(data,spec["blob"])
    result={"review":a.review,"iteration":"offset-and-seed-groups-exploratory","dataset_commit":DATASET_COMMIT,"label_sha256":sha(data),"label_blob":spec["blob"],
            "label_counts":counts,"conflicts":conflicts,"report":report,"metrics":score(report,labels)}
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="report"} | {"execution_complete":report["execution_complete"],
                    "search_rows":sum(s["returned"] for s in report["searches"]),
                    "citation_expansion_status":report["citation_expansion_status"],"citation_searches":report["citation_searches"]}),flush=True)
    if not report["execution_complete"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
