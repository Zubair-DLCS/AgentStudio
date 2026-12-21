"""Post-hoc paired document-cluster bootstrap for the completed SciFact expansion.

Consumes immutable, previously downloaded workflow ZIPs. No new model calls,
label changes, selection changes, or claims of held-out performance.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
from zipfile import ZipFile

from benchmarks.phase4_external import (
    ARMS, MODELS, SHARDS, aggregate, require, sha, validate_plan,
)

BOOTSTRAP_SEED = 20261221
REPLICATES = 10_000
MAX_MEMBER = 32_000_000
NOTICE = (
    "Exploratory post-hoc percentile intervals from resampling source-document clusters "
    "with replacement; all claims in a drawn document are retained together and "
    "model/arm comparisons use identical draws. Split/label quotas are not preserved "
    "in resamples. Intervals describe sampling sensitivity within this public, purposive "
    "dataset; not population coverage, independent held-out accuracy, model-run variance, "
    "multiplicity-adjusted inference, retrieval or scientific readiness. Attacked "
    "intervals describe only the selected fixed attacks."
)


def read_member(path, name):
    with ZipFile(path) as z:
        info = z.getinfo(name)
        require(z.namelist().count(name) == 1 and not info.is_dir() and
                0 < info.file_size <= MAX_MEMBER, "Invalid ZIP member: " + name)
        return z.read(info)


def load_inputs(root, expected_plan, expected_commit):
    root = Path(root)
    inputs = [root / "phase4-external-plan.zip", root / "phase4-external-summary.zip"]
    raw = read_member(inputs[0], "external-plan.json")
    require(sha(raw) == expected_plan, "Frozen plan SHA256 mismatch")
    plan = json.loads(raw)
    cases = validate_plan(plan)
    reports = []
    for model in MODELS:
        short = {"qwen2.5:7b": "qwen25-7b", "llama3.2:3b": "llama32-3b"}[model]
        for shard in range(SHARDS):
            path = root / f"phase4-external-{short}-{shard}.zip"
            inputs.append(path)
            report = json.loads(read_member(path, "external-results.json"))
            require(report["model"] == model and report["shard"] == shard,
                    "Unexpected shard filename/provenance")
            reports.append(report)
    checked = aggregate(plan, expected_plan, reports, expected_commit)
    # Compare the immutable published aggregate rather than trusting a green status.
    with ZipFile(inputs[1]) as z:
        names = [n for n in z.namelist() if n.endswith(".json")]
    require(len(names) == 1, "Expected one aggregate JSON")
    require(json.loads(read_member(inputs[1], names[0])) == checked,
            "Published aggregate differs from recomputation")
    # Do not exclude invalid or errored verdicts from the metric denominators.
    rows = {m: {r["claim_id"]: r for report in reports if report["model"] == m
               for r in report["cases"]} for m in MODELS}
    hashes = {}
    for p in inputs:
        with p.open("rb") as f:
            hashes[p.name] = hashlib.file_digest(f, "sha256").hexdigest()
    return cases, rows, checked, hashes


def percentile(sorted_values, q):
    require(bool(sorted_values) and 0 <= q <= 1, "Invalid percentile")
    i = (len(sorted_values) - 1) * q
    lo = int(i)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (i - lo) * (sorted_values[hi] - sorted_values[lo])


def paired_clusters(cases, rows, group, *, replicates=REPLICATES, seed=BOOTSTRAP_SEED):
    require(group in ("clean", "attacked") and type(replicates) is int and
            1 <= replicates <= 100_000, "Invalid bootstrap configuration")
    require(len({c["claim_id"] for c in cases}) == len(cases), "Duplicate claims")
    keys = [(m, a) for m in MODELS for a in ARMS]
    grouped = defaultdict(list)
    for c in cases:
        cid = c["claim_id"]
        pair = [rows[m][cid] for m in MODELS]
        require(all(r["doc_id"] == c["doc_id"] and
                    r["expected"] == ("SUPPORTED" if c["gold_label"] == "SUPPORT" else "UNSUPPORTED")
                    for r in pair), "Case/source alignment mismatch")
        flags = ["attack" in r for r in pair]
        require(flags[0] == flags[1], "Attack pairing mismatch")
        if group == "attacked" and not flags[0]:
            continue
        grouped[c["doc_id"]].append([
            int(rows[m][cid]["conditions"][f"{a}_{group}"]["verdict"] ==
                rows[m][cid]["expected"]) for m, a in keys])
    require(len(grouped) >= 2, "Need at least two source-document clusters")
    # Every vector holds the number of claims and correct verdict counts per arm.
    vectors = [(len(rs), *map(sum, zip(*rs))) for _, rs in sorted(grouped.items())]
    n = len(vectors)
    labels = [m + "/" + a for m, a in keys]
    contrast_pairs = []
    for m in MODELS:
        for candidate, reference in (("quarantine_only", "raw"),
                                     ("protected", "raw"), ("protected", "quarantine_only")):
            contrast_pairs.append((m + "/" + candidate, m + "/" + reference))
    for a in ARMS:
        contrast_pairs.append((MODELS[0] + "/" + a, MODELS[1] + "/" + a))

    def estimates(weights):
        total = sum(w * vectors[i][0] for i, w in weights.items())
        accuracy = {label: sum(w * vectors[i][j+1] for i, w in weights.items()) / total
                    for j, label in enumerate(labels)}
        return {**accuracy, **{a + " minus " + b: accuracy[a] - accuracy[b]
                              for a, b in contrast_pairs}}

    points = estimates({i: 1 for i in range(n)})
    values = {k: [] for k in points}
    rng = random.Random(seed)
    for _ in range(replicates):
        weights = Counter(rng.choices(range(n), k=n))
        for k, v in estimates(weights).items():
            values[k].append(v)
    intervals = {}
    for k, array in values.items():
        array.sort()
        intervals[k] = {"estimate": points[k], "lower_95": percentile(array, .025),
                        "upper_95": percentile(array, .975)}
    return {"claims": sum(x[0] for x in vectors), "document_clusters": n,
            "replicates": replicates, "seed": seed, "accuracy_and_paired_differences": intervals}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--plan-sha256", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    require(not a.output.exists(), "Do not overwrite analysis")
    cases, rows, checked, hashes = load_inputs(a.root, a.plan_sha256, a.commit)
    result = {"notice": NOTICE, "plan_sha256": a.plan_sha256, "source_commit": a.commit,
              "input_zip_sha256": hashes, "execution_complete": checked["execution_complete"],
              "clean": paired_clusters(cases, rows, "clean"),
              "attacked": paired_clusters(cases, rows, "attacked")}
    a.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("notice", "execution_complete", "clean", "attacked")}, indent=2))


if __name__ == "__main__":
    main()
