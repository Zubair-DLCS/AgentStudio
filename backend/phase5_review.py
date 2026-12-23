"""Blinded independent title screening and claim-evidence review.
This local coordinator records declared human judgments; it authenticates neither
reviewers nor source bytes. Full-text eligibility remains a separate workflow.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from backend.slr import canonical, counts, doi_value, require, sha, validate_protocol

LABELS = {"screening": ("include", "exclude", "unclear"),
          "evidence": ("supported", "contradicted", "insufficient", "unclear")}
NOTICE = ("Title screening is not full-text eligibility. Evidence decisions concern cited "
          "passages only. Source licensing, authentic independence and full PDF verification "
          "remain separate requirements. No scientific threshold is changed.")


def template(report, mode):
    require(mode in LABELS, "Invalid review mode")
    validate_protocol(report["protocol"])
    require(sha(canonical(report["protocol"])) == report["protocol_sha256"], "Protocol hash mismatch")
    require(counts(report) == report["prisma"], "Ledger mismatch")
    records = report["records"]
    require(len({r["doi"] for r in records}) == len(records), "Duplicate DOI")
    cases, unavailable = [], []
    if mode == "screening":
        # Include machine-excluded papers; do not give reviewers the machine decisions.
        for r in records:
            m = r.get("metadata")
            if not m:
                unavailable.append(r["doi"])
                continue
            require(doi_value(r["doi"]) == r["doi"] == m["doi"], "Metadata identity mismatch")
            cases.append({"id": r["doi"], "title": m["title"], "year": m["year"],
                          "publication_type": m["publication_type"],
                          "metadata_sha256": m["metadata_response_sha256"]})
    else:
        draft = report["draft_review"]
        require(isinstance(draft, dict), "No evidence draft")
        sources = draft["sources"]
        require(sources == {f"E{i+1}": e for i,e in enumerate(report["draft_evidence"])},
                "Source mapping mismatch")
        by_doi = {r["doi"]: r for r in records}
        for i, claim in enumerate(draft["claims"]):
            ids = claim["citations"]
            require(ids and len(set(ids)) == len(ids), "Missing or duplicate citation")
            passages = []
            for eid in ids:
                e = sources[eid]
                r = by_doi[e["doi"]]
                require(e in report["evidence"] and r["status"] == "fulltext_review_required"
                        and e["sha256"] == r["retrieval"]["source_sha256"]
                        and e["source_url"] == r["retrieval"]["source_url"]
                        and sha(e["passage"]) == e["passage_sha256"], "Evidence provenance mismatch")
                require(re.fullmatch(r"[0-9a-f]{64}", e["sha256"]) is not None, "Invalid source digest")
                passages.append({k: e[k] for k in ("doi", "source_url", "sha256", "page",
                                                   "locator", "passage", "passage_sha256")})
            cases.append({"id": f"C{i+1}", "claim": claim["claim"], "passages": passages})
    require(cases, "No reviewable cases")
    # Stable case order unrelated to database rank and model output verdicts.
    cases.sort(key=lambda c: sha(c["id"]))
    return blank({"mode": mode, "report_sha256": sha(canonical(report)),
                  "research_protocol": report["protocol"], "notice": NOTICE,
                  "unavailable_metadata": sorted(unavailable)}, cases)


def blank(header, cases):
    return dict(header, cases=cases, reviewer_id=None, blind_to_other_reviews_and_model_verdicts=None,
                answers=[{"id": c["id"], "case_sha256": sha(canonical(c)),
                          "label": None, "rationale": None} for c in cases])


def parse(packet, expected):
    require(set(packet) == set(expected), "Unexpected packet fields")
    mutable = {"reviewer_id", "blind_to_other_reviews_and_model_verdicts", "answers"}
    require(all(packet[k] == expected[k] for k in expected if k not in mutable), "Changed review packet")
    reviewer = packet["reviewer_id"]
    require(isinstance(reviewer, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", reviewer)
            and packet["blind_to_other_reviews_and_model_verdicts"] is True, "Missing independent reviewer declaration")
    cases = {c["id"]: c for c in expected["cases"]}
    answers = {}
    for a in packet["answers"]:
        require(set(a) == {"id", "case_sha256", "label", "rationale"}, "Malformed answer")
        key = a["id"]
        require(key in cases and key not in answers and a["case_sha256"] == sha(canonical(cases[key])),
                "Unknown, duplicate or changed case")
        require(a["label"] in LABELS[expected["mode"]] and isinstance(a["rationale"], str)
                and 0 < len(a["rationale"].strip()) <= 2000, "Missing judgment or rationale")
        answers[key] = a
    require(set(answers) == set(cases), "Incomplete review")
    return reviewer, answers


def compare(expected, first, second):
    ra, a = parse(first, expected)
    rb, b = parse(second, expected)
    require(ra.casefold() != rb.casefold(), "Distinct reviewers required")
    conflicts = [c for c in expected["cases"] if a[c["id"]]["label"] != b[c["id"]]["label"]]
    n = len(a)
    observed = 1-len(conflicts)/n
    ca, cb = (Counter(x["label"] for x in z.values()) for z in (a,b))
    chance = sum(ca[k]*cb[k] for k in LABELS[expected["mode"]]) / n**2
    header = {k: v for k,v in expected.items() if k not in
              ("cases","answers","reviewer_id","blind_to_other_reviews_and_model_verdicts")}
    return {"n": n, "disagreements": len(conflicts), "agreement": observed,
            "cohen_kappa": (observed-chance)/(1-chance) if chance < 1 else None}, (
                blank(header, conflicts) if conflicts else None)


def resolve(expected, first, second, third=None):
    stats, disputed = compare(expected, first, second)
    ra, a = parse(first, expected)
    rb, b = parse(second, expected)
    require((disputed is None) == (third is None), "Adjudication required only for disagreements")
    rc, c = parse(third, disputed) if disputed else (None, {})
    require(rc is None or rc.casefold() not in (ra.casefold(), rb.casefold()), "Distinct adjudicator required")
    return {"mode": expected["mode"], "report_sha256": expected["report_sha256"],
            "agreement": stats, "notice": NOTICE, "independence_authenticated": False,
            "scientific_readiness": False, "final_prisma_flow": False,
            "unavailable_metadata": expected["unavailable_metadata"],
            "packet_hashes": [sha(canonical(p)) for p in (first,second,third) if p is not None],
            "decisions": [{"id": k, "label": c.get(k,a[k])["label"],
                           "reviews": [{"reviewer": ra, **a[k]}, {"reviewer": rb, **b[k]}],
                           "adjudication": {"reviewer": rc, **c[k]} if k in c else None} for k in a]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("packets","compare","resolve"))
    p.add_argument("--mode", choices=LABELS, required=True)
    for name in ("report","output","first","second","third"):
        p.add_argument("--"+name, type=Path, required=name in ("report","output"))
    a = p.parse_args()
    def read(path):
        require(path is not None and path.stat().st_size <= 32_000_000, "Missing/oversized input")
        return json.loads(path.read_bytes())
    require(not a.output.exists(), "Choose a new output directory")
    expected = template(read(a.report), a.mode)
    with TemporaryDirectory(dir=a.output.parent) as tmp:
        out = Path(tmp)/"bundle"
        out.mkdir()
        def write(name, data):
            (out/name).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        if a.action == "packets":
            write("A.json", expected)
            write("B.json", expected)
        elif a.action == "compare":
            stats, third = compare(expected, read(a.first), read(a.second))
            write("agreement.json", stats)
            if third:
                write("third.json", third)
        else:
            write("decisions.json", resolve(expected, read(a.first), read(a.second),
                                            read(a.third) if a.third else None))
        out.rename(a.output)


if __name__ == "__main__":
    main()
