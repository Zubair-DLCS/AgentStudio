"""Prospective metadata-candidate evaluation of the redesigned v5 pipeline.
Separate scoreable public review cohorts; no labelled identifiers or titles
enter retrieval. The source review DOI is blocked from graph expansion.
"""
import argparse
import json
from pathlib import Path

import httpx
from backend import discovery_v5 as v5
from backend.slr import VERSION, PacedClient, canonical, failure, require, sha
from benchmarks.published_review_discovery import DATASET_COMMIT, labels_from_csv

COHORT = {
    "Sanchez-Acedo_2023": {
        "domain":"computing", "review_doi":"10.3390/mti7100096",
        "blob":"f9ef533562d6ff2aadab7dcbf7a0948332615d37",
        "sha256":"4fc5894bdd41548923a3007b6da2ba5b4a18edcce35e522a725bcfbdb61e0b93",
        "counts":[41,353], "years":[1900,2023],
        "question":"How are the metaverse and extended realities used in immersive journalism?",
        "blocks":[["virtual reality","extended reality","metaverse","immersive media"],
                  ["journalism","news","storytelling"]],
        "baseline":["metaverse extended reality immersive journalism","virtual reality journalism news",
                    "immersive journalism augmented reality"],
    },
    "Wolters_2018": {
        "domain":"medicine","review_doi":"10.1016/j.jalz.2018.01.007",
        "blob":"91fff54c358f31bb1d1fc0d545080131dcbae313",
        "sha256":"84fc7557af594d5004272e95f25a4f1c3c6454004454e062aeb6026e55c0c2b1",
        "counts":[14,3367],"years":[1900,2018],
        "question":"What is the association between coronary heart disease, heart failure and dementia risk?",
        "blocks":[["coronary heart disease","heart failure","ischemic heart disease","myocardial infarction"],
                  ["dementia","Alzheimer disease","cognitive decline"]],
        "baseline":["coronary heart disease heart failure dementia risk",
                    "heart failure incident dementia cohort","coronary disease cognitive decline dementia"],
    },
    "Low_2023": {
        "domain":"environment","review_doi":"10.1016/j.agsy.2023.103606",
        "blob":"e2046fca8c845f44fe11cfd0d8f87c0b880923c0",
        "sha256":"b49c1bf3090f9a64f6498423bdc8c561ac99ed3218d5b2bb5fe8a0bfe66aa358",
        "counts":[80,1112],"years":[1900,2023],
        "question":"What are the value-chain implications of mixed farming and agroforestry systems?",
        "blocks":[["agroforestry","mixed farming","crop livestock","integrated farming"],
                  ["value chain","supply chain","market","economic performance"]],
        "baseline":["mixed farming agroforestry value chain","agroforestry supply chain market",
                    "mixed crop livestock farming economic value chain"],
    },
}
NOTICE = ("Re-evaluation of previously used public-review cohorts; development only, not an untouched holdout. Candidate recall at 150 nominal search rows "
          "compares paired budgets; full-pool recall uses more rows and citation edges, not a fair same-cost "
          "comparison. Verified and retained are separate stages. No original acceptance gate is replaced.")

def plan(review):
    s=COHORT[review]
    p={"protocol":VERSION,"research_question":s["question"],"queries":[],"seed_dois":[],
       "year_range":s["years"],"eligible_types":["journal-article","proceedings-article","book-chapter"],
       "include_title_any":[],"exclude_title_any":["systematic review","scoping review","meta-analysis"],
       "max_retrieval":20,"max_passages_per_paper":3,"max_evidence_passages":20}
    return v5.checked_plan({"schema":v5.SCHEMA,"domain":s["domain"],"blocks":s["blocks"],
                            "eligibility":p,"blocked_graph_dois":[s["review_doi"]]})

def checked_labels(data,review):
    s=COHORT[review]
    require(sha(data)==s["sha256"],"Label SHA256 mismatch")
    counts, labels, conflicts=labels_from_csv(data,s["blob"])
    require([counts["distinct_doi_included"],counts["distinct_doi_excluded"]]==s["counts"],"Denominator drift")
    return counts,labels,conflicts

