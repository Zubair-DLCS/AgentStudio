"""Acquire licensed, DOI-bound candidate PDFs for Phase 4B screening.

This is a separately logged pre-evaluation supplement to the broad metadata
discovery. It does not certify topical eligibility or supply independent gold.
"""
import argparse
from collections import Counter
from datetime import date
import hashlib
import platform
import json
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit, urlencode, urljoin, parse_qs

from benchmarks.phase4_candidates import QUERIES
from benchmarks.phase4_cross_domain import DOMAINS, MAX_PDF_BYTES, rank, sha

BASE = "https://api.crossref.org"
# Additional publishers are eligible only through exact Crossref VoR PDF links.
PREFIXES = ("10.1371", "10.1186", "10.1007", "10.3390", "10.3389", "10.7717")
PUBLISHER_HOSTS = {
    "10.3390": frozenset(("www.mdpi.com", "mdpi.com", "mdpi-res.com")),
    "10.3389": frozenset(("www.frontiersin.org", "frontiersin.org")),
    "10.7717": frozenset(("peerj.com", "www.peerj.com")),
}
HOSTS = frozenset(("journals.plos.org", "link.springer.com", "rdcu.be", "bmccentral.com",
                   "static-content.springer-cdn.net", "media.springernature.com", "pmc-oa-opendata.s3.amazonaws.com")) | frozenset().union(*PUBLISHER_HOSTS.values())
# Only exact permissive version-of-record licenses (no TDM-only or NC licenses).
LICENSE = re.compile(r"https?://creativecommons\.org/(?:licenses/by/4\.0|publicdomain/zero/1\.0)/?", re.I)
RETRACTION = re.compile(r"\b(?:retract(?:ed|ion)|withdrawn|expression of concern)\b", re.I)
NOTICE = ("Licensed PDF screening candidates only. Publisher metadata and first-page identity checks "
          "do not establish study quality, topical relevance, independent annotation or final corpus inclusion.")
SEARCH_ROWS = 120
TARGET = 20
MAX_RESERVE = 5


def canonical_text(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold(), re.UNICODE))


def normalized_doi(value):
    return value.strip().lower() if isinstance(value, str) else ""


