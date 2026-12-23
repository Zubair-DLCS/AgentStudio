"""Development comparison using unchanged DOI labels and source-aligned plans."""
import argparse
import json
from pathlib import Path
from backend import discovery_v6 as v6
from backend.slr import sha, canonical, require
from benchmarks.discovery_v5 import COHORT, baseline, checked_labels, plan, score
from benchmarks.discovery_source_aligned import PROFILES, source_plan
from benchmarks.published_review_discovery import DATASET_COMMIT

NOTICE=("Reused public development cohorts, not an independent holdout. "
        "Full pool vs the 150-row baseline is unequal cost; compare same nominal budget separately. "
        "Supplemental provider is optional but its availability is reported. No change to scientific acceptance.")

def evaluate(review,data,search=v6.live):
    counts,labels,conflicts=checked_labels(data,review)
    p=source_plan(review) if review in PROFILES else plan(review)
    r,b=search(p,lambda stage,msg:print(stage,msg,flush=True),baseline=lambda client:baseline(review,client))
    return {"review":review,"engine_version":r["engine_version"],"notice":NOTICE,
            "dataset_commit":DATASET_COMMIT,"label_sha256":sha(data),"label_blob":COHORT[review]["blob"],
            "label_counts":counts,"conflicts":conflicts,"plan_sha256":sha(canonical(p)),
            "lane_sha256":r["lane_sha256"],"budget":r["budget"],"supplemental_index":r["supplemental_index"],
            "metrics":score(r,b,labels),
            "actual_rows":{"baseline":sum(s["returned"] for s in b["searches"]),
                           "redesign_150":sum(s["returned"] for s in r["searches"] if s["page"]==0 and s["lane"]<3),
                           "redesign_full":sum(s["returned"] for s in r["searches"]),
                           "graph_targets":sum(s.get("selected",0) for s in r["graph_searches"])},
            "failed_searches":[s for s in r["searches"] if s["status"]!="completed"],
            "metadata_failures":r["metadata_failures"],"metadata_aliases":r["metadata_aliases"],
            "execution_complete":b["complete"] and r["execution_complete"],
            "scientific_acceptance":"not_established_by_this_development_experiment",
            "report":r,"baseline":b}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",choices=COHORT,required=True);p.add_argument("--labels",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();require(not a.output.exists(),"Do not overwrite")
    r=evaluate(a.review,a.labels.read_bytes())
    a.output.write_text(json.dumps(r,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in r.items() if k not in ("report","baseline")}),flush=True)
    if not r["execution_complete"]:raise SystemExit(1)

if __name__=="__main__":main()
