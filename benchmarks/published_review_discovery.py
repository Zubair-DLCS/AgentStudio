"""Bounded live discovery aligned to existing published review selection records.

The external labels are used only after search/screening; no model is trained or
tuned. Unknown DOI matches remain unknown, never presumed irrelevant.
"""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path

import httpx

from backend.slr import VERSION, doi_value, PacedClient, require, run, sha

DATASET_COMMIT = "7efde4a37bed9e8d71f19421b90eae3485184c4d"
REVIEWS = {
    "Abgaz_2023": {"review_doi":"10.1109/tse.2023.3287297",
      "blob":"efcca1fe91ec7003eb22955ae053ffcc1cc37405",
      "question":"Which methods decompose monolithic software applications into microservices?",
      "queries":["decomposition monolith applications microservices", "monolithic application microservice migration decomposition", "automatic microservices extraction software architecture"],
      "additional_queries":["monolith microservices", "service decomposition", "microservice extraction"],
      "years":[2015,2023],"include":["monolith","monolithic","microservice","microservices"]},
    "Lewowski_2021": {"review_doi":"10.1016/j.infsof.2021.106783",
      "blob":"69168653f253cf156e572d58c057b2bbd237bd98",
      "question":"Which machine learning methods detect code smells and anti-patterns in source code?",
      "queries":["machine learning code smell detection source code", "code smells detection prediction machine learning", "software antipattern detection classification source code"],
      "additional_queries":["code smell detection", "software design antipatterns", "code smell classification"],
      "years":[1999,2021],"include":["code smell","code smells","antipattern","anti-pattern","anti patterns"]},
    "Brons_2024": {"review_doi":"10.2196/47774",
      "blob":"c68082e86f3920eac67adcad6eddadb4b69ac520",
      "question":"Which machine learning approaches personalize persuasive mHealth strategies for physical activity?",
      "queries":["machine learning personalized persuasive physical activity mobile health", "adaptive mhealth physical activity reinforcement learning", "personalized physical activity digital interventions machine learning"],
      "additional_queries":["adaptive physical activity intervention", "personalized exercise recommendation", "mobile health behavioral intervention"],
      "years":[1900,2024],"include":["physical activity","walking","exercise","mhealth","mobile health"]},
}
NOTICE = ("Public SYNERGY final-inclusion labels at a fixed upstream commit; DOI-resolvable subset only. "
          "Title rules and short Crossref queries are a new bounded baseline, not the original exhaustive search, "
          "full-text eligibility decisions, or synthesis validation. Missing DOI and unmatched discoveries "
          "remain unknown. Published study-selection decisions may be imperfect and public data may be contaminated. "
          "No threshold or research-readiness claim; low measured recovery is a scientific finding. "
          "Diversified queries are a follow-up exploratory comparison on previously evaluated reviews, not an independent holdout.")


def protocol(review, strategy="baseline"):
    require(strategy in ("baseline", "expanded", "diversified"), "Unknown discovery strategy")
    queries = review["queries"] + (review["additional_queries"] if strategy == "diversified" else [])
    return {"protocol":VERSION,"research_question":review["question"],
            "queries":[{"query":q,"rows":50 if strategy == "expanded" else 25} for q in queries],"seed_dois":[],
            "year_range":review["years"],"eligible_types":["journal-article","proceedings-article","book-chapter"],
            "include_title_any":review["include"],"exclude_title_any":["systematic review","literature review","mapping study","scoping review"],
            "max_retrieval":1,"max_passages_per_paper":1,"max_evidence_passages":1}


def git_blob(data):
    return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()


def labels_from_csv(data, expected):
    require(0<len(data)<=8_000_000 and git_blob(data)==expected,"External label blob mismatch")
    rows=list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    require(bool(rows) and {"doi","label_included"}<=set(rows[0]),"Invalid annotation schema")
    labels=defaultdict(set);counts=Counter()
    for r in rows:
        label=r["label_included"]
        require(label in ("0","1"),"Unexpected external label")
        counts["rows"]+=1;counts["included_rows" if label=="1" else "excluded_rows"]+=1
        d=doi_value(r["doi"])
        if d is None:
            counts["included_rows_without_doi" if label=="1" else "excluded_rows_without_doi"]+=1
            continue
        labels[d].add(int(label))
    conflicts={d for d,v in labels.items() if len(v)>1}
    counts["conflicting_dois"]=len(conflicts)
    mapping={doi:next(iter(v)) for doi,v in labels.items() if len(v)==1}
    counts["distinct_doi_included"]=sum(mapping.values())
    counts["distinct_doi_excluded"]=len(mapping)-sum(mapping.values())
    return dict(counts),mapping,sorted(conflicts)


def evaluate(report, mapping):
    # Compare the externally labeled subset, after engine execution only.
    require(report["draft_status"]=="not_requested","Metadata-only review required")
    seen={r["doi"]:r for r in report["records"]}
    require(len(seen)==len(report["records"]),"Duplicate review DOI")
    known={d:v for d,v in mapping.items() if d in seen}
    retained={d for d,r in seen.items() if r["status"]=="retrieval_deferred"}
    supported={d for d,v in mapping.items() if v==1}
    excluded={d for d,v in mapping.items() if v==0}
    intersection=retained&set(mapping)
    def ratio(a,b):return a/b if b else None
    found=set(seen)
    stages={}
    for stage,subset in (("discovered",found),("retained_by_rules",retained)):
        matched=subset&set(mapping)
        tp=len(subset&supported);fp=len(subset&excluded)
        stages[stage]={"records":len(subset),"known_included":tp,"known_excluded":fp,
                       "unknown_label":len(subset-matched),
                       "known_included_recovery":ratio(tp,len(supported)),
                       "precision_among_matched_labels":ratio(tp,tp+fp),
                       "label_match_coverage":ratio(len(matched),len(subset))}
    return {"stages":stages,"known_included_not_discovered":sorted(supported-found),
            "known_included_discovered_not_retained":sorted((supported&found)-retained),
            "record_matches":[{"doi":d,"external_final_label":known.get(d),"status":r["status"],
                               "reason":r.get("reason")} for d,r in seen.items()]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",choices=REVIEWS,required=True);p.add_argument("--labels",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--strategy",choices=["baseline","expanded","diversified"],default="baseline");a=p.parse_args()
    require(not a.output.exists(),"Do not overwrite results")
    spec=REVIEWS[a.review];plan=protocol(spec,a.strategy)
    with httpx.Client(timeout=30,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.3"}) as c:
        report=run(plan,PacedClient(c),metadata_only=True,
                   notify=lambda stage,msg:print(json.dumps({"stage":stage,"message":msg}),flush=True))
    # Independent labels are read only after executing the frozen search.
    data=a.labels.read_bytes()
    counts,mapping,conflicts=labels_from_csv(data,spec["blob"])
    require(counts["distinct_doi_included"]>0 and counts["distinct_doi_excluded"]>0,"No scoreable external labels")
    result={"strategy":a.strategy,"nominal_row_budget":sum(q["rows"] for q in plan["queries"]),
            "actual_database_rows":sum(q["returned"] for q in report["searches"]), "notice":NOTICE,"review":a.review,"review_doi":spec["review_doi"],
            "dataset_commit":DATASET_COMMIT,"label_blob":spec["blob"],"label_sha256":sha(data),
            "label_counts":counts,"conflicting_dois":conflicts,
            "review_report":report,"comparison":evaluate(report,mapping)}
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="review_report"},ensure_ascii=False),flush=True)
    if not report["execution_complete"]:raise SystemExit(1)


if __name__=="__main__":main()