def valid_doi(value):
    return (isinstance(value, str) and re.fullmatch(r"10\.(?:1371|1186|1007|3390|3389|7717)/[a-z0-9][a-z0-9._/-]{1,180}", value) is not None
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
    if not isinstance(url, str):
        return False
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
    hosts = PUBLISHER_HOSTS.get(doi.split("/", 1)[0], ())
    if hosts:
        # A registry link must explicitly claim both PDF format and version of
        # record; host and transport restrictions remain independent of metadata.
        urls = set()
        for link in item.get("link", []):
            candidate = link.get("URL")
            if (isinstance(candidate, str) and safe_url(candidate)
                    and urlsplit(candidate).hostname in hosts
                    and link.get("content-type") == "application/pdf"
                    and link.get("content-version") == "vor"):
                urls.add(candidate)
        if len(urls) == 1:
            return urls.pop()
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


PMC_BUCKET = "https://pmc-oa-opendata.s3.amazonaws.com"
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


def pmc_metadata_route(meta, pmcid, version, paper):
    """Accept only a licensed non-manuscript, non-retracted exact DOI version.

    PMC distributes versioned files via its current Cloud Service. No web-page
    scraping or arbitrary external URL is used.
    """
    if (meta.get("pmcid") != pmcid or str(meta.get("version")) != str(version)
            or normalized_doi(meta.get("doi")) != paper["doi"]
            or meta.get("is_pmc_openaccess") != "yes" or meta.get("is_manuscript") != "no"
            or meta.get("is_retracted") != "no" or meta.get("is_historical_ocr") != "no"):
        return None
    license_code = re.sub(r"[ _-]", "", str(meta.get("license_code", "")).upper())
    expected = paper["license"]
    if not (license_code in ("CCBY", "CCBY4.0") if "/licenses/by/" in expected
            else license_code in ("CC0", "CC01.0")):
        return None
    raw = meta.get("pdf_url")
    if not isinstance(raw, str):
        return None
    prefix = f"{pmcid}.{version}"
    url = raw.replace("s3://pmc-oa-opendata/", PMC_BUCKET + "/", 1)
    parts = urlsplit(url)
    if not safe_url(url) or parts.hostname != "pmc-oa-opendata.s3.amazonaws.com":
        return None
    if parts.path != f"/{prefix}/{prefix}.pdf":
        return None
    query = parse_qs(parts.query, strict_parsing=True)
    if set(query) != {"md5"} or len(query["md5"]) != 1 or not re.fullmatch(r"[0-9a-fA-F]{32}", query["md5"][0]):
        return None
    return url, query["md5"][0].lower()


def fetch_pmc_pdf(client, paper, fetch=fetch_pdf):
    # Only exact DOI matches from Europe PMC; archive files come from the official S3 dataset.
    from xml.etree.ElementTree import fromstring
    r = client.get(EUROPE_PMC, params={"query": 'DOI:"' + paper["doi"] + '" AND OPEN_ACCESS:Y',
                                       "format": "json", "pageSize": 10})
    r.raise_for_status()
    pmcids = sorted({x["pmcid"] for x in r.json()["resultList"]["result"]
                    if normalized_doi(x.get("doi")) == paper["doi"] and re.fullmatch(r"PMC[0-9]+", x.get("pmcid", ""))})
    if len(pmcids) != 1:
        raise ValueError("No unambiguous open-access PMC identity")
    pmcid = pmcids[0]
    r = client.get(PMC_BUCKET + "/", params={"list-type": "2", "prefix": pmcid + ".", "delimiter": "/"})
    r.raise_for_status()
    if len(r.content) > 100_000:
        raise ValueError("PMC version listing too large")
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)", r.content, re.I):
        raise ValueError("Unexpected XML declaration in PMC listing")
    root = fromstring(r.content)
    if root.findtext("{*}IsTruncated") == "true":
        raise ValueError("Truncated PMC version list")
    versions = []
    for node in root.findall("{*}CommonPrefixes/{*}Prefix"):
        m = re.fullmatch(re.escape(pmcid) + r"\.([1-9][0-9]*)/", node.text or "")
        if m:
            versions.append(int(m.group(1)))
    if not versions or len(set(versions)) > 10:
        raise ValueError("Missing or excessive PMC version list")
    eligible = []
    for version in sorted(set(versions)):
        prefix = f"{pmcid}.{version}"
        mr = client.get(PMC_BUCKET + f"/metadata/{prefix}.json")
        mr.raise_for_status()
        if len(mr.content) > 200_000:
            raise ValueError("PMC version metadata too large")
        meta = mr.json()
        route = pmc_metadata_route(meta, pmcid, version, paper)
        if route:
            eligible.append((version, route, sha(mr.content)))
    if len(eligible) != 1:
        raise ValueError("No unambiguous licensed PMC published version PDF")
    version, (url, md5), digest = eligible[0]
    data, actual_url = fetch(client, url)
    if actual_url != url:
        raise ValueError("PMC PDF redirected away from exact version")
    if hashlib.md5(data).hexdigest() != md5:
        raise ValueError("PMC object checksum mismatch")
    return data, actual_url, {"pmcid": pmcid, "version": version, "metadata_sha256": digest,
                             "object_md5": md5, "attribution": "NIH NLM NCBI PMC Article Datasets (AWS)",
                             "note": "Acquisition snapshot, not necessarily current archive version; no endorsement."}


def normalized_license_text(text):
    # Layout extraction may insert line wraps, soft hyphens or invisible formatting
    # characters. Normalize only known layout artifacts; never replace license meaning.
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(?<=\w)[-\u00ad][ \t]*\n[ \t]*(?=\w)", "", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) not in {"Cf"} and (ch.isspace() or unicodedata.category(ch) != "Cc"))
    return re.sub(r"\s+", " ", text).casefold()


