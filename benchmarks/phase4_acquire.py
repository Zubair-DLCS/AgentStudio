"""Acquire licensed, DOI-bound candidate PDFs for Phase 4B screening.

This is a separately logged pre-evaluation supplement to the broad metadata
discovery. It does not certify topical eligibility or supply independent gold.
"""
import argparse
from collections import Counter
from datetime import date
import json
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit, urlencode, urljoin

from benchmarks.phase4_candidates import QUERIES
from benchmarks.phase4_cross_domain import DOMAINS, MAX_PDF_BYTES, rank, sha

BASE = "https://api.crossref.org"
PREFIXES = ("10.1371", "10.1186", "10.1007")
HOSTS = frozenset(("journals.plos.org", "link.springer.com", "rdcu.be", "bmccentral.com",
                   "static-content.springer-cdn.net", "media.springernature.com"))
# Only exact permissive version-of-record licenses (no TDM-only or NC licenses).
LICENSE = re.compile(r"https?://creativecommons\.org/(?:licenses/by/4\.0|publicdomain/zero/1\.0)/?", re.I)
RETRACTION = re.compile(r"\b(?:retract(?:ed|ion)|withdrawn|expression of concern)\b", re.I)
NOTICE = ("Licensed PDF screening candidates only. Publisher metadata and first-page identity checks "
          "do not establish study quality, topical relevance, independent annotation or final corpus inclusion.")
SEARCH_ROWS = 60
TARGET = 20


def canonical_text(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold(), re.UNICODE))


def normalized_doi(value):
    return value.strip().lower() if isinstance(value, str) else ""


def valid_doi(value):
    return (isinstance(value, str) and re.fullmatch(r"10\.(?:1371|1186|1007)/[a-z0-9][a-z0-9._/-]{1,180}", value) is not None
            and ".." not in value and "//" not in value)


def licensed_vor(item, as_of):
    for entry in item.get("license", []):
        url = entry.get("URL", "")
        stamp = entry.get("start", {}).get("date-parts", [])
        if entry.get("content-version") != "vor" or not LICENSE.fullmatch(url):
            continue
        try:
            parts = stamp[0]
            start = date(parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)
        except (IndexError, TypeError, ValueError):
            continue
        if start <= as_of:
            return url.replace("http://", "https://").rstrip("/") + "/"
    return None


def screen(item, doi, as_of):
    """Conservative metadata exclusions; never equate passing with eligibility."""
    if normalized_doi(item.get("DOI")) != doi or not valid_doi(doi):
        return None, "doi_mismatch"
    title = (item.get("title") or [""])[0]
    if not title or item.get("type") != "journal-article":
        return None, "not_journal_article"
    if RETRACTION.search(title) or item.get("update-to") or item.get("updated-by"):
        return None, "post_publication_update_or_withdrawal"
    year = item.get("published", {}).get("date-parts", [[None]])[0][0]
    if type(year) is not int or not 2020 <= year <= 2025:
        return None, "outside_date_range"
    license_url = licensed_vor(item, as_of)
    if not license_url:
        return None, "no_explicit_permissive_vor_license"
    authors = [" ".join(filter(None, [x.get("given"), x.get("family")])) for x in item.get("author", [])]
    authors = [x for x in authors if x]
    if not authors:
        return None, "missing_attribution"
    return {"doi": doi, "title": title, "authors": authors, "year": year,
            "license": license_url, "source": "Crossref exact DOI metadata",
            "journal": (item.get("container-title") or [""])[0]}, None


def safe_url(url):
    try:
        p = urlsplit(url)
        return (p.scheme == "https" and p.hostname in HOSTS and p.port in (None, 443)
                and not p.username and not p.password and not p.fragment)
    except ValueError:
        return False


def pdf_url(item, doi):
    # Only recognized DOI-bound publisher paths, never arbitrary metadata URLs.
    if doi.startswith("10.1371/journal."):
        code = doi.split(".")[2]
        journal = {"pone": "plosone", "pcbi": "ploscompbiol", "pdig": "digitalhealth",
                   "pgph": "globalpublichealth", "pmed": "plosmedicine", "pgen": "plosgenetics",
                   "ppat": "plospathogens", "pbio": "plosbiology", "pntd": "plosntds"}.get(code)
        if journal:
            return "https://journals.plos.org/" + journal + "/article/file?" + urlencode({"id": doi, "type": "printable"})
    if doi.startswith(("10.1186/", "10.1007/")):
        canonical = "https://link.springer.com/content/pdf/" + doi + ".pdf"
        if any(x.get("content-type") == "application/pdf" and x.get("content-version") == "vor"
               and x.get("URL", "").replace("http://", "https://") == canonical for x in item.get("link", [])):
            return canonical
    return None


