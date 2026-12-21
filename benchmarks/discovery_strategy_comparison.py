"""Equal-budget comparison on three additional public SYNERGY reviews.

The query plans use published eligibility descriptions, not individual
included/excluded study identifiers. Public labels are scored after discovery.
This is an exploratory engineering comparison, not a held-out research claim.
"""
import argparse
import json
from pathlib import Path

import httpx

from backend.slr import VERSION_V2, PacedClient, require, run, sha
from benchmarks.published_review_discovery import DATASET_COMMIT, evaluate, labels_from_csv, protocol

REVIEWS = {
    "Adamo_2021": {
        "review_doi":"10.1007/s10270-020-00847-w",
        "blob":"9dc5dbef80499ba57da4b3ca91d4965264f77f48",
        "question":"Which original or adapted metamodels describe business processes or business process modeling languages?",
        "queries":["business process metamodel modeling language","business process meta model BPM modeling","business process modelling language conceptual metamodel"],
        "years":[1900,2020],"include":["business process","business processes","metamodel","meta model","BPMN"]},
    "Greca_2023": {
        "review_doi":"10.1145/3579851",
        "blob":"41b0f0bed8028b13fabe14ff259f39e5aafdbf3e",
        "question":"Which regression testing techniques, evaluation metrics and industrial case studies address practical software regression testing?",
        "queries":["software regression testing industrial empirical techniques","regression test selection prioritization real software","regression testing case study practice metrics"],
        "years":[1900,2023],"include":["regression","test selection","test prioritization","test suite"]},
    "Wolters_2018": {
        "review_doi":"10.1016/j.jalz.2018.01.007",
        "blob":"91fff54c358f31bb1d1fc0d545080131dcbae313",
        "question":"What associations between coronary heart disease or heart failure and incident dementia are reported in longitudinal cohort studies?",
        "queries":["coronary heart disease incident dementia cohort","heart failure dementia longitudinal cohort study","myocardial infarction coronary disease Alzheimer dementia risk"],
        "years":[1900,2018],"include":["dementia","Alzheimer","cognitive","heart failure","coronary","myocardial"]},
}
NOTICE = ("Equal nominal returned-row budgets (75), identical concept queries, title rules and publication filters. "
          "The paired strategy changes query fields, budget allocation and record order, not screening. "
          "Both arms use live changing Crossref results and public DOI-matched SYNERGY selection labels. "
          "Unmatched records are unknown; missing DOI labels limit the denominator. "
          "This is discovery/metadata screening, not exhaustive review or clinical verification. "
          "No recovery threshold, training, or held-out validity claim.")


def plan(spec, strategy):
    p = protocol(spec)
    if strategy == "paired":
        p["protocol"] = VERSION_V2
        p["queries"] = [dict(query=q,rows=n,field=f) for q in spec["queries"]
                        for n,f in ((13,"bibliographic"),(12,"title"))]
    else:
        require(strategy == "original", "Unknown strategy")
    require(sum(q["rows"] for q in p["queries"]) == 75 and not p["seed_dois"], "Unequal or seeded budget")
    return p


def label_scope(counts, recovery_only=False):
    """Keep the original two-class gate; allow a separately declared recovery-only analysis."""
    require(counts.get("distinct_doi_included", 0)>0, "No scoreable included DOI labels")
    excluded=counts.get("distinct_doi_excluded",0)
    if recovery_only:
        require(excluded==0, "Recovery-only amendment requires no excluded DOI labels")
        return "positive_only_recovery"
    require(excluded>0, "No scoreable external labels")
    return "two_class_matched_labels"


def compare(report, mapping, scope):
    result=evaluate(report,mapping)
    if scope=="positive_only_recovery":
        require(not any(v==0 for v in mapping.values()), "Unexpected negative label in recovery-only analysis")
        for stage in result["stages"].values():
            # Precision on a positive-only lookup is not a measurable quantity.
            stage["precision_among_matched_labels"]=None
        result["precision_unavailable_reason"]="no_excluded_studies_with_resolvable_dois"
    else:
        require(scope=="two_class_matched_labels", "Unknown label scope")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review", choices=REVIEWS, required=True)
    p.add_argument("--strategy", choices=("original","paired"), required=True)
    p.add_argument("--labels", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--recovery-only", action="store_true", help="Explicit positive-only amendment; do not report precision")
    a = p.parse_args()
    require(not a.output.exists(), "Do not overwrite results")
    spec = REVIEWS[a.review]
    data = a.labels.read_bytes()
    counts, mapping, conflicts = labels_from_csv(data, spec["blob"])
    require(not a.recovery_only or a.review=="Greca_2023", "Recovery-only amendment is restricted to Greca_2023")
    scope=label_scope(counts,a.recovery_only)
    print(json.dumps({"label_scope":scope,"label_counts":counts,"label_sha256":sha(data)}),flush=True)
    with httpx.Client(timeout=30, follow_redirects=False, headers={"User-Agent":"AgentStudioResearch/0.4"}) as c:
        report = run(plan(spec,a.strategy), PacedClient(c), metadata_only=True,
                     notify=lambda stage,msg: print(json.dumps({"stage":stage,"message":msg}),flush=True))
    result = {"notice":NOTICE,"review":a.review,"review_doi":spec["review_doi"],"strategy":a.strategy,
              "dataset_commit":DATASET_COMMIT,"label_blob":spec["blob"],"label_sha256":sha(data),
              "label_counts":counts,"conflicting_dois":conflicts,
              "label_scope":scope,"review_report":report,"comparison":compare(report,mapping,scope)}
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="review_report"},ensure_ascii=False),flush=True)
    if not report["execution_complete"]: raise SystemExit(1)


if __name__ == "__main__":
    main()