def license_evidence(text, expected):
    word = normalized_license_text(text)
    compact = re.sub(r"\s+", "", word)
    restrictive = bool(re.search(r"creativecommons\.org/licenses/(?:by-nc|by-nd|by-sa)", compact)
                       or re.search(r"\bcc\s*by[- ]*(?:nc|nd|sa)\b", word)
                       or re.search(r"creative commons attribution[- ]*(?:non[- ]?commercial|no[- ]?derivatives|share[- ]?alike)", word)
                       or re.search(r"creative commons attribution.{0,80}(?:non[- ]?commercial use only|for non[- ]?commercial use)", word))
    by = bool(re.search(r"creative commons attribution (?:4\.0(?: international)?|license|licence)", word)
              or "creativecommons.org/licenses/by/4.0" in compact
              or re.search(r"\bcc\s+by\s+4\.0\b", word))
    cc0 = bool("creativecommons.org/publicdomain/zero/1.0" in compact or re.search(r"\bcc0\s*(?:1\.0)?\b", word))
    matched = by if "/licenses/by/" in expected else cc0
    opposite = cc0 if "/licenses/by/" in expected else by
    # If both types are cited, the correct specific license still must be explicit.
    return matched, restrictive, opposite


def inspect_pdf(data, paper):
    import pypdf
    import fontTools
    from io import BytesIO
    reader = pypdf.PdfReader(BytesIO(data))
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 200:
        raise ValueError("Unsupported PDF")
    # Compute the canonical plain page text exactly once; no layout normalization of hashes.
    texts = [page.extract_text() or "" for page in reader.pages]
    opening = "\n".join(texts[:3])
    doi = paper["doi"]
    doi_pattern = r"\s*".join(re.escape(c) for c in doi) + r"(?![a-z0-9_/-])"
    if not re.search(doi_pattern, opening.casefold()):
        raise ValueError("DOI not visible on opening pages")
    tokens = set(canonical_text(paper["title"]).split())
    found = set(canonical_text(opening).split())
    if not tokens or len(tokens & found) / len(tokens) < .85:
        raise ValueError("Title mismatch on opening pages")
    expected = paper["license"]
    match, restrictive, opposite = license_evidence(opening, expected)
    # Alternative pypdf layout mode is only for recognizing license text; plain
    # evidence offsets and hashes do not change. Any explicit restrictive license fails.
    layout = ""
    if not match and not restrictive:
        layout = "\n".join(page.extract_text(extraction_mode="layout") or "" for page in reader.pages[:min(3, len(reader.pages))])
        alt, alt_restrictive, alt_opposite = license_evidence(layout, expected)
        match, restrictive, opposite = match or alt, restrictive or alt_restrictive, opposite or alt_opposite
    if restrictive:
        raise ValueError("Permissive license not visible on opening pages or conflicting license: explicit restriction")
    if not match:
        raise ValueError("Permissive license not visible on opening pages or conflicting license: other license" if opposite
                         else "Permissive license not visible in plain or layout extraction")
    if RETRACTION.search(opening[:1500]) or (layout and RETRACTION.search(layout[:1500])):
        raise ValueError("Potential retraction/withdrawal in opening pages")
    text_pages = [{"page": i, "characters": len(text), "sha256": sha(text)} for i, text in enumerate(texts, 1)]
    if sum(p["characters"] for p in text_pages) < 1000:
        raise ValueError("Insufficient extractable text")
    return {"pypdf_version": pypdf.__version__, "fonttools_version": fontTools.__version__,
            "python_version": platform.python_version(), "pages": text_pages}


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
                if valid_doi(doi) and doi.startswith(prefix + "/") and doi not in seen:
                    seen.add(doi)
                    dois.append(doi)
                    metadata[doi] = item
            from benchmarks.phase4_focus import topical_matches
            dois.sort(key=lambda doi: (
                domain not in topical_matches((metadata[doi].get("title") or [""])[0]),
                rank("acquisition-v1", domain, doi)))
            sources.append({"params": params, "sha256": sha(response.content), "dois": dois})
            pools.append(dois)
        except Exception as exc:
            sources.append({"params": params, "error_type": type(exc).__name__})
            pools.append([])
    ordered = [pool[i] for i in range(max(map(len, pools), default=0)) for pool in pools if i < len(pool)]
    return sources, ordered, metadata