def baseline(review,client):
    ids=set(); searches=[]
    for q in COHORT[review]["baseline"]:
        lane={"provider":"Crossref bibliographic","query":q}
        url,params=v5.request(lane,COHORT[review]["years"],0)
        log={"params":params,"requested":v5.ROWS,"returned":0,"status":"failed"};searches.append(log)
        try:
            r=client.get(url,params=params)
            rows,total,_=v5.parse_page(lane["provider"],r)
            log.update(status="completed",returned=len(rows),total=total, response_sha256=sha(r.content))
            ids.update(d for d,t in rows if d)
        except Exception as exc:log.update(**failure(exc))
    return {"dois":sorted(ids),"searches":searches,"complete":all(x["status"]=="completed" for x in searches)}

def score(report,base,labels):
    pos={d for d,v in labels.items() if v==1}; neg={d for d,v in labels.items() if v==0}
    require(pos and neg,"Unscoreable labels")
    records=report["records"]
    def m(ids):
        ids=set(ids)
        return {"known_positive_denominator":len(pos),"recovered":len(ids&pos),"recall":len(ids&pos)/len(pos),
                "known_excluded":len(ids&neg),"unknown":len(ids-set(labels)),"unique_dois":len(ids)}
    return {
        "baseline_150":m(base["dois"]),
        "redesign_150":m(report["matched_budget_dois"]),
        "redesign_search_pool":m(report["search_candidate_dois"]),
        "redesign_with_graph":m(r["doi"] for r in records),
        "initial_verification_attempts":m(report["initial_verified_attempts"]),
        "verified":m(r["doi"] for r in records if "metadata" in r),
        "retained":m(r["doi"] for r in records if r["status"]=="retrieval_deferred"),
        "graph_only":m(report["graph_new_dois"]),
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",choices=COHORT,required=True)
    p.add_argument("--labels",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args(); require(not a.output.exists(),"Do not overwrite")
    # Validate the pinned annotation bytes and denominators, but the labels
    # stay entirely outside both search functions and ranking.
    data=a.labels.read_bytes()
    counts,labels,conflicts=checked_labels(data,a.review)
    with httpx.Client(timeout=20,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.9-benchmark"}) as c:
        clients={k:PacedClient(c,max_cooldown=60) for k in ("Crossref","Europe PMC","DBLP")}
        base=baseline(a.review,clients["Crossref"])
        report=v5.discover(plan(a.review),clients,lambda stage,msg:print(stage,msg,flush=True))
    result={"review":a.review,"dataset_commit":DATASET_COMMIT,"cohort_sha256":sha(canonical(COHORT)),
            "label_blob":COHORT[a.review]["blob"],"label_sha256":sha(data),"label_counts":counts,"conflicts":conflicts,
            "notice":NOTICE,"engine_version":v5.ENGINE_VERSION,"lane_sha256":report["lane_sha256"],"metrics":score(report,base,labels),
            "actual_rows":{"baseline":sum(s["returned"] for s in base["searches"]),
                           "redesign_150":sum(s["returned"] for s in report["searches"] if s["page"]==0 and s["lane"]<3),
                           "redesign_full":sum(s["returned"] for s in report["searches"]),
                           "graph_targets":sum(s.get("selected",0) for s in report["graph_searches"])},
            "failed_searches":[{k:s[k] for k in ("provider","lane","page","status","error_type","http_status","response_content_type","response_sha256") if k in s}
                               for s in report["searches"] if s["status"]!="completed"],
            "graph_seed_count":len(report["graph_seeds"]),"metadata_unavailable":report["metadata_unavailable"],"metadata_failures":report["metadata_failures"],"metadata_aliases":report["metadata_aliases"],
            "execution_complete":base["complete"] and report["execution_complete"],"baseline":base,"report":report}
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("report","baseline")}),flush=True)
    if not result["execution_complete"]:raise SystemExit(1)

if __name__=="__main__":main()
