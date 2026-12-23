"""Equal-budget development-set comparison of cross-registry retrieval.
No label-derived seeds or queries. Published final decisions are not exhaustive truth.
"""
import argparse
import json
from pathlib import Path

import httpx

from backend.slr import FUSION_VERSION, PacedClient, canonical, require, run, sha
from benchmarks.published_review_discovery import (
    DATASET_COMMIT, REVIEWS, evaluate, labels_from_csv, protocol,
)

STRATEGIES = ("crossref", "fusion", "domain_fusion")
# Allocate more biomedical search budget to the biomedical registry.
EUROPE_ROWS = {"Abgaz_2023": 10, "Lewowski_2021": 10, "Brons_2024": 25}
# Exploratory second iteration: database-native fielded queries derived from
# the review topic, not from matched/missed DOI labels.
EUROPE_QUERIES = {
    "Abgaz_2023": [
        'TITLE_ABS:(microservice OR microservices) AND TITLE_ABS:(monolith OR monolithic)',
        'TITLE_ABS:("software architecture" AND "service decomposition")',
        'TITLE_ABS:("microservice extraction" OR "microservice migration")',
    ],
    "Lewowski_2021": [
        'TITLE_ABS:("code smell" OR "code smells") AND TITLE_ABS:("machine learning" OR prediction)',
        'TITLE_ABS:("software antipattern" OR "anti-pattern detection")',
        'TITLE_ABS:("code smell detection" OR "code smell classification")',
    ],
    "Brons_2024": [
        'TITLE_ABS:("physical activity" OR exercise) AND TITLE_ABS:("machine learning" OR "reinforcement learning")',
        'TITLE_ABS:("physical activity" OR walking) AND TITLE_ABS:(personalized OR adaptive) AND TITLE_ABS:(mhealth OR mobile)',
        'TITLE_ABS:("physical activity" OR exercise) AND TITLE_ABS:("just-in-time" OR "digital intervention")',
    ],
}


def plan(review_id, strategy):
    require(strategy in STRATEGIES, "Unknown strategy")
    spec = REVIEWS[review_id]
    p = protocol(spec, "expanded")
    if strategy == "fusion":
        n = EUROPE_ROWS[review_id]
        p["protocol"] = FUSION_VERSION
        p["queries"] = [
            {"database": db, "query": q, "rows": rows}
            for q in spec["queries"]
            for db, rows in (("Crossref", 50-n), ("Europe PMC", n))
        ]
    elif strategy == "domain_fusion":
        p["protocol"] = FUSION_VERSION
        n = EUROPE_ROWS[review_id]
        # Six diverse Crossref lanes for software engineering; three larger
        # lanes for the biomedical review. All strategies retain the 150 cap.
        cross = spec["queries"] + (spec["additional_queries"] if review_id != "Brons_2024" else [])
        rows = (150-3*n)//len(cross)
        p["queries"] = ([{"database":"Crossref", "query":q, "rows":rows} for q in cross]
                        + [{"database":"Europe PMC", "query":q, "rows":n} for q in EUROPE_QUERIES[review_id]])
    return p


def score(report, mapping):
    comparison = evaluate(report, mapping)
    included = {d for d, label in mapping.items() if label == 1}
    lanes = {}
    for r in report["records"]:
        for o in r["origins"]:
            if o["method"] == "database":
                db = report["searches"][o["query_index"]]["database"]
                lanes.setdefault(db, set()).add(r["doi"])
    by_database = {}
    for db in {s["database"] for s in report["searches"]}:
        found = lanes.get(db, set())
        others = set().union(*(v for k, v in lanes.items() if k != db))
        by_database[db] = {
            "unique_dois": len(found),
            "known_included": len(found & included),
            "exclusive_known_included": len((found-others) & included),
            "returned_rows": sum(s["returned"] for s in report["searches"] if s["database"] == db),
        }
    ranked = [r["doi"] for r in report["records"] if r["status"] == "retrieval_deferred"]
    return {"comparison": comparison, "by_database": by_database,
            "retained_recall_at_20": len(set(ranked[:20]) & included)/len(included) if included else None}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review", choices=REVIEWS, required=True)
    p.add_argument("--strategy", choices=STRATEGIES, required=True)
    p.add_argument("--labels", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    require(not a.output.exists(), "Do not overwrite evidence")
    frozen = plan(a.review, a.strategy)
    with httpx.Client(timeout=30, follow_redirects=False,
                      headers={"User-Agent":"AgentStudioResearch/0.5"}) as client:
        report = run(frozen, PacedClient(client), metadata_only=True,
                     notify=lambda stage, msg: print(stage, msg, flush=True))
    data = a.labels.read_bytes()
    counts, labels, conflicts = labels_from_csv(data, REVIEWS[a.review]["blob"])
    require(counts["distinct_doi_included"] and counts["distinct_doi_excluded"], "Unscoreable labels")
    result = dict(review=a.review, strategy=a.strategy, dataset_commit=DATASET_COMMIT,
                  label_sha256=sha(data), label_counts=counts, conflicts=conflicts,
                  nominal_rows=sum(q["rows"] for q in frozen["queries"]),
                  protocol_sha256=sha(canonical(frozen)), report=report,
                  notice="Previously evaluated reviews; exploratory development comparison, not holdout. DOI subset. Unknown labels are not negatives. A successful run is not a recall or readiness pass.",
                  **score(report, labels))
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("report","comparison")} | {"stages": result["comparison"]["stages"]}), flush=True)
    if not report["execution_complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