def fetch_pdf(client, url):
    for _ in range(4):
        if not safe_url(url):
            raise ValueError("Disallowed PDF URL or redirect")
        with client.stream("GET", url, headers={"Accept": "application/pdf"}) as response:
            if response.status_code in (301, 302, 303, 307, 308):
                url = urljoin(url, response.headers.get("location", ""))
                continue
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes():
                if len(data) + len(chunk) > MAX_PDF_BYTES:
                    raise ValueError("PDF exceeds byte limit")
                data.extend(chunk)
            if not data.startswith(b"%PDF-"):
                raise ValueError("Response was not a PDF")
            return bytes(data), url
    raise ValueError("Too many redirects")


def inspect_pdf(data, paper):
    import pypdf
    from io import BytesIO
    reader = pypdf.PdfReader(BytesIO(data))
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 200:
        raise ValueError("Unsupported PDF")
    # No OCR; require matching DOI, title and license statement in article opening pages.
    opening = "\n".join(page.extract_text() or "" for page in reader.pages[:min(3, len(reader.pages))])
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", opening).casefold())
    doi = paper["doi"]
    doi_pattern = r"\s*".join(re.escape(c) for c in doi) + r"(?![a-z0-9_/-])"
    if not re.search(doi_pattern, opening.casefold()):
        raise ValueError("DOI not visible on opening pages")
    tokens = set(canonical_text(paper["title"]).split())
    found = set(canonical_text(opening).split())
    if not tokens or len(tokens & found) / len(tokens) < .85:
        raise ValueError("Title mismatch on opening pages")
    restrictive = re.search(r"creative\s+commons\s+attribution.{0,100}(?:non[- ]?commercial|no[- ]?derivatives|share[- ]?alike)",
                            opening, re.I | re.S) or re.search(r"creativecommons\.org/licenses/(?:by-nc|by-nd|by-sa)", compact)
    by = (re.search(r"creative\s+commons\s+attribution", opening, re.I)
          or "creativecommons.org/licenses/by/4.0" in compact
          or re.search(r"\bCC\s+BY\s+4\.0\b", opening, re.I))
    cc0 = ("creativecommons.org/publicdomain/zero/1.0" in compact
           or re.search(r"\bCC0\s*(?:1\.0)?\b", opening, re.I))
    expected = paper["license"]
    if restrictive or not (by if "/licenses/by/" in expected else cc0):
        raise ValueError("Permissive license not visible on opening pages or conflicting license")
    # Retraction notices sometimes contain the original title and DOI.
    if RETRACTION.search(opening[:1500]):
        raise ValueError("Potential retraction/withdrawal in opening pages")
    text_pages = []
    for index, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        text_pages.append({"page": index, "characters": len(text), "sha256": sha(text)})
    if sum(p["characters"] for p in text_pages) < 1000:
        raise ValueError("Insufficient extractable text")
    return {"pypdf_version": pypdf.__version__, "pages": text_pages}


def discover_pool(domain, client):
    """Record deterministic query results; balance publisher groups without promising representativeness."""
    sources, pools, seen = [], [], set()
    metadata = {}
    for prefix in PREFIXES:
        params = {"query.bibliographic": QUERIES[domain], "rows": SEARCH_ROWS,
                  "filter": f"prefix:{prefix},type:journal-article,from-pub-date:2020-01-01,until-pub-date:2025-12-31"}
        try:
            response = client.get(BASE + "/works", params=params)
            response.raise_for_status()
            rows = response.json()["message"]["items"]
            dois = []
            for item in rows:
                doi = normalized_doi(item.get("DOI"))
                if valid_doi(doi) and doi not in seen:
                    seen.add(doi)
                    dois.append(doi)
                    metadata[doi] = item
            dois.sort(key=lambda doi: rank("acquisition-v1", domain, doi))
            sources.append({"params": params, "sha256": sha(response.content), "dois": dois})
            pools.append(dois)
        except Exception as exc:
            sources.append({"params": params, "error_type": type(exc).__name__})
            pools.append([])
    ordered = [pool[i] for i in range(max(map(len, pools), default=0)) for pool in pools if i < len(pool)]
    return sources, ordered, metadata


