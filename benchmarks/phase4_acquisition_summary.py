"""Independently recompute source acquisition counts and verify retained bytes."""
import argparse
from collections import Counter
import json
import hashlib
from pathlib import Path

from benchmarks.phase4_cross_domain import DOMAINS, sha
from benchmarks.phase4_acquire import inspect_pdf, safe_url, TARGET, MAX_RESERVE


def summarize(root, inspect=inspect_pdf, focused=False, reserve_pool=False):
    if focused and reserve_pool:
        raise ValueError("Reserve reconciliation is only for broad acquisition")
    root = Path(root)
    report = {"protocol": "agentstudio-phase4b-acquisition-summary-v1",
              "domains": {}, "errors": [], "duplicate_dois": [], "duplicate_pdf_hashes": [],
              "notice": "Candidate acquisition only, not independently screened or annotated gold."}
    seen_dois, seen_hashes, versions = Counter(), Counter(), set()
    for domain in DOMAINS:
        directory = root / ("phase4-acquire-" + domain)
        path = directory / "acquisition.json"
        if not path.is_file():
            report["errors"].append({"domain": domain, "error": "Missing domain artifact"})
            continue
        data = json.loads(path.read_bytes())
        rows = data.get("papers", [])
        counts = Counter(a["status"] for a in data.get("attempts", []))
        if focused and data.get("protocol") != "agentstudio-phase4b-focused-v1":
            report["errors"].append({"domain": domain, "error": "Unexpected focused acquisition protocol"})
        summary = {"count": len(rows), "attempt_statuses": dict(counts), "verified_pdfs": 0,
                   "manifest_sha256": sha(path.read_bytes())}
        report["domains"][domain] = summary
        allowed = (TARGET <= len(rows) <= TARGET + MAX_RESERVE if reserve_pool else len(rows) == TARGET)
        if data.get("domain") != domain or counts["acquired"] != len(rows) or not data.get("complete") or not allowed:
            report["errors"].append({"domain": domain, "error": "Domain target or attempt manifest mismatch"})
        if reserve_pool and (len({p["doi"] for p in rows}) != len(rows)
                             or len({p["pdf_sha256"] for p in rows}) != len(rows)):
            report["errors"].append({"domain": domain, "error": "Duplicate within candidate domain"})
        for p in rows:
            try:
                pid = p["paper_id"]
                if focused:
                    from benchmarks.phase4_focus import focused_screen
                    reason = focused_screen(domain, p)
                    if reason:
                        raise ValueError("Focused screen rejected: " + reason)
                if not isinstance(pid, str) or pid != domain + "-" + sha(p["doi"])[:16] or p["domain"] != domain:
                    raise ValueError("Invalid paper identifier")
                raw_path = directory / "papers" / (pid + ".pdf")
                if not raw_path.resolve().is_relative_to(directory.resolve()):
                    raise ValueError("PDF escapes artifact directory")
                raw = raw_path.read_bytes()
                if sha(raw) != p["pdf_sha256"]:
                    raise ValueError("PDF hash mismatch")
                if p.get("archive_provenance"):
                    provenance = p["archive_provenance"]
                    if (not safe_url(p["source_url"]) or not provenance.get("object_md5")
                            or hashlib.md5(raw).hexdigest() != provenance["object_md5"]):
                        raise ValueError("Archive provenance or object checksum mismatch")
                extracted = inspect(raw, p)
                if extracted["pages"] != p["pages"] or extracted["pypdf_version"] != p["pypdf_version"]:
                    raise ValueError("Page hash or extractor version mismatch")
                for dependency in ("fonttools_version", "python_version"):
                    if dependency in extracted or dependency in p:
                        if not p.get(dependency) or extracted.get(dependency) != p[dependency]:
                            raise ValueError("Extraction environment mismatch: " + dependency)
                versions.add(p["pypdf_version"])
                seen_dois[p["doi"]] += 1
                seen_hashes[p["pdf_sha256"]] += 1
                summary["verified_pdfs"] += 1
            except Exception as exc:
                report["errors"].append({"domain": domain, "paper_id": p.get("paper_id"), "error": str(exc)[:180]})
    report["duplicate_dois"] = sorted(k for k, v in seen_dois.items() if v > 1)
    report["duplicate_pdf_hashes"] = sorted(k for k, v in seen_hashes.items() if v > 1)
    report["unique_verified_dois"] = len(seen_dois)
    report["verified_pdf_instances"] = sum(seen_hashes.values())
    report["extractor_versions"] = sorted(versions)
    report["complete"] = (not report["errors"] and not report["duplicate_dois"] and
                          not report["duplicate_pdf_hashes"] and len(seen_dois) == 100 and len(versions) == 1)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--focused", action="store_true")
    args = p.parse_args()
    report = summarize(args.root, focused=args.focused)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    if not report["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
