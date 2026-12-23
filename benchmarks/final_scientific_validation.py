"""Final frozen public-review comparison. Cohorts were not used for search tuning."""
import argparse
import json
from pathlib import Path
from backend.federated_search import run_live, PROVIDERS
from backend.slr import require, sha
from benchmarks.published_review_discovery import DATASET_COMMIT, labels_from_csv, protocol

COHORT={
    "Adamo_2021":{"blob":"9dc5dbef80499ba57da4b3ca91d4965264f77f48","review_doi":"10.1007/s10270-020-00847-w",
        "question":"What elements constitute process models?",
        "queries":["business process model composition elements","process modeling constructs components","business process modeling notation elements"],
        "years":[1900,2021],"include":["process","workflow","model","modelling","modeling"],
        "groups":[[["business process","process model"],["elements","components","constructs"]],
                  [["process modeling","process modelling","workflow"],["construct","component","model"]],
                  [["business process","workflow"],["notation","modeling","modelling"]]]},
    "Donners_2021":{"blob":"530671b476274fd307d38ee8430748af2e83a1c4","review_doi":"10.1007/s40262-021-01042-w",
        "question":"What is known about the pharmacokinetics and associated efficacy of emicizumab in humans?",
        "queries":["emicizumab pharmacokinetics efficacy humans","emicizumab hemophilia pharmacokinetic concentration","emicizumab clinical efficacy exposure response"],
        "years":[1900,2021],"include":["emicizumab","hemophilia","haemophilia"],
        "groups":[[["emicizumab"],["pharmacokinetics","efficacy"]],
                  [["emicizumab"],["hemophilia","haemophilia","concentration"]],
                  [["emicizumab"],["clinical","exposure","response"]]]},
    "Kapuka_2021":{"blob":"2c3b14754102a5ccc65f02762fb4a72c09094ccd","review_doi":"10.1002/ecs2.3860",
        "question":"What climate change impacts on ecosystems and adaptation options are documented in southern Africa?",
        "queries":["climate change ecosystem impacts southern Africa adaptation","southern African ecosystems climate adaptation biodiversity","climate change impacts ecological systems southern Africa"],
        "years":[1900,2021],"include":["climate","ecosystem","ecosystems","biodiversity","adaptation"],
        "groups":[[["climate change","climate variability"],["southern Africa","South Africa"],["ecosystem","adaptation"]],
                  [["southern Africa","South Africa"],["biodiversity","ecosystem"],["climate","adaptation"]],
                  [["Africa","southern Africa"],["climate change"],["ecological","ecosystem"]]]},
}


def score(report,labels):
    positive={d for d,v in labels.items() if v==1}
    negative={d for d,v in labels.items() if v==0}
    require(positive and negative,"Unscoreable labels")
    def metric(rows):
        found={r["doi"] for r in rows}
        verified={r["doi"] for r in rows if "metadata" in r}
        retained={r["doi"] for r in rows if r["status"]=="retrieval_deferred"}
        return {"unique_dois":len(found),"discovered":len(found&positive),
                "verified":len(verified&positive),"retained":len(retained&positive),
                "known_excluded":len(found&negative),"unknown":len(found-set(labels)),
                "discovered_recall":len(found&positive)/len(positive),
                "retained_recall":len(retained&positive)/len(positive)}
    arms={}
    for arm in ("crossref_baseline","federated"):
        rows=[r for r in report["records"] if any(arm in o["arms"] for o in r["origins"])]
        arms[arm]=dict(metric(rows),search_complete=report["arm_search_complete"][arm],
                       actual_rows=report["actual_rows"][arm])
    providers={}
    federated=[r for r in report["records"] if any("federated" in o["arms"] for o in r["origins"])]
    for provider in PROVIDERS:
        rows=[r for r in federated if any(o["provider"]==provider and "federated" in o["arms"] for o in r["origins"])]
        only=[r for r in rows if {o["provider"] for o in r["origins"] if "federated" in o["arms"]}=={provider}]
        providers[provider]=dict(metric(rows),exclusive_known_included=sum(r["doi"] in positive for r in only))
    return {"arms":arms,"providers":providers}


def evaluate_frozen(review, data, search=run_live):
    """Eligibility uses only annotation counts, never positive DOI query seeds."""
    spec=COHORT[review]
    counts,labels,conflicts=labels_from_csv(data,spec["blob"])
    result={"review":review,"review_doi":spec["review_doi"],"dataset_commit":DATASET_COMMIT,
            "label_blob":spec["blob"],"label_sha256":sha(data),"label_counts":counts,
            "conflicts":conflicts}
    if not (counts["distinct_doi_included"] and counts["distinct_doi_excluded"]):
        # Preserve the frozen cohort and the failure; no search or invented labels.
        return dict(result, execution_complete=False, evaluation_status="unscoreable_cohort",
                    reason="No unambiguous positive and negative DOI labels", arms=None, providers=None)
    report=search(protocol(spec,"expanded"),spec["groups"],
                  notify=lambda stage,msg:print(stage,msg,flush=True))
    return dict(result, report=report, execution_complete=report["execution_complete"],
                evaluation_status="scored" if report["execution_complete"] else "partial_provider_failure",
                **score(report,labels))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",choices=COHORT,required=True)
    p.add_argument("--labels",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    require(not a.output.exists(),"Do not overwrite")
    result=evaluate_frozen(a.review,a.labels.read_bytes())
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="report"} |
                    {"searches":result.get("report",{}).get("searches",[])}),flush=True)
    if not result["execution_complete"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
