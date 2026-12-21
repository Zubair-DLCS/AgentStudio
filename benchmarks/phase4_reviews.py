"""Local Phase 4B review coordinator. Never calls a model or infers a label."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from benchmarks.phase4_cross_domain import (
    DOMAINS, LABELS, PROTOCOL, SEED, identifier, index_unique, load_corpus,
    nonblank, read_json, require, sha, validate_gold,
)
from benchmarks.phase4_review_intake import write_json


def assemble(intake):
    sheet = read_json(intake / "screening-and-claim-authoring.json")
    require(sheet["protocol"] == "phase4b-review-intake-v1", "Unexpected worksheet")
    rows = index_unique(sheet["papers"], "paper_id")
    papers, cases, versions, seen = [], [], set(), set()
    for pid, row in rows.items():
        if row["eligibility"] == "exclude":
            require(identifier(row["reviewer_id"]) and nonblank(row["exclusion_reason"]),
                    "Document exclusion: " + pid)
            continue
        require(row["eligibility"] == "include" and row["full_text_reviewed"] is True
                and identifier(row["reviewer_id"]) and not row.get("exclusion_reason"),
                "Incomplete screening: " + pid)
        path = intake / (pid + ".json")
        require(path.resolve().parent == intake.resolve() and row["evidence_file"] == path.name
                and sha(path.read_bytes()) == row["evidence_file_sha256"], "Changed evidence: " + pid)
        evidence = read_json(path)
        p = evidence["paper"]
        require(all(p[k] == row[k] for k in ("paper_id", "doi", "domain", "title")),
                "Paper identity mismatch: " + pid)
        papers.append({k: p[k] for k in ("paper_id", "domain", "doi", "title",
                                         "license", "source_url", "pdf_sha256")})
        versions.add(p["pypdf_version"])
        claims = index_unique(row["claims"], "claim_id")
        require(set(claims) == {f"{pid}-{n}" for n in range(1, 6)}, "Expected five claims: " + pid)
        for cid, c in claims.items():
            require(set(c) == {"claim_id", "claim", "page", "start", "end"},
                    "Unexpected claim field: " + cid)
            claim = c["claim"]
            require(nonblank(claim) and len(claim) <= 2000, "Invalid claim: " + cid)
            key = " ".join(claim.casefold().split())
            require(key not in seen, "Duplicate claim: " + cid)
            seen.add(key)
            page, start, end = c["page"], c["start"], c["end"]
            require(all(type(v) is int for v in (page, start, end))
                    and 1 <= page <= len(evidence["pages"]), "Invalid locator: " + cid)
            record = evidence["pages"][page - 1]
            text = record["text"]
            require(record["page"] == page and sha(text) == record["sha256"]
                    and 0 <= start < end <= len(text) and end - start <= 12000
                    and text[start:end].strip(), "Invalid evidence span: " + cid)
            cases.append(dict(c, paper_id=pid, page_sha256=sha(text),
                              passage_sha256=sha(text[start:end]), passage=text[start:end]))
    require(Counter(p["domain"] for p in papers) == Counter({d: 20 for d in DOMAINS}),
            "Replace exclusions to reach 20 eligible papers per domain")
    require(len(versions) == 1 and all(len({p[k] for p in papers}) == 100
                                      for k in ("doi", "pdf_sha256")), "Inconsistent or duplicate papers")
    return papers, cases, versions.pop()


def blank(cases):
    return {"reviewer_id": None, "blind_to_model_outputs": None, "cases": cases,
            "answers": [{"claim_id": c["claim_id"], "label": None, "rationale": None} for c in cases]}


def answers(packet, cases):
    rid = packet["reviewer_id"]
    require(identifier(rid) and packet["blind_to_model_outputs"] is True, "Missing blind reviewer")
    require(packet["cases"] == cases, "Reviewer evidence changed")
    rows = index_unique(packet["answers"], "claim_id")
    require(set(rows) == {c["claim_id"] for c in cases}, "Incomplete or extra answers")
    for cid, r in rows.items():
        require(r["label"] in LABELS and nonblank(r["rationale"]), "Incomplete answer: " + cid)
    return {cid: dict(reviewer_id=rid, blind_to_model_outputs=True, label=r["label"],
                      rationale=r["rationale"]) for cid, r in rows.items()}


def compare(cases, first, second):
    left, right = answers(first, cases), answers(second, cases)
    require(first["reviewer_id"].casefold() != second["reviewer_id"].casefold(),
            "Reviewers must be distinct")
    pairs = {cid: [left[cid], right[cid]] for cid in left}
    conflicts = [c for c in cases if left[c["claim_id"]]["label"] != right[c["claim_id"]]["label"]]
    n = len(cases)
    observed = (n - len(conflicts)) / n
    a, b = [Counter(r["label"] for r in group.values()) for group in (left, right)]
    expected = sum(a[k] * b[k] for k in LABELS) / (n * n)
    stats = {"claims": n, "disagreements": len(conflicts), "agreement": observed,
             "cohen_kappa": (observed - expected) / (1 - expected) if expected < 1 else None}
    return pairs, conflicts, stats


def resolve(pairs, conflicts, third):
    require(bool(conflicts) == (third is not None), "Supply adjudication only for disagreements")
    resolutions = answers(third, conflicts) if conflicts else {}
    gold = []
    for cid, reviews in pairs.items():
        provenance = {"kind": "dual_review", "reviews": reviews}
        decision = reviews[0]
        if cid in resolutions:
            decision = resolutions[cid]
            require(all(decision["reviewer_id"].casefold() != r["reviewer_id"].casefold()
                        for r in reviews), "Distinct adjudicator required")
            provenance["adjudication"] = decision
        item = dict(claim_id=cid, label=decision["label"], rationale=decision["rationale"],
                    provenance=provenance)
        validate_gold(item)
        gold.append(item)
    return gold


def prepare(args, out):
    papers, cases, version = assemble(args.intake)
    if args.mode == "packets":
        for name in ("A", "B"):
            write_json(out / (name + ".json"), blank(cases))
        return {"claims": len(cases), "labels": 0}
    pairs, conflicts, stats = compare(cases, read_json(args.first), read_json(args.second))
    write_json(out / "agreement.json", stats)
    if args.mode == "compare":
        if conflicts:
            write_json(out / "third.json", blank(conflicts))
        return stats
    gold = resolve(pairs, conflicts, read_json(args.third) if args.third else None)
    write_json(out / "gold.json", gold)
    (out / "papers").mkdir()
    for p in papers:
        filename = p["paper_id"] + ".pdf"
        src = args.root / ("phase4-acquire-" + p["domain"]) / "papers" / filename
        require(src.resolve().is_relative_to(args.root.resolve()), "PDF outside acquisition root")
        shutil.copyfile(src, out / "papers" / filename)
    manifest = dict(protocol=PROTOCOL, selection_seed=SEED, pypdf_version=version,
                    sampling_description=args.sampling, papers=papers,
                    cases=[{k: v for k, v in c.items() if k != "passage"} for c in cases],
                    gold_sha256=sha((out / "gold.json").read_bytes()))
    write_json(out / "manifest.json", manifest)
    digest, ready = load_corpus(out)
    return dict(stats, manifest_sha256=digest, validated=len(ready))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("packets", "compare", "freeze"):
        cmd = modes.add_parser(mode)
        for arg in ["intake", "output"] + ([] if mode == "packets" else ["first", "second"]):
            cmd.add_argument("--" + arg, type=Path, required=True)
        if mode == "freeze":
            cmd.add_argument("--third", type=Path)
            cmd.add_argument("--root", type=Path, required=True)
            cmd.add_argument("--sampling", required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "Choose a new output folder")
    with TemporaryDirectory(dir=args.output.parent) as temp:
        out = Path(temp) / "bundle"
        out.mkdir()
        result = prepare(args, out)
        out.rename(args.output)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
