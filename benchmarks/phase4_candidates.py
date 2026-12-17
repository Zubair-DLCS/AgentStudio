"""Harvest DOI-verified metadata leads for Phase 4B; not a labelled corpus.

Search results are live, non-exhaustive and require independent topical,
open-access, version and licensing screening before inclusion.
"""
import argparse
import json
from pathlib import Path
import os

from benchmarks.phase4_cross_domain import DOMAINS, SEED, rank, sha

QUERIES = {
    "ai": "machine learning neural networks empirical evaluation benchmark",
    "cybersecurity": "cybersecurity intrusion detection empirical evaluation security",
    "software_engineering": "empirical software engineering software testing defect prediction",
    "medicine": "clinical study diagnostic accuracy medical research patient outcomes",
    "wireless_iot": "wireless communication internet of things experimental performance",
}
NOTICE = ("Metadata leads only; no PDF acquisition, licensing confirmation, relevance adjudication, "
          "gold claim annotation or model evaluation. Candidate membership is not the frozen sample.")


def collect(client, verify_doi=None, normalize_doi=None):
    if verify_doi is None or normalize_doi is None:
        from backend.research import normalize_doi, verify_doi
    BASE = "https://api.crossref.org"
    report = {"protocol": "agentstudio-cross-domain-candidates-v1", "seed": SEED, "notice": NOTICE,
              "commit": os.getenv("GITHUB_SHA"), "domains": {}, "errors": []}
    used = set()
    for domain in DOMAINS:
        query = QUERIES[domain]
        # Fixed discovery request; retain response bytes' digest and the exact candidate pool.
        params = {"query.bibliographic": query, "rows": 60,
                  "filter": "type:journal-article,from-pub-date:2020-01-01,until-pub-date:2025-12-31"}
        info = {"params": params, "candidates": [], "ranked_pool": [], "verification_failures": []}
        report["domains"][domain] = info
        try:
            response = client.get(BASE + "/works", params=params)
            response.raise_for_status()
            info["search_response_sha256"] = sha(response.content)
            items = response.json()["message"]["items"]
            pool = {}
            for item in items:
                doi = normalize_doi(item.get("DOI") or "")
                if doi and doi not in pool:
                    pool[doi] = {"doi": doi, "search_title": (item.get("title") or [""])[0],
                                 "license_metadata": item.get("license", []),
                                 "links_metadata": item.get("link", [])}
            info["ranked_pool"] = sorted(pool.values(), key=lambda r: rank(domain, r["doi"]))
            for lead in info["ranked_pool"]:
                doi = lead["doi"]
                if doi in used:
                    continue
                try:
                    paper = verify_doi(doi, client)
                except Exception as exc:
                    info["verification_failures"].append({"doi": doi, "error_type": type(exc).__name__})
                    continue
                used.add(doi)
                info["candidates"].append(dict(paper, domain=domain, screening_status="unscreened_metadata_only"))
                if len(info["candidates"]) == 25:
                    break
            if len(info["candidates"]) < 20:
                report["errors"].append({"domain": domain, "error": "Fewer than 20 unique DOI-verified leads"})
        except Exception as exc:
            report["errors"].append({"domain": domain, "error_type": type(exc).__name__})
        print(json.dumps({"domain": domain, "candidate_count": len(info["candidates"]),
                          "candidates": [{"doi": p["doi"], "title": p["title"]} for p in info["candidates"]],
                          "verification_failures": info["verification_failures"]}, ensure_ascii=False), flush=True)
    report["counts"] = {d: len(report["domains"][d]["candidates"]) for d in DOMAINS}
    report["unique_dois"] = len(used)
    report["complete"] = not report["errors"]
    return report


def main():
    import httpx
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("phase4-candidates.json"))
    args = parser.parse_args()
    with httpx.Client(timeout=30, headers={"User-Agent": "AgentStudioResearch/0.2"}, follow_redirects=False) as client:
        report = collect(client)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "domains"}, indent=2), flush=True)
    if not report["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
