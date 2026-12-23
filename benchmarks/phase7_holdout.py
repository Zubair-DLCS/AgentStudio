"""Prospectively fixed, separate cross-domain comparison of search fields.

The public labels are not secret. Only the annotation identifiers and aggregate
scoreability were inspected in preflight; no labeled titles or DOI seeds were
used to design search queries. This is a metadata-only experiment.
"""
import argparse
import json
from pathlib import Path

import httpx

from backend.slr import PacedClient, canonical, require, sha
from benchmarks.phase7_retrieval import discover, score
from benchmarks.published_review_discovery import DATASET_COMMIT, labels_from_csv, protocol

COHORT = {
    "Ali_2024": {
        "review_doi": "10.1007/s12599-024-00868-5",
        "blob": "a8ccfd932b0356a4627373567aa3ce82eb489d68",
        "sha256": "8cde6f42b134a98f40110e3d1808978c03859223927590a560b2a14d50939ad2",
        "counts": [106, 1924],
        "question": "How are waiting times identified and analyzed using business process data?",
        "queries": ["business process waiting time identification analysis",
                    "process mining waiting time event logs",
                    "business process delay analysis data driven"],
        "years": [1900, 2024],
        "include": ["process", "waiting", "delay", "event log", "workflow"],
    },
    "Appenzeller-Herzog_2019": {
        "review_doi": "10.1111/liv.14179",
        "blob": "a838d7d65c8ea11adad466094afc87fe5c0a4df2",
        "sha256": "9d19a60a05e4e5e69869aff29471caf5fc1dbd99a61799cc39506ed573125af3",
        "counts": [15, 1446],
        "question": "What is the comparative effectiveness of common therapies for Wilson disease in controlled studies?",
        "queries": ["Wilson disease treatment comparative effectiveness",
                    "Wilson disease controlled clinical trial therapy",
                    "Wilson disease treatment therapeutic outcomes"],
        "years": [1900, 2019],
        "include": ["wilson", "hepatolenticular", "copper"],
    },
    "Viguie_2020": {
        "review_doi": "10.1088/1748-9326/abc044",
        "blob": "57ba975037694f0202dd6affb1e87920fb9be413",
        "sha256": "9e2b2e4ef877b78ea00c5f1be19412f6a8ea95159909c322504d4d377c73af92",
        "counts": [292, 4951],
        "question": "When does climate adaptation increase energy demand?",
        "queries": ["climate adaptation increased energy demand",
                    "climate adaptation energy consumption buildings cooling",
                    "climate change adaptation electricity demand energy use"],
        "years": [1900, 2021],
        "include": ["energy", "electricity", "cooling", "adaptation", "climate"],
    },
}
NOTICE = ("Separate prospective public-label cohort, not a secret test set or exhaustive review. "
          "Prespecified paired comparison; exact DOI subset only. Unknowns are not exclusions. "
          "No scientific readiness threshold is replaced or relaxed.")

def checked_labels(data, spec):
    require(sha(data) == spec["sha256"], "Pinned label SHA256 mismatch")
    counts, labels, conflicts = labels_from_csv(data, spec["blob"])
    require([counts["distinct_doi_included"], counts["distinct_doi_excluded"]] == spec["counts"],
            "Pinned scoreable denominator mismatch")
    return counts, labels, conflicts

def evaluate(review, data, client, notify=lambda *_: None):
    spec = COHORT[review]
    counts, labels, conflicts = checked_labels(data, spec)
    # Neither data nor mapping is passed to the search engine.
    plan = protocol(spec, "expanded")
    report = discover(plan, client, notify)
    metrics = score(report, labels)
    unavailable = sum(r["status"] == "metadata_unavailable" for r in report["records"])
    return {"review": review, "review_doi": spec["review_doi"], "dataset_commit": DATASET_COMMIT,
            "cohort_sha256": sha(canonical(COHORT)), "label_blob": spec["blob"],
            "label_sha256": sha(data), "label_counts": counts, "conflicts": conflicts,
            "notice": NOTICE, "metrics": metrics, "metadata_unavailable": unavailable,
            "execution_complete": report["execution_complete"] and not unavailable,
            "report": report}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review", choices=COHORT, required=True)
    p.add_argument("--labels", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    require(not a.output.exists(), "Do not overwrite results")
    with httpx.Client(timeout=30, follow_redirects=False,
                      headers={"User-Agent": "AgentStudioResearch/0.8"}) as c:
        result = evaluate(a.review, a.labels.read_bytes(), PacedClient(c),
                          lambda stage,msg: print(stage,msg,flush=True))
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="report"}),flush=True)
    if not result["execution_complete"]:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
