"""Frozen, previously untested SYNERGY review cohort; no label-derived queries."""
import argparse
import json
from pathlib import Path
import httpx

from backend.slr import FUSION_VERSION, PacedClient, canonical, require, run, sha, validate_protocol
from benchmarks.published_review_discovery import DATASET_COMMIT, REVIEWS as DEVELOPMENT, labels_from_csv, protocol
from benchmarks.phase5_discovery import score

COHORT = {
    "Dornauer_2023": {
        "review_doi": "10.1109/mobilsoft59058.2023.00017",
        "blob": "16e888c4ce470a5456354b4cc6170ac5f33df83c",
        "question": "Which energy-saving strategies for mobile web apps and energy measurement methods have been studied?",
        "queries": ["energy saving strategies mobile web applications",
                    "mobile web app energy consumption measurement",
                    "mobile browser energy efficiency software"],
        "additional_queries": ["mobile web energy optimization", "smartphone browser power consumption",
                               "energy profiling mobile web applications"],
        "years": [1900, 2023],
        "include": ["energy", "power", "battery", "consumption", "efficiency"],
        "europe_rows": 10,
        "europe_queries": ['TITLE_ABS:("mobile web" AND energy)',
                           'TITLE_ABS:(browser AND "power consumption")',
                           'TITLE_ABS:("web application" AND "energy efficiency")'],
    },
    "Bosch_2023": {
        "review_doi": "10.1136/rmdopen-2023-003379",
        "blob": "9c30139f98be15ea936b7e69ed3cd56fb7ecdec0",
        "question": "What imaging methods are used for diagnosis, monitoring and outcome prediction of large vessel vasculitis?",
        "queries": ["large vessel vasculitis imaging diagnosis monitoring",
                    "giant cell arteritis imaging outcome prediction",
                    "Takayasu arteritis imaging diagnosis follow up"],
        "additional_queries": ["large vessel vasculitis ultrasound", "vasculitis positron emission tomography",
                               "magnetic resonance angiography arteritis"],
        "years": [1900, 2023],
        "include": ["vasculitis", "arteritis", "imaging", "ultrasound", "angiography", "tomography"],
        "europe_rows": 25,
        "europe_queries": ['TITLE_ABS:("large vessel vasculitis" OR "giant cell arteritis") AND TITLE_ABS:(imaging OR ultrasound)',
                           'TITLE_ABS:("Takayasu arteritis" OR vasculitis) AND TITLE_ABS:(angiography OR tomography)',
                           'TITLE_ABS:(vasculitis OR arteritis) AND TITLE_ABS:(imaging AND (monitoring OR diagnosis))'],
    },
    "Cozim-Melges_2024": {
        "review_doi": "10.1038/s44185-023-00034-2",
        "blob": "bb12b02cb19e9eaef9dc1b8e9e7ea7d0f03cb182",
        "question": "Which farming practices enhance biodiversity across biomes?",
        "queries": ["farming practices biodiversity agricultural ecosystems",
                    "agricultural management practices species diversity",
                    "agroecological farming biodiversity habitats"],
        "additional_queries": ["organic farming biodiversity", "crop diversification species richness",
                               "agroforestry biodiversity agricultural landscapes"],
        "years": [1900, 2024],
        "include": ["biodiversity", "diversity", "richness", "abundance", "species", "community", "communities"],
        "europe_rows": 10,
        "europe_queries": ['TITLE_ABS:(farming OR agriculture) AND TITLE_ABS:(biodiversity OR "species richness")',
                           'TITLE_ABS:(agroforestry OR agroecology) AND TITLE_ABS:(biodiversity OR diversity)',
                           'TITLE_ABS:("organic farming" OR "crop diversification") AND TITLE_ABS:(species OR biodiversity)'],
    },
}
STRATEGIES = ("crossref", "diversified", "domain_fusion")