def acquire(domain, out, client, fetch=fetch_pdf, inspect=inspect_pdf, as_of=None):
    as_of = as_of or date.today()
    out.mkdir(parents=True, exist_ok=True)
    papers_dir = out / "papers"
    papers_dir.mkdir(exist_ok=True)
    report = {"protocol": "agentstudio-phase4b-acquisition-v1", "domain": domain,
              "commit": os.getenv("GITHUB_SHA"), "as_of": as_of.isoformat(),
              "notice": NOTICE, "queries": [], "attempts": [], "papers": [], "complete": False}
    queries, candidates, search_metadata = discover_pool(domain, client)
    report["queries"] = queries
    seen_hashes = set()
    for doi in candidates:
        attempt = {"doi": doi}
        report["attempts"].append(attempt)
        try:
            _, preliminary_reason = screen(search_metadata[doi], doi, as_of)
            if preliminary_reason:
                attempt["status"] = "search_prescreen_" + preliminary_reason
                continue
            if not pdf_url(search_metadata[doi], doi):
                attempt["status"] = "search_prescreen_no_supported_vor_pdf_route"
                continue
            response = client.get(BASE + "/works/" + doi)
            response.raise_for_status()
            item = response.json()["message"]
            attempt["metadata_sha256"] = sha(response.content)
            paper, reason = screen(item, doi, as_of)
            if reason:
                attempt["status"] = reason
                continue
            url = pdf_url(item, doi)
            if not url:
                attempt["status"] = "no_supported_vor_pdf_route"
                continue
            attempt["requested_url"] = url
            data, actual_url = fetch(client, url)
            if not safe_url(actual_url):
                raise ValueError("Unapproved final URL")
            pdf_hash = sha(data)
            if pdf_hash in seen_hashes:
                raise ValueError("Duplicate PDF bytes")
            page_record = inspect(data, paper)
            pid = domain + "-" + sha(doi)[:16]
            paper.update(paper_id=pid, domain=domain, pdf_sha256=pdf_hash, source_url=actual_url,
                         screening_status="requires_independent_topic_and_quality_screen",
                         **page_record)
            # Retain only version-matched, license-checked bytes; cite original metadata in manifest.
            (papers_dir / (pid + ".pdf")).write_bytes(data)
            report["papers"].append(paper)
            seen_hashes.add(pdf_hash)
            attempt["status"] = "acquired"
            attempt["pdf_sha256"] = pdf_hash
            if len(report["papers"]) == TARGET:
                break
        except Exception as exc:
            attempt["status"] = "acquisition_failed"
            attempt["error_type"] = type(exc).__name__
            # Avoid logging response bodies or credentials.
            if isinstance(exc, ValueError):
                attempt["reason"] = str(exc)[:180]
            elif getattr(exc, "response", None) is not None:
                attempt["http_status"] = exc.response.status_code
        finally:
            print(json.dumps(attempt, ensure_ascii=False), flush=True)
            (out / "acquisition.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    report["counts"] = dict(Counter(a["status"] for a in report["attempts"]))
    report["complete"] = len(report["papers"]) == TARGET
    # A blank packet explicitly records work NOT done. Never emit dummy independent reviews.
    packet = {"domain": domain, "notice": "Blank screening and annotation intake; no gold labels supplied.",
              "papers": [{"paper_id": p["paper_id"], "doi": p["doi"], "title": p["title"],
                          "eligibility": None, "exclusion_reason": None, "claims": []} for p in report["papers"]]}
    (out / "screening-intake.json").write_text(json.dumps(packet, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "acquisition.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"domain": domain, "counts": report["counts"], "acquired": len(report["papers"]),
                      "complete": report["complete"], "notice": NOTICE}), flush=True)
    # Shortfalls are data, not silently successful corpus creation; use nonzero for workflow gate.
    return report


def main():
    import httpx
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--domain", required=True, choices=DOMAINS)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    with httpx.Client(timeout=httpx.Timeout(20, read=30), follow_redirects=False,
                      headers={"User-Agent": "AgentStudioResearch/0.2"}) as client:
        report = acquire(args.domain, args.output, client)
    if not report["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
