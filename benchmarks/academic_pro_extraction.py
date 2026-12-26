"""Paired same-budget SciFact abstract rationale audit against frozen PR18.
Development and disjoint claim/document evaluation cohorts; no label-derived
queries or source text in output. Not claim entailment or full-PDF validation.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
from statistics import mean

from backend.academic_analysis import analyze_document, digest
from benchmarks.academic_pro_scifact import ARCHIVE_SHA, abstract_lines, choose
from benchmarks.phase4_scifact import read_dataset

BASELINE_BLOB = "3f16edb43e3138ba793d863bb9a8742ce3886eae"
SEED = "academic-pro-extraction-disjoint-v1"
BUDGET = 5


def baseline_module(path):
    data = path.read_bytes()
    if hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() != BASELINE_BLOB:
        raise ValueError("Frozen baseline blob mismatch")
    spec = importlib.util.spec_from_file_location("frozen_academic_analysis", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.analyze_document


def cohorts(claims):
    dev = choose(claims)
    dev_ids = {c["id"] for c in dev}
    dev_docs = {d for c in dev for d in c["evidence"]}
    eligible = [c for c in claims if c["evidence"] and c["id"] not in dev_ids
                and not (set(c["evidence"]) & dev_docs)]
    unseen = sorted(eligible, key=lambda c: digest(f"{SEED}:{c['id']}"))[:40]
    if len(dev) != 30 or len(unseen) != 40:
        raise ValueError("Insufficient fixed disjoint claims")
    return {"development": dev, "disjoint": unseen}


def score(analyze, doc, claim, gold):
    lines = abstract_lines(doc)
    data = "\n".join(lines).encode()
    result = analyze("abstract.txt", data, claim)
    findings = result["categories"]["Findings"]
    if len(findings) > BUDGET:
        raise ValueError("Candidate budget changed")
    selected = set()
    for item in findings:
        idx = int(item["locator"].split()[-1]) - 1
        offset = item["offset"]
        excerpt = item["excerpt"]
        if not 0 <= idx < len(lines) or lines[idx][offset:offset+len(excerpt)] != excerpt:
            raise ValueError("Excerpt location mismatch")
        if item["source_sha256"] != digest(data) or item["passage_sha256"] != digest(excerpt):
            raise ValueError("Evidence hash mismatch")
        selected.add(idx)
    hits = len(selected & gold)
    return {"selected": sorted(selected), "hits": hits, "gold_count": len(gold),
            "recall": hits / len(gold), "precision_at_5": hits / BUDGET,
            "precision_selected": hits / max(1, len(selected)), "selected_count": len(selected)}


def evaluate(sample, docs, baseline):
    rows = []
    for claim in sample:
        for did, rationales in sorted(claim["evidence"].items()):
            doc = docs[did]
            gold = {i for r in rationales for i in r["sentences"]}
            if not gold or not gold <= set(range(len(doc["abstract"]))):
                raise ValueError("Invalid rationale")
            rows.append({"claim_id": claim["id"], "doc_id": did, "gold": sorted(gold),
                         "baseline": score(baseline, doc, claim["claim"], gold),
                         "candidate": score(analyze_document, doc, claim["claim"], gold)})
    return {"claim_count": len(sample), "pairs": len(rows),
            "metrics": {method: {key: mean(r[method][key] for r in rows)
                                 for key in ("recall", "precision_at_5", "precision_selected", "selected_count")}
                        for method in ("baseline", "candidate")}, "rows": rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if a.archive.stat().st_size > 64*1024*1024 or hashlib.sha256(a.archive.read_bytes()).hexdigest() != ARCHIVE_SHA:
        raise ValueError("SciFact archive identity mismatch")
    claims, corpus = read_dataset(a.archive)
    docs = {str(d["doc_id"]): d for d in corpus}
    if len(docs) != 5183:
        raise ValueError("Unexpected corpus size")
    baseline = baseline_module(a.baseline)
    results = {name: evaluate(sample, docs, baseline) for name, sample in cohorts(claims).items()}
    # A project-specific regression check for this opt-in candidate, not a
    # replacement for any existing scientific validation or release threshold.
    improved = all(r["metrics"]["candidate"]["recall"] > r["metrics"]["baseline"]["recall"]
                   and r["metrics"]["candidate"]["precision_at_5"] >= r["metrics"]["baseline"]["precision_at_5"]
                   for r in results.values())
    report = {"scope": "Paired SciFact dev subset and claim/document-disjoint subset, abstract rationale coverage only",
              "baseline_blob": BASELINE_BLOB, "archive_sha256": ARCHIVE_SHA, "budget": BUDGET,
              "seed": SEED, "cohorts": results, "comparison_passed": improved,
              "scientific_validation": "Not certified; human review and full-text validation outstanding"}
    a.output.write_text(json.dumps(report, indent=2))
    print(json.dumps({**{k: v for k, v in report.items() if k != "cohorts"},
                      "cohorts": {n: {k: v for k,v in r.items() if k != "rows"}
                                  for n,r in results.items()}}, indent=2))
    if not improved:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
