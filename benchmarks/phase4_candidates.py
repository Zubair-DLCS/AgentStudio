"""Harvest DOI-verified metadata leads for Phase 4B; not a labelled corpus.

Search results are live, non-exhaustive and require independent topical,
open-access, version and licensing screening before inclusion.
"""
import argparse
import json
import os
import time
from collections import Counter
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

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


def retry_after(value):
    """Return the server-requested delay in seconds, including HTTP dates."""
    if not value:
        return 0
    if value.isascii() and value.isdecimal() and len(value) < 16:
        return int(value)
    try:
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return 0


class DiscoveryClient:
    """Share one request schedule across discovery and independent DOI checks."""

    def __init__(self, client, clock=time.monotonic, sleep=time.sleep):
        self.client, self.clock, self.sleep = client, clock, sleep
        self.next_request = clock()
        # Leave time in the 30-minute job for installation and artifact upload.
        self.deadline = self.next_request + 25 * 60
        self.events = Counter()

    def get(self, url, **kwargs):
        for attempt in range(4):
            now = self.clock()
            if max(now, self.next_request) >= self.deadline:
                raise TimeoutError("Discovery time budget exhausted")
            if self.next_request > now:
                self.sleep(self.next_request - now)
            delay = 2 ** (attempt + 1)
            try:
                response = self.client.get(url, **kwargs)
            except httpx.TransportError as exc:
                self.events[type(exc).__name__] += 1
                self.next_request = self.clock() + delay
                if attempt == 3:
                    raise
                continue
            self.next_request = self.clock() + 1.0
            status = response.status_code
            self.events[str(status)] += 1
            if status not in (408, 429, 500, 502, 503, 504):
                return response
            # Respect a cooldown even if the next request is for a different DOI.
            delay = max(delay, retry_after(response.headers.get("Retry-After")))
            self.next_request = self.clock() + delay
            if attempt == 3 or self.next_request >= self.deadline:
                return response


def failure(exc):
    detail = {"error_type": type(exc).__name__}
    if isinstance(exc, httpx.HTTPStatusError):
        detail["http_status"] = exc.response.status_code
    return detail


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
                    info["verification_failures"].append({"doi": doi, **failure(exc)})
                    continue
                used.add(doi)
                info["candidates"].append(dict(paper, domain=domain, screening_status="unscreened_metadata_only"))
                if len(info["candidates"]) == 25:
                    break
            if len(info["candidates"]) < 20:
                report["errors"].append({"domain": domain, "error": "Fewer than 20 unique DOI-verified leads"})
        except Exception as exc:
            report["errors"].append({"domain": domain, **failure(exc)})
        print(json.dumps({"domain": domain, "candidate_count": len(info["candidates"]),
                          "candidates": [{"doi": p["doi"], "title": p["title"]} for p in info["candidates"]],
                          "verification_failures": info["verification_failures"]}, ensure_ascii=False), flush=True)
    report["counts"] = {d: len(report["domains"][d]["candidates"]) for d in DOMAINS}
    report["unique_dois"] = len(used)
    report["complete"] = not report["errors"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("phase4-candidates.json"))
    args = parser.parse_args()
    with httpx.Client(timeout=30, headers={"User-Agent": "AgentStudioResearch/0.2"}, follow_redirects=False) as client:
        registry = DiscoveryClient(client)
        report = collect(registry)
        report["request_outcomes"] = dict(registry.events)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "domains"}, indent=2), flush=True)
    if not report["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