def acquire(domain, out, client, fetch=fetch_pdf, inspect=inspect_pdf, as_of=None, pmc_fetch=fetch_pmc_pdf,
            pool=discover_pool, candidate_screen=None, protocol="agentstudio-phase4b-acquisition-v2",
            notice=NOTICE, reserve=0):
    if type(reserve) is not int or not 0 <= reserve <= MAX_RESERVE:
        raise ValueError("Invalid candidate reserve")
    as_of = as_of or date.today()
    out.mkdir(parents=True, exist_ok=True)
    papers_dir = out / "papers"
    papers_dir.mkdir(exist_ok=True)
    report = {"protocol": protocol, "domain": domain,
              "python_version": platform.python_version(),
              "commit": os.getenv("GITHUB_SHA"), "as_of": as_of.isoformat(),
              "notice": notice, "reserve": reserve, "queries": [], "attempts": [], "papers": [], "complete": False}
    queries, candidates, search_metadata = pool(domain, client)
    report["queries"] = queries
    seen_hashes = set()
    for doi in candidates:
        attempt = {"doi": doi}
        report["attempts"].append(attempt)
        try:
            preliminary, preliminary_reason = screen(search_metadata[doi], doi, as_of)
            if not preliminary_reason and candidate_screen:
                attempt["search_title"] = preliminary["title"]
                preliminary_reason = candidate_screen(domain, preliminary)
            if preliminary_reason:
                attempt["status"] = "search_prescreen_" + preliminary_reason
                continue
            response = client.get(BASE + "/works/" + doi)
            response.raise_for_status()
            item = response.json()["message"]
            attempt["metadata_sha256"] = sha(response.content)
            paper, reason = screen(item, doi, as_of)
            if not reason and candidate_screen:
                attempt["exact_title"] = paper["title"]
                reason = candidate_screen(domain, paper)
            if reason:
                attempt["status"] = reason
                continue
            url = pdf_url(item, doi)
            attempt["requested_url"] = url
            archive = None
            try:
                if not url:
                    raise ValueError("No supported publisher PDF route")
                data, actual_url = fetch(client, url)
            except Exception as exc:
                # Do not evade paywalls or bypass publisher controls: retry only
                # the independently licensed official PMC archive for this DOI.
                attempt["publisher_failure"] = {"type": type(exc).__name__,
                                                "reason": str(exc)[:180] if isinstance(exc, ValueError) else None,
                                                "http_status": getattr(getattr(exc, "response", None), "status_code", None)}
                data, actual_url, archive = pmc_fetch(client, paper, fetch)
                attempt["archive_route"] = archive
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
            if archive:
                paper["archive_provenance"] = archive
            # Retain only version-matched, license-checked bytes; cite original metadata in manifest.
            (papers_dir / (pid + ".pdf")).write_bytes(data)
            report["papers"].append(paper)
            seen_hashes.add(pdf_hash)
            attempt["status"] = "acquired"
            attempt["pdf_sha256"] = pdf_hash
            if len(report["papers"]) == TARGET + reserve:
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
    report["complete"] = TARGET <= len(report["papers"]) <= TARGET + reserve
    # A blank packet explicitly records work NOT done. Never emit dummy independent reviews.
    packet = {"domain": domain, "notice": "Blank screening and annotation intake; no gold labels supplied.",
              "papers": [{"paper_id": p["paper_id"], "doi": p["doi"], "title": p["title"],
                          "eligibility": None, "exclusion_reason": None, "claims": []} for p in report["papers"]]}
    (out / "screening-intake.json").write_text(json.dumps(packet, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "acquisition.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"domain": domain, "counts": report["counts"], "acquired": len(report["papers"]),
                      "complete": report["complete"], "notice": notice}), flush=True)
    # Shortfalls are data, not silently successful corpus creation; use nonzero for workflow gate.
    return report


def main():
    import httpx
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--domain", required=True, choices=DOMAINS)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--focused", action="store_true", help="Use pre-freeze conservative title prescreen")
    p.add_argument("--reserve", type=int, choices=range(MAX_RESERVE + 1), default=0)
    args = p.parse_args()
    options = {"reserve": args.reserve}
    if args.focused:
        from benchmarks.phase4_focus import discover_focused, focused_screen, NOTICE as focus_notice
        options.update({"pool": discover_focused, "candidate_screen": focused_screen,
                   "protocol": "agentstudio-phase4b-focused-v1", "notice": focus_notice + " " + NOTICE})
    with httpx.Client(timeout=httpx.Timeout(20, read=30), follow_redirects=False,
                      headers={"User-Agent": "AgentStudioResearch/0.2"}) as client:
        report = acquire(args.domain, args.output, client, **options)
    if not report["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
