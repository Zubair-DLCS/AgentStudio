"""Export candidate evidence and blank review forms; never manufacture gold.

Only independently re-extracted, exact-hash-matched evidence is exported.
The author creates five claims per accepted paper, and two separate human
reviewers (or an exact external annotation source) must supply gold later.
"""
import argparse
import json
from pathlib import Path
from benchmarks.phase4_acquisition_summary import summarize
from benchmarks.phase4_cross_domain import DOMAINS, pdf_pages, sha, require


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def prepare(root, output, extract=pdf_pages, verify=summarize):
    root, output = Path(root), Path(output)
    summary = verify(root, focused=True)
    require(summary["complete"], "Incomplete or unverifiable focused acquisition")
    # Prevent accidentally overwriting an earlier independently reviewed packet.
    output.mkdir(parents=True, exist_ok=False)
    records = []
    for domain in DOMAINS:
        directory = root / ("phase4-acquire-" + domain)
        manifest_bytes = (directory / "acquisition.json").read_bytes()
        require(sha(manifest_bytes) == summary["domains"][domain]["manifest_sha256"],
                "Acquisition manifest changed after verification")
        for paper in json.loads(manifest_bytes)["papers"]:
            pid = paper["paper_id"]
            data = (directory / "papers" / (pid + ".pdf")).read_bytes()
            require(sha(data) == paper["pdf_sha256"], "PDF changed after verification")
            texts = extract(data, paper["pypdf_version"])
            calculated = [{"page": i, "characters": len(t), "sha256": sha(t)}
                          for i, t in enumerate(texts, 1)]
            require(calculated == paper["pages"], "Evidence extraction changed: " + pid)
            evidence = {"paper": paper, "pages": [dict(p, text=t) for p, t in zip(calculated, texts)]}
            path = output / (pid + ".json")
            write_json(path, evidence)
            records.append({"paper_id": pid, "doi": paper["doi"], "domain": domain, "title": paper["title"],
                            "evidence_file": path.name, "evidence_file_sha256": sha(path.read_bytes()),
                            "eligibility": None, "reviewer_id": None, "exclusion_reason": None,
                            "full_text_reviewed": None,
                            "claims": [{"claim_id": pid + "-" + str(i), "claim": None,
                                        "page": None, "start": None, "end": None}
                                       for i in range(1, 6)]})
    write_json(output / "screening-and-claim-authoring.json", {"protocol": "phase4b-review-intake-v1",
               "notice": "Blank worksheets; no eligible papers or gold labels certified.", "papers": records})
    (output / "INSTRUCTIONS.txt").write_text(
        "1. A domain reviewer checks the full paper and declares eligibility with reviewer ID; document exclusions.\n"
        "2. Replace rejected papers before freezing the sample; retain the exclusion record.\n"
        "3. For each eligible paper author five unique claims and select exact page and Python Unicode offsets "
        "(start inclusive, end exclusive); do not include expected labels in the model payload.\n"
        "4. Two independent reviewers each label the identical frozen claim and span, blind to model outputs "
        "and each other, with a rationale. Disagreements require a distinct third reviewer. "
        "Alternatively use exact independently annotated claim/evidence records.\n"
        "5. SUPPORT/CONTRADICT/NOINFO is conditional on the selected span, not global truth. "
        "Do not use model outputs to select claims, labels or papers.\n"
        "6. Retain original PDFs, extraction hashes, signed/reviewer records and ordering; "
        "the existing phase4_cross_domain validator must pass before execution.\n"
        "No model-generated annotations or populated gold records are provided here.\n", encoding="utf-8")
    return len(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps({"blank_review_packets": prepare(args.root, args.output), "gold_labels": 0}))


if __name__ == "__main__":
    main()