def plan(review, strategy):
    require(review in COHORT and review not in DEVELOPMENT and strategy in STRATEGIES, "Unknown holdout/strategy")
    spec = COHORT[review]
    p = protocol(spec, "diversified" if strategy == "diversified" else "expanded")
    if strategy == "domain_fusion":
        n = spec["europe_rows"]
        cross = spec["queries"] + (spec["additional_queries"] if n == 10 else [])
        p["protocol"] = FUSION_VERSION
        p["queries"] = ([{"database":"Crossref","query":q,"rows":(150-3*n)//len(cross)} for q in cross]
                        + [{"database":"Europe PMC","query":q,"rows":n} for q in spec["europe_queries"]])
    validate_protocol(p)
    require(sum(q["rows"] for q in p["queries"]) == 150 and not p["seed_dois"], "Budget/seed drift")
    return p


def summarize(items):
    keys = {(r["review"], r["strategy"]) for r in items}
    require(keys == {(r,s) for r in COHORT for s in STRATEGIES} and len(items) == len(keys), "Incomplete/duplicate cohort")
    totals = {}
    for strategy in STRATEGIES:
        selected = [r for r in items if r["strategy"] == strategy]
        require(all(r["report"]["execution_complete"] and r["dataset_commit"] == DATASET_COMMIT
                    and r["protocol_sha256"] == sha(canonical(plan(r["review"], strategy)))
                    and r["label_blob"] == COHORT[r["review"]]["blob"] for r in selected), "Incomplete or changed experiment")
        for r in selected:
            peers = [p for p in items if p["review"] == r["review"]]
            require(all(p["label_counts"] == r["label_counts"] and p["label_sha256"] == r["label_sha256"] for p in peers), "Inconsistent labels")
        denominator = sum(r["label_counts"]["distinct_doi_included"] for r in selected)
        require(denominator > 0, "Empty included subset")
        counts = {stage:sum(r["comparison"]["stages"][stage]["known_included"] for r in selected)
                  for stage in ("discovered","retained_by_rules")}
        totals[strategy] = {"denominator":denominator, "actual_rows":sum(r["actual_rows"] for r in selected),
                            "counts":counts, "recall":{k:v/denominator for k,v in counts.items()}}
    return {"totals":totals,"notice":"Previously untested reviews from the same public dataset; not independently collected or guaranteed contamination-free. No scientific pass threshold."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review", choices=COHORT)
    p.add_argument("--strategy", choices=STRATEGIES)
    p.add_argument("--labels", type=Path)
    p.add_argument("--aggregate", type=Path)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    require(not a.output.exists(), "Do not overwrite results")
    if a.aggregate:
        result = summarize([json.loads(f.read_text()) for f in sorted(a.aggregate.rglob("holdout.json"))])
    else:
        require(a.review and a.strategy and a.labels, "Review, strategy and labels required")
        frozen = plan(a.review,a.strategy)
        with httpx.Client(timeout=30,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.5-holdout"}) as client:
            report = run(frozen,PacedClient(client),metadata_only=True,notify=lambda stage,msg: print(stage,msg,flush=True))
        data = a.labels.read_bytes()
        counts, labels, conflicts = labels_from_csv(data,COHORT[a.review]["blob"])
        require(counts["distinct_doi_included"] and counts["distinct_doi_excluded"],"Unscoreable labels")
        result = dict(review=a.review,strategy=a.strategy,dataset_commit=DATASET_COMMIT,
                      label_blob=COHORT[a.review]["blob"],label_sha256=sha(data),label_counts=counts,conflicts=conflicts,
                      review_doi=COHORT[a.review]["review_doi"],protocol_sha256=sha(canonical(frozen)),
                      actual_rows=sum(q["returned"] for q in report["searches"]),report=report,**score(report,labels))
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("report","comparison")} | (
        {"stages":result["comparison"]["stages"]} if not a.aggregate else {})),flush=True)
    if not a.aggregate and not result["report"]["execution_complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
