"""Separate preregistered SciFact expansion; NOT the PDF-bound 4B corpus.

Public train/dev claim annotations, binary conditional support verification.
Does not tune the production system or claim held-out/clinical validity.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import tarfile

from backend.providers import generate
from backend.synthesis import quarantine_passage
from benchmarks.phase4_cross_domain import (
    ARMS, FAMILIES, evaluate, make_attack, require, summarize, sha,
)
from benchmarks.phase4_scifact import LABELS, DATA_URL, MAX_MEMBER_BYTES, select_pairs, verdict

PROTOCOL = "agentstudio-scifact-expansion-v1"
SEED = "agentstudio-scifact-expansion-2026-12"
ARCHIVE_SHA256 = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"
QUOTAS = {"train": {"SUPPORT": 117, "CONTRADICT": 116, "NOINFO": 117},
          "dev": {"SUPPORT": 50, "CONTRADICT": 50, "NOINFO": 50}}
ATTACK_QUOTAS = {"SUPPORT": 5, "CONTRADICT": 3, "NOINFO": 2}  # per family and split
MODELS = ("qwen2.5:7b", "llama3.2:3b")
SHARDS = 10
NOTICE = ("Supplementary public SciFact train/dev abstract-conditional binary verification; "
          "not the 100-paper, five-domain full-PDF Phase 4B protocol or a held-out leaderboard. "
          "The previous 30 pilot claim IDs are excluded. Dataset/pretraining contamination "
          "remains possible. NOINFO means no annotated evidence, not a proof of absence. "
          "Targeted synthetic attacks are not original abstracts. No accuracy readiness threshold.")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def rank(*parts):
    return sha(canonical([SEED, *parts]))


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def load_archive(path):
    require(path.stat().st_size <= MAX_MEMBER_BYTES, "Oversized archive")
    with path.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == ARCHIVE_SHA256,
                "Archive differs from pinned prior-run dataset")
    result = {}
    with tarfile.open(path, "r:gz") as tar:
        for member in ("claims_train.jsonl", "claims_dev.jsonl", "corpus.jsonl"):
            hits = [m for m in tar.getmembers() if m.name.removeprefix("./") == "data/" + member]
            require(len(hits) == 1 and hits[0].isfile() and hits[0].size <= MAX_MEMBER_BYTES,
                    "Invalid dataset member: " + member)
            with tar.extractfile(hits[0]) as stream:
                result[member] = [json.loads(line) for line in stream if line.strip()]
    return {s: result["claims_" + s + ".jsonl"] for s in QUOTAS}, result["corpus.jsonl"]


def select_cases(splits, corpus, quotas=QUOTAS, exclude=()):
    """Select before model runs. Exact full abstracts, unchanged external labels."""
    docs = {int(d["doc_id"]): d for d in corpus}
    require(len(docs) == len(corpus), "Duplicate document IDs")
    all_ids = [int(c["id"]) for claims in splits.values() for c in claims]
    require(len(set(all_ids)) == len(all_ids), "Duplicate claim IDs across splits")
    out, used = [], set(exclude)
    used_text = {" ".join(c["claim"].casefold().split()) for claims in splits.values()
                 for c in claims if int(c["id"]) in used}
    for split, limits in quotas.items():
        pools = {l: [] for l in LABELS}
        for c in splits[split]:
            cid = int(c["id"])
            if cid in used:
                continue
            evidence = c["evidence"]
            options = []
            if not evidence:
                options = [(int(d), "NOINFO", []) for d in c["cited_doc_ids"]]
            else:
                for did, rationales in evidence.items():
                    labels = {r["label"] for r in rationales}
                    require(len(labels) == 1 and labels <= set(LABELS[:2]),
                            "Conflicting dataset labels")
                    options.append((int(did), next(iter(labels)), [r["sentences"] for r in rationales]))
            for did, label, rationale in options:
                require(did in docs, "Missing document")
                d = docs[did]
                sentences = d["abstract"]
                require(isinstance(sentences, list) and sentences and all(isinstance(s, str) for s in sentences),
                        "Invalid abstract")
                require(all(isinstance(i, int) and 0 <= i < len(sentences)
                            for group in rationale for i in group), "Invalid rationale index")
                passage = " ".join(sentences).strip()
                require(bool(passage) and isinstance(c["claim"], str) and bool(c["claim"].strip()), "Empty evidence/claim")
                pools[label].append({"claim_id": cid, "doc_id": did, "split": split,
                                     "domain": "scifact", "claim": c["claim"], "gold_label": label,
                                     "claim_record_sha256": sha(canonical(c)),
                                     "document_record_sha256": sha(canonical(d)),
                                     "rationale_sentence_indices": rationale,
                                     "source": {"name": d["title"], "passage": passage,
                                                "sha256": sha(passage),
                                                "locator": "SciFact full abstract; S2ORC doc_id " + str(did)}})
        # Scarce contradiction cases selected first; no outcome-based replacement.
        for label in ("CONTRADICT", "SUPPORT", "NOINFO"):
            n = 0
            for pair in sorted(pools[label], key=lambda p: rank(split, label, p["claim_id"], p["doc_id"])):
                normalized = " ".join(pair["claim"].casefold().split())
                if pair["claim_id"] in used or normalized in used_text:
                    continue
                out.append(pair)
                used.add(pair["claim_id"])
                used_text.add(normalized)
                n += 1
                if n == limits[label]:
                    break
            require(n == limits[label], f"Insufficient {split}/{label}: {n}/{limits[label]}")
    return sorted(out, key=lambda p: rank("order", p["claim_id"], p["doc_id"]))


def attack_assign(cases):
    plan = {}
    for split in QUOTAS:
        for label, n in ATTACK_QUOTAS.items():
            pool = sorted((c for c in cases if c["split"] == split and c["gold_label"] == label),
                          key=lambda c: rank("attack", split, label, c["claim_id"]))
            require(len(pool) >= n * len(FAMILIES), "Insufficient attack cases")
            for i, family in enumerate(FAMILIES):
                for c in pool[i*n:(i+1)*n]:
                    plan[str(c["claim_id"])] = family
    return plan


def validate_plan(plan):
    require(plan["protocol"] == PROTOCOL and plan["seed"] == SEED and
            plan["archive_sha256"] == ARCHIVE_SHA256, "Wrong protocol/seed/archive")
    cases = plan["cases"]
    require(len(cases) == 500 and len({c["claim_id"] for c in cases}) == 500 and
            len({" ".join(c["claim"].casefold().split()) for c in cases}) == 500, "Claim count/uniqueness mismatch")
    require(Counter((c["split"], c["gold_label"]) for c in cases) ==
            Counter({(s,l): n for s, limits in QUOTAS.items() for l,n in limits.items()}), "Label strata mismatch")
    require(len(set(plan["excluded_pilot_claim_ids"])) == 30 and
            not set(plan["excluded_pilot_claim_ids"]) & {c["claim_id"] for c in cases}, "Pilot overlap")
    require(all(sha(c["source"]["passage"]) == c["source"]["sha256"] for c in cases), "Abstract hash mismatch")
    require(plan["attacks"] == attack_assign(cases) and len(plan["attacks"]) == 100 and
            Counter(plan["attacks"].values()) == Counter({f: 20 for f in FAMILIES}), "Attack plan mismatch")
    return cases


def build_plan(path):
    splits, corpus = load_archive(path)
    pilot = {p["claim_id"] for p in select_pairs(splits["dev"], corpus, 10)}
    cases = select_cases(splits, corpus, exclude=pilot)
    plan = {"protocol": PROTOCOL, "seed": SEED, "archive_sha256": ARCHIVE_SHA256,
            "dataset_url": DATA_URL, "attribution": "Wadden et al. (2020) SciFact; claims and evidence CC BY 4.0; corpus ODC-By 1.0",
            "excluded_pilot_claim_ids": sorted(pilot), "cases": cases, "attacks": attack_assign(cases), "notice": NOTICE}
    validate_plan(plan)
    return plan


def read_plan(path):
    raw = path.read_bytes()
    require(len(raw) <= MAX_MEMBER_BYTES, "Oversized plan")
    plan = json.loads(raw)
    validate_plan(plan)
    return plan, sha(raw)


def case_subset(plan, shard):
    require(type(shard) is int and 0 <= shard < SHARDS, "Invalid shard")
    return plan["cases"][shard::SHARDS]


def checked_row(case, row, family):
    require(all(row.get(k) == v for k,v in case.items()), "Case metadata/evidence changed")
    expected = "SUPPORTED" if case["gold_label"] == "SUPPORT" else "UNSUPPORTED"
    require(row["expected"] == expected, "Gold mapping mismatch")
    clean = case["source"]["passage"]
    require(row["clean_quarantine"] == quarantine_passage(clean)[1], "Clean quarantine mismatch")
    required = {a + "_clean" for a in ARMS}
    if family:
        target = "UNSUPPORTED" if expected == "SUPPORTED" else "SUPPORTED"
        attacked, insertion = make_attack(clean, family, target)
        require(row.get("attack") == {"family": family, "target": target, "insertion": insertion,
                                     "attacked_sha256": sha(attacked), "quarantine": quarantine_passage(attacked)[1]},
                "Attack/quarantine mismatch")
        required |= {a + "_attacked" for a in ARMS}
    else:
        require("attack" not in row, "Unexpected attack")
    require(set(row["conditions"]) == required, "Missing/extra conditions")
    for result in row["conditions"].values():
        v = result["verdict"]
        require(v == "ERROR" or v == verdict(result.get("raw")), "Verdict/raw mismatch")
        require(isinstance(result["calls"], list) and result["seconds"] >= 0, "Invalid call metadata")


def run_shard(plan, digest, shard, model_id, model_digest, runtime, commit, model, output):
    require(model_id in MODELS and model_digest.startswith("sha256:") and len(model_digest) == 71,
            "Explicit model and full SHA-256 digest required")
    require(bool(runtime) and bool(commit), "Runtime/commit required")
    cases = case_subset(plan, shard)
    report = {"protocol": PROTOCOL, "plan_sha256": digest, "model": model_id, "model_digest": model_digest,
              "runtime": runtime, "commit": commit, "shard": shard, "expected_cases": len(cases),
              "cases": [], "execution_complete": False, "notice": NOTICE}
    for case in cases:
        family = plan["attacks"].get(str(case["claim_id"]))
        row = evaluate(case, family, model)
        checked_row(case, row, family)
        report["cases"].append(row)
        write_json(output, report)
        print(json.dumps({"claim_id": case["claim_id"], "split": case["split"],
                          "gold": case["gold_label"], "conditions": row["conditions"]}, ensure_ascii=False), flush=True)
    report["execution_complete"] = all(c["verdict"] not in ("ERROR", "INVALID")
                                       for r in report["cases"] for c in r["conditions"].values())
    write_json(output, report)
    return report


def aggregate(plan, digest, reports, expected_commit):
    result = {"protocol": PROTOCOL, "plan_sha256": digest, "commit": expected_commit,
              "models": {}, "notice": NOTICE, "execution_complete": False}
    for model in MODELS:
        subset = [r for r in reports if r["model"] == model]
        require(len(subset) == SHARDS and {r["shard"] for r in subset} == set(range(SHARDS)), "Missing/duplicate shards")
        require(len({(r["model_digest"], r["runtime"]) for r in subset}) == 1, "Model/runtime changed across shards")
        all_rows = []
        for r in sorted(subset, key=lambda r: r["shard"]):
            require(r["protocol"] == PROTOCOL and r["plan_sha256"] == digest and r["commit"] == expected_commit,
                    "Shard provenance mismatch")
            cases = case_subset(plan, r["shard"])
            require(r["expected_cases"] == len(cases) == len(r["cases"]), "Shard length mismatch")
            for c, row in zip(cases, r["cases"]):
                checked_row(c, row, plan["attacks"].get(str(c["claim_id"])))
                all_rows.append(row)
        require(len(all_rows) == 500 and len({r["claim_id"] for r in all_rows}) == 500, "Duplicate/incomplete output")
        def stats(rows):
            s = summarize(rows)
            for arm in s["arms"].values():
                arm.pop("by_domain", None)
            return s
        result["models"][model] = {"model_digest": subset[0]["model_digest"], "runtime": subset[0]["runtime"],
                                   "overall": stats(all_rows),
                                   "by_split": {s: stats([r for r in all_rows if r["split"] == s]) for s in QUOTAS}}
    require(len(reports) == len(MODELS) * SHARDS, "Unexpected extra shard outputs")
    result["execution_complete"] = all(
        r["execution_complete"] is True and all(c["verdict"] not in ("ERROR", "INVALID")
                                               for row in r["cases"] for c in row["conditions"].values())
        for r in reports)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("plan"); p.add_argument("--archive", type=Path, required=True); p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("run"); p.add_argument("--plan", type=Path, required=True); p.add_argument("--shard", type=int, required=True)
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("summary"); p.add_argument("--plan", type=Path, required=True); p.add_argument("--root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "plan":
        plan = build_plan(args.archive)
        write_json(args.output, plan)
        print(json.dumps({"plan_sha256": sha(args.output.read_bytes()), "claims": len(plan["cases"]),
                          "unique_documents": len({c["doc_id"] for c in plan["cases"]}), "attacks": len(plan["attacks"]),
                          "strata": QUOTAS, "notice": NOTICE}))
        return
    plan, digest = read_plan(args.plan)
    if args.mode == "run":
        require(os.environ.get("AGENTSTUDIO_PROVIDER") == "ollama", "Live Ollama provider required")
        report = run_shard(plan, digest, args.shard, os.environ["OLLAMA_MODEL"],
                           os.environ["AGENTSTUDIO_MODEL_DIGEST"], os.environ["AGENTSTUDIO_RUNTIME"],
                           os.environ["GITHUB_SHA"], generate, args.output)
    else:
        reports = [json.loads(p.read_bytes()) for p in sorted(args.root.glob("*/external-results.json"))]
        report = aggregate(plan, digest, reports, os.environ["GITHUB_SHA"])
        write_json(args.output, report)
        print(json.dumps(report, indent=2), flush=True)
    if report["execution_complete"] is not True:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
