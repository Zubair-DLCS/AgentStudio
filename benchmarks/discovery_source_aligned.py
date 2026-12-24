"""Follow-up development study aligned to source review methods, not labels.

This is a bounded approximation; no proprietary search database access is
assumed. The original v5/v5.1 cohorts, identifiers and scores are unchanged.
"""
import argparse
import copy
import json
from pathlib import Path

import httpx
from backend import discovery_v5 as v5
from backend.slr import PacedClient, canonical, require, sha
from benchmarks.discovery_v5 import COHORT, baseline, checked_labels, plan, score
from benchmarks.published_review_discovery import DATASET_COMMIT

PROFILES={
    "Sanchez-Acedo_2023":{
        "method_source":"https://doi.org/10.3390/mti7100096",
        "blocks":[["extended reality","realidad extendida","360 video","periodismo inmersivo"],
                  ["journalism","periodismo","communication","audiovisual"]],
        "years":[2018,2022],
        "exclude_title_any":["systematic review","scoping review","meta-analysis"],
        "note":"Source review title searches in English and Spanish, run November 2022. Year-only filter approximates its five-year window. Original WoS, Scopus and Google Scholar ranking not reproduced.",
    },
    "Low_2023":{
        "method_source":"https://doi.org/10.1016/j.agsy.2023.103606",
        "blocks":[["mixed farming","agroforestry","silvopasture","crop livestock"],
                  ["farming system design","value chain","supply chain","framework"]],
        "years":[1900,2023],
        "exclude_title_any":[],
        "note":"Source Scopus review allowed articles and reviews and aimed for a broad systems perspective, not only explicit value-chain terms.",
    },
}
NOTICE="Post-hoc source-method-aligned development comparison, not a fresh holdout or exact reproduction. No labelled DOI or title enters retrieval."

def source_plan(review):
    p=copy.deepcopy(plan(review))
    x=PROFILES[review]
    p["blocks"]=copy.deepcopy(x["blocks"])
    p["eligibility"]["year_range"]=x["years"][:]
    p["eligibility"]["exclude_title_any"]=x["exclude_title_any"][:]
    return v5.checked_plan(p)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--review",choices=PROFILES,required=True)
    ap.add_argument("--labels",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args();require(not a.output.exists(),"Do not overwrite")
    data=a.labels.read_bytes();counts,labels,conflicts=checked_labels(data,a.review)
    with httpx.Client(timeout=20,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.9.2-source"}) as c:
        clients={k:PacedClient(c,min_interval=2,max_cooldown=60) for k in ("Crossref","Europe PMC","DBLP")}
        base=baseline(a.review,clients["Crossref"])
        r=v5.discover(source_plan(a.review),clients,lambda stage,msg:print(stage,msg,flush=True))
    result={"review":a.review,"engine_version":v5.ENGINE_VERSION,"notice":NOTICE,
            "source_profile":PROFILES[a.review],"profile_sha256":sha(canonical(PROFILES[a.review])),
            "dataset_commit":DATASET_COMMIT,"label_sha256":sha(data),"label_counts":counts,
            "label_blob":COHORT[a.review]["blob"],"conflicts":conflicts,"metrics":score(r,base,labels),
            "actual_rows":{"baseline":sum(s["returned"] for s in base["searches"]),
                           "source_150":sum(s["returned"] for s in r["searches"] if s["page"]==0 and s["lane"]<3),
                           "source_full":sum(s["returned"] for s in r["searches"])},
            "failed_searches":[{k:s[k] for k in ("provider","lane","page","error_type","http_status","response_content_type") if k in s}
                               for s in r["searches"] if s["status"]!="completed"],
            "metadata_failures":r["metadata_failures"],"metadata_aliases":r["metadata_aliases"],"execution_complete":base["complete"] and r["execution_complete"],
            "report":r,"baseline":base}
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("report","baseline")}),flush=True)
    if not result["execution_complete"]:raise SystemExit(1)

if __name__=="__main__":main()
