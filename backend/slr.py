"""Protocol-driven, auditable preliminary literature review.

A bounded search and model-audited draft are not independent study eligibility,
quality assessment, exhaustive retrieval, or a scientifically validated SLR.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time
from email.utils import parsedate_to_datetime
import unicodedata
from urllib.parse import quote, urlsplit

import httpx

from backend.autonomous import retrieve, balanced_evidence, permissive_license, publisher_access, publisher_pdf_url
from backend.research import BASE, normalize_doi, record
from backend.synthesis import synthesize, quarantine_passage

VERSION = "agentstudio-slr-protocol-v1"
MULTI_VERSION = "agentstudio-slr-protocol-v2"
FUSION_VERSION = "agentstudio-slr-protocol-v3"
FIELDED_VERSION = "agentstudio-slr-protocol-v4"
DATABASES = ("Crossref", "Europe PMC", "OpenAlex")
NOTICE = ("Bounded, reproducible preliminary review draft. Search result caps and unavailable full text "
          "limit recall. Metadata/title screening is not independent full-text eligibility or quality assessment. "
          "Model-supported claims are not human verified. Source-byte hashes are retrieval snapshots; "
          "passage hashes identify exact extracted text. PRISMA-style counts describe this run only.")
STATES = ("metadata_unavailable", "metadata_review_required", "security_review_required",
          "screen_excluded", "retrieval_deferred", "not_retrieved",
          "retrieved_without_passages", "fulltext_review_required")
DOI = re.compile(r"10\.\d{4,9}/[a-z0-9][a-z0-9._()/;:+-]{0,249}")
HASH = re.compile(r"[0-9a-f]{64}")
RETRACTION = re.compile(r"\b(?:retracted|withdrawn|retraction|expression of concern)\b", re.I)


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def norm(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def doi_value(value):
    if not isinstance(value, str):
        return None
    d = normalize_doi(value)
    return d if DOI.fullmatch(d) and ".." not in d and "//" not in d else None


def phrase_in(title, phrase):
    return bool(re.search(r"\b" + re.escape(norm(phrase)) + r"\b", norm(title)))


def validate_protocol(p):
    fields = {"protocol", "research_question", "queries", "seed_dois", "year_range",
              "eligible_types", "include_title_any", "exclude_title_any", "max_retrieval",
              "max_passages_per_paper", "max_evidence_passages"}
    require(isinstance(p, dict) and set(p) == fields and p["protocol"] in (VERSION, MULTI_VERSION, FUSION_VERSION, FIELDED_VERSION), "Invalid protocol fields/version")
    require(isinstance(p["research_question"], str) and 5 <= len(p["research_question"].strip()) <= 1500,
            "Invalid research question")
    q = p["queries"]
    query_fields = {"query", "rows"} if p["protocol"]==VERSION else {"query", "rows", "database"}
    def valid_fields(x):
        if p["protocol"] == FIELDED_VERSION and x.get("database") == "Crossref":
            return set(x) == query_fields | {"search_field"} and x["search_field"] in ("bibliographic", "title")
        return set(x) == query_fields
    require(isinstance(q, list) and len(q) <= 10 and all(isinstance(x, dict) and valid_fields(x)
                and x.get("database", "Crossref") in DATABASES
                and isinstance(x["query"], str) and 3 <= len(x["query"].strip()) <= 250
                and type(x["rows"]) is int and 1 <= x["rows"] <= 100 for x in q), "Invalid scholarly database queries")
    require(len({(x.get("database","Crossref"),x.get("search_field","bibliographic"),x["query"].strip()) for x in q}) == len(q), "Duplicate query")
    require(sum(x["rows"] for x in q) <= 150, "Total database row budget exceeds 150")
    seeds = p["seed_dois"]
    require(isinstance(seeds, list) and len(seeds) <= 20 and all(isinstance(d, str) and doi_value(d) == d for d in seeds)
            and len(set(seeds)) == len(seeds) and (q or seeds), "Invalid/duplicate or missing explicit DOI seeds")
    y = p["year_range"]
    require(isinstance(y, list) and len(y) == 2 and all(type(x) is int for x in y)
            and 1900 <= y[0] <= y[1] <= 2100, "Invalid year range")
    typ = p["eligible_types"]
    require(isinstance(typ, list) and typ and len(set(typ)) == len(typ)
            and set(typ) <= {"journal-article", "proceedings-article", "posted-content", "preprint", "book-chapter"},
            "Invalid publication types")
    for k in ("include_title_any", "exclude_title_any"):
        a = p[k]
        require(isinstance(a, list) and len(a) <= 30 and all(isinstance(x, str) and norm(x)
                and 1 <= len(x) <= 100 for x in a), "Invalid title terms")
        require(len({norm(x) for x in a}) == len(a), "Duplicate normalized title terms")
    require(not set(map(norm, p["include_title_any"])) & set(map(norm, p["exclude_title_any"])),
            "Conflicting title terms")
    for k, high in (("max_retrieval", 20), ("max_passages_per_paper", 15), ("max_evidence_passages", 40)):
        require(type(p[k]) is int and 1 <= p[k] <= high, "Invalid budget: " + k)
    return p


def failure(exc):
    out = {"error_type": type(exc).__name__}
    if isinstance(exc, httpx.HTTPStatusError):
        out["http_status"] = exc.response.status_code
    return out


class PacedClient:
    """Bound retries on transient registry errors; respect Retry-After."""
    def __init__(self, client, clock=time.monotonic, sleep=time.sleep, *,
                 min_interval=1, max_cooldown=30, attempts=3, retry_base=2):
        require(1 <= min_interval <= 60 and 1 <= max_cooldown <= 120
                and 1 <= attempts <= 4 and 2 <= retry_base <= 15, "Invalid pacing limits")
        self.client, self.clock, self.sleep = client, clock, sleep
        self.min_interval, self.max_cooldown = min_interval, max_cooldown
        self.attempts, self.retry_base = attempts, retry_base
        self.next_request = clock()
        self.blocked = False

    def get(self, url, **kwargs):
        if self.blocked:
            raise TimeoutError("Registry cooldown exceeds run retry budget")
        for attempt in range(self.attempts):
            self.sleep(max(0, self.next_request-self.clock()))
            try:
                response = self.client.get(url, **kwargs)
            except httpx.TransportError:
                self.next_request = self.clock() + self.retry_base * 2**attempt
                if attempt == self.attempts-1:
                    raise
                continue
            self.next_request = self.clock() + self.min_interval
            if response.status_code not in (408,429,500,502,503,504):
                return response
            if response.status_code==429 and response.headers.get("X-RateLimit-Credits-Remaining")=="0":
                # Documented exhausted daily quota: retries cannot restore it.
                return response
            value = response.headers.get("Retry-After", "")
            try:
                wait = int(value) if value.isascii() and value.isdecimal() and len(value) < 12 else (
                    max(0, parsedate_to_datetime(value).timestamp()-time.time()) if value else 0)
            except (ValueError, TypeError, OverflowError, OSError):
                wait = 0
            delay = max(self.min_interval, self.retry_base * 2**attempt, wait)
            if delay > self.max_cooldown:
                # Do not evade an extended server cooldown with subsequent lookups.
                self.blocked = True
                raise TimeoutError("Registry requested a cooldown above the run's retry budget")
            self.next_request = self.clock()+delay
            if attempt == self.attempts-1:
                return response

    def stream(self, *args, **kwargs):
        return self.client.stream(*args, **kwargs)


def exact_metadata(doi, client):
    """Independent exact registry lookup, not search-hit identity."""
    if doi.startswith("10.48550/arxiv."):
        require(re.fullmatch(r"10\.48550/arxiv\.[0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?", doi), "Unsupported arXiv identifier")
        response = client.get("https://api.datacite.org/dois/" + quote(doi, safe="/"))
        response.raise_for_status()
        item = response.json()["data"]["attributes"]
        paper = {"doi": doi_value(item["doi"]), "title": item["titles"][0]["title"],
                 "authors": [a.get("name", "") for a in item.get("creators", [])],
                 "year": item.get("publicationYear"), "source": "DataCite",
                 "publication_type": "preprint", "registry_update": False}
        licenses={permissive_license(x.get("rightsUri")) for x in item.get("rightsList",[]) if isinstance(x,dict)}
        licenses.discard(None)
        if len(licenses)==1:paper["license_url"]=licenses.pop()
    else:
        response = client.get(BASE + "/works/" + quote(doi, safe="/"))
        response.raise_for_status()
        item = response.json()["message"]
        paper = record(item)
        paper.update(publication_type=item.get("type"),
                     registry_update=bool(item.get("update-to") or item.get("updated-by")))
        paper.update(publisher_access(item))
    require(paper["doi"] == doi and isinstance(paper["title"], str) and paper["title"].strip(), "Registry identity mismatch")
    paper["metadata_response_sha256"] = sha(response.content)
    return paper


def screen(paper, protocol):
    title = paper["title"]
    _, flags = quarantine_passage(title)
    if flags:
        return "security_review_required", "explicit_instruction_like_title", flags
    if RETRACTION.search(title) or paper["registry_update"]:
        return "metadata_review_required", "possible_retraction_or_registry_update", []
    year = paper["year"]
    if type(year) is not int or not paper["publication_type"]:
        return "metadata_review_required", "missing_year_or_publication_type", []
    lo, hi = protocol["year_range"]
    if not lo <= year <= hi:
        return "screen_excluded", "outside_preregistered_year_range", []
    if paper["publication_type"] not in protocol["eligible_types"]:
        return "screen_excluded", "publication_type_not_eligible", []
    if any(phrase_in(title, t) for t in protocol["exclude_title_any"]):
        return "screen_excluded", "declared_title_exclusion_term", []
    if protocol["include_title_any"] and not any(phrase_in(title, t) for t in protocol["include_title_any"]):
        return "screen_excluded", "missing_declared_title_term", []
    return None, None, []


def collected_evidence(doc, paper, limit):
    require(doc["doi"] == paper["doi"] and doc["name"] == paper["title"][:300]
            and isinstance(doc["sha256"], str) and HASH.fullmatch(doc["sha256"]), "Retrieved source identity/hash invalid")
    u = urlsplit(doc["source_url"])
    require(u.scheme == "https" and not u.username and not u.password and not u.fragment
            and u.port in (None, 443), "Unsupported source URL")
    if paper["doi"].startswith("10.48550/arxiv."):
        require(doc["source_url"] == "https://arxiv.org/pdf/" + paper["doi"].split("arxiv.",1)[1],
                "arXiv source route mismatch")
    elif doc.get("format")=="Licensed repository PDF":
        from backend.licensed_locations import safe_location,CC_BY,CC0
        proof=doc.get("location_proof",{})
        require(safe_location(doc["source_url"]) and proof.get("provider")=="OpenAlex"
                and proof.get("doi")==paper["doi"] and proof.get("url")==doc["source_url"]
                and proof.get("version") in ("publishedVersion","acceptedVersion","submittedVersion")
                and {"cc-by":CC_BY,"cc0":CC0}.get(proof.get("license"))==doc.get("license_url")
                and isinstance(proof.get("metadata_response_sha256"),str)
                and HASH.fullmatch(proof["metadata_response_sha256"]), "Repository provenance mismatch")
    elif doc.get("format")=="National library VOR PDF":
        from backend.national_library_access import archive_url,LICENSE
        proof=doc.get("location_proof",{})
        require(archive_url(doc["source_url"]) and proof.get("provider")=="German National Library"
                and proof.get("doi")==paper["doi"] and proof.get("url")==doc["source_url"]
                and proof.get("version")=="publishedVersion" and proof.get("license")=="cc-by"
                and doc.get("license_url")==LICENSE==permissive_license(paper.get("publisher_vor_license"))
                and isinstance(proof.get("metadata_response_sha256"),str)
                and HASH.fullmatch(proof["metadata_response_sha256"]), "National library provenance mismatch")
    elif doc.get("format")=="NCBI BioC XML":
        require(u.hostname=="www.ncbi.nlm.nih.gov" and not u.query and
                re.fullmatch(r"/research/bionlp/RESTful/pmcoa.cgi/BioC_xml/PMC[0-9]+/unicode",u.path)
                and permissive_license(doc.get("license_url")), "BioC source rights or provenance mismatch")
    elif doc.get("format")=="Publisher VOR PDF":
        require(publisher_pdf_url(doc["source_url"]) and doc["source_url"] in paper.get("publisher_pdf_links",[])
                and permissive_license(doc.get("license_url"))==permissive_license(paper.get("publisher_vor_license"))
                and permissive_license(doc.get("license_url")), "Publisher source rights or provenance mismatch")
    else:
        require(u.hostname == "www.ebi.ac.uk" and not u.query and
                re.fullmatch(r"/europepmc/webservices/rest/PMC[0-9]+/fullTextXML", u.path),
                "Europe PMC source route mismatch")
    require(isinstance(doc["passages"], list) and len(doc["passages"]) <= limit, "Passage budget exceeded")
    out = []
    for p in doc["passages"]:
        text, locator, page = p["passage"], p["locator"], p["page"]
        require(isinstance(text, str) and text.strip() and len(text) <= 2000
                and isinstance(locator, str) and locator.strip() and type(page) is int and page >= 1, "Invalid extracted passage")
        # Authors and arbitrary external metadata are kept out of model payload.
        _, flags = quarantine_passage(text)
        require(all(text[f["start"]:f["end"]] == f["text"] for f in flags), "Quarantine offset mismatch")
        item = {"name": doc["name"], "doi": doc["doi"], "sha256": doc["sha256"], "source_url": doc["source_url"],
                "page": page, "locator": locator, "passage": text, "passage_sha256": sha(text),
                "candidate_quarantine": flags}
        out.append(item)
    return out


def counts(report):
    rows = report["records"]
    status = Counter(r["status"] for r in rows)
    require(all(k in STATES for k in status), "Invalid terminal record state")
    db = sum(q["returned"] for q in report["searches"])
    seed = len(report["protocol"]["seed_dois"])
    invalid = len(report["invalid_identifiers"])
    duplicate = sum(len(r["origins"])-1 for r in rows)
    require(db + seed == len(rows) + invalid + duplicate, "Identification counts do not reconcile")
    sought = status["not_retrieved"] + status["retrieved_without_passages"] + status["fulltext_review_required"]
    return {"records_identified_database": db, "records_identified_other_methods": seed,
            "duplicate_records_removed": duplicate, "invalid_identifiers_removed": invalid,
            "unique_records": len(rows), "by_terminal_state": {s:status[s] for s in STATES},
            "records_excluded_by_declared_metadata_title_rules": status["screen_excluded"],
            "reports_sought": sought, "reports_not_retrieved": status["not_retrieved"],
            "reports_retrieved": sought-status["not_retrieved"],
            "reports_deferred_by_budget": status["retrieval_deferred"],
            "full_text_eligibility_pending": status["fulltext_review_required"]+status["retrieved_without_passages"],
            "independently_included_studies": 0, "final_prisma_flow": False}


def search_parameters(q, lo, hi):
    database = q.get("database", "Crossref")
    if database == "Crossref":
        field = q.get("search_field", "bibliographic")
        require(field in ("bibliographic", "title"), "Invalid Crossref search field")
        return BASE + "/works", {"query."+field:q["query"],"rows":q["rows"],
                    "filter":f"from-pub-date:{lo}-01-01,until-pub-date:{hi}-12-31"}
    if database == "Europe PMC":
        return "https://www.ebi.ac.uk/europepmc/webservices/rest/search", {
            "query":f"({q['query']}) AND FIRST_PDATE:[{lo}-01-01 TO {hi}-12-31]",
            "pageSize":q["rows"],"format":"json","resultType":"lite"}
    return "https://api.openalex.org/works", {
        "search":q["query"],"per-page":q["rows"],"select":"doi,id",
        "filter":f"from_publication_date:{lo}-01-01,to_publication_date:{hi}-12-31"}


def search_rows(database, response):
    body = response.json()
    if database == "Crossref":
        body = body["message"]
        return body["items"],body["total-results"],"DOI"
    if database == "Europe PMC":
        return body["resultList"]["result"],body["hitCount"],"doi"
    return body["results"],body["meta"]["count"],"doi"


def run(protocol, client, *, retrieval=retrieve, writer=synthesize, metadata_only=False, notify=None, evidence_only=False, strict_license=False):
    validate_protocol(protocol)
    notify = notify or (lambda *_: None)
    notify("protocol", "Protocol validated; beginning bounded discovery")
    report = {"protocol": protocol, "protocol_sha256": sha(canonical(protocol)), "notice": NOTICE,
              "started_at": datetime.now(timezone.utc).isoformat(), "commit": os.getenv("GITHUB_SHA"),
              "searches": [], "invalid_identifiers": [], "records": [], "evidence": [],
              "draft_review": None, "execution_complete": False}
    by_doi = {}
    def identify(raw, origin):
        doi = doi_value(raw)
        if doi is None:
            report["invalid_identifiers"].append({"origin": origin, "identifier_sha256": sha(canonical(raw))})
            return
        if doi not in by_doi:
            by_doi[doi] = {"doi": doi, "origins": [], "status": None,
                           "full_text_eligibility": None, "quality_assessment": None}
        by_doi[doi]["origins"].append(origin)
    # Explicit seeds first. Database rows are identified separately, then deduplicated.
    for i, doi in enumerate(protocol["seed_dois"]):
        identify(doi, {"method": "explicit_doi_seed", "index": i})
    lo, hi = protocol["year_range"]
    for i, q in enumerate(protocol["queries"]):
        database = q.get("database","Crossref")
        notify("discovery", f"Searching {database} query {i+1} of {len(protocol['queries'])}")
        url,params = search_parameters(q,lo,hi)
        info = {"database": database, "params": params, "returned": 0, "reported_total": None,
                "truncated": None, "status": "failed"}
        report["searches"].append(info)
        try:
            request_params = params.copy()
            if database == "OpenAlex":
                require(bool(os.getenv("OPENALEX_API_KEY")), "OpenAlex API key required")
                request_params["api_key"] = os.environ["OPENALEX_API_KEY"]
            r = client.get(url, params=request_params)
            r.raise_for_status()
            items,total,doi_field = search_rows(database,r)
            require(isinstance(items, list) and len(items) <= q["rows"]
                    and all(isinstance(x, dict) for x in items), "Malformed search rows")
            require(type(total) is int and total >= len(items), "Malformed total result count")
            info.update(returned=len(items), reported_total=total, truncated=total > len(items),
                        response_sha256=sha(r.content), status="completed")
            for j, item in enumerate(items):
                identify(item.get(doi_field), {"method": "database", "query_index": i, "row": j})
        except Exception as exc:
            info.update(failure(exc))
    report["records"] = list(by_doi.values())
    if protocol["protocol"] in (FUSION_VERSION, FIELDED_VERSION):
        # Reciprocal-rank fusion, one best rank per database. Repeating a
        # query in one registry cannot manufacture cross-registry agreement.
        from fractions import Fraction

        def fusion_rank(row):
            seeds = [o["index"] for o in row["origins"] if o["method"] == "explicit_doi_seed"]
            if seeds:
                return (0, min(seeds), row["doi"])
            best = {}
            for origin in row["origins"]:
                db = protocol["queries"][origin["query_index"]]["database"]
                best[db] = min(best.get(db, origin["row"]), origin["row"])
            score = sum(Fraction(1, 61 + r) for r in best.values())
            return (1, -score, row["doi"])
        report["records"].sort(key=fusion_rank)
    elif protocol["protocol"] == MULTI_VERSION:
        # Interleave search lanes by best returned rank; explicit seeds remain
        # first. This reduces first-database bias within the retrieval budget.
        def rank(row):
            if any(o["method"]=="explicit_doi_seed" for o in row["origins"]):
                return (-1,min(o["index"] for o in row["origins"] if o["method"]=="explicit_doi_seed"),0)
            return min((o["row"],o["query_index"],1) for o in row["origins"])
        report["records"].sort(key=rank)
    attempts = 0
    for i, row in enumerate(report["records"], 1):
        notify("screening", f"Checking record {i} of {len(report['records'])}")
        try:
            paper = exact_metadata(row["doi"], client)
            row["metadata"] = paper
            state, reason, flags = screen(paper, protocol)
            if state:
                row.update(status=state, reason=reason, title_quarantine=flags)
                continue
        except Exception as exc:
            row.update(status="metadata_unavailable", reason="exact_metadata_lookup_failed", **failure(exc))
            continue
        if metadata_only or attempts >= protocol["max_retrieval"]:
            row.update(status="retrieval_deferred", reason="metadata_only_or_budget")
            continue
        attempts += 1
        notify("retrieval", f"Retrieving eligible metadata candidate {attempts} of at most {protocol['max_retrieval']}")
        try:
            doc = retrieval(paper, protocol["research_question"], client,
                            max_passages=protocol["max_passages_per_paper"],
                            **({"require_license":True} if evidence_only or strict_license else {}))
            if not doc:
                row.update(status="not_retrieved", reason="no_supported_open_access_route")
                continue
            if evidence_only or strict_license:require(permissive_license(doc.get("license_url")), "Explicit permissive source license required")
            evidence = collected_evidence(doc, paper, protocol["max_passages_per_paper"])
            row["retrieval"] = {"source_url": doc["source_url"], "source_sha256": doc["sha256"],
                                "format": doc.get("format"), "candidate_passages": len(evidence),
                                **({"license_url":doc["license_url"]} if evidence_only or strict_license else {}),
                                **({"location_proof":doc["location_proof"]} if "location_proof" in doc else {})}
            row.update(status="fulltext_review_required" if evidence else "retrieved_without_passages",
                       reason="independent_eligibility_and_quality_pending" if evidence else "no_relevant_extractable_passages")
            report["evidence"].extend(evidence)
        except Exception as exc:
            row.update(status="not_retrieved", reason="retrieval_or_validation_failed", **failure(exc))
    report["prisma"] = counts(report)
    report["search_complete"] = all(q["status"] == "completed" for q in report["searches"])
    selected = balanced_evidence(report["evidence"], protocol["max_evidence_passages"])
    report["draft_evidence"] = selected
    report["draft_status"] = "not_requested" if metadata_only else "not_requested_evidence_only" if evidence_only else "abstained_no_evidence"
    if not metadata_only and not evidence_only and selected:
        notify("synthesis", f"Writing and auditing claims against {len(selected)} selected passages")
        try:
            draft = writer(protocol["research_question"], selected, revise=True)
            require(draft["sources"] == {f"E{i+1}": x for i,x in enumerate(selected)}, "Synthesis source mapping mismatch")
            require(all(c["status"] == "model_supported_not_human_verified" and c["citations"]
                        and all(i in draft["sources"] for i in c["citations"]) for c in draft["claims"]),
                    "Invalid claim/citation mapping")
            report["draft_review"] = draft
            report["draft_status"] = "model_audited_draft" if draft["claims"] else "abstained_no_supported_claims"
        except Exception as exc:
            report["draft_status"] = "synthesis_failed"
            report["draft_error"] = failure(exc)
    report["execution_complete"] = report["search_complete"] and report["draft_status"] != "synthesis_failed"
    if protocol["protocol"] == FIELDED_VERSION:
        # An unavailable exact record is neither an exclusion nor a verified
        # hit. Preserve the partial report but fail the new protocol closed.
        report["metadata_verification_complete"] = not any(
            r["status"] == "metadata_unavailable" for r in report["records"])
        report["execution_complete"] = report["execution_complete"] and report["metadata_verification_complete"]
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--metadata-only", action="store_true")
    args = parser.parse_args()
    require(args.protocol.stat().st_size <= 64_000, "Protocol too large")
    p = json.loads(args.protocol.read_bytes())
    require(args.metadata_only or os.getenv("AGENTSTUDIO_PROVIDER", "demo") != "demo", "Live provider required for review")
    with httpx.Client(timeout=30, follow_redirects=False, headers={"User-Agent": "AgentStudioResearch/0.2"}) as client:
        result = run(p, PacedClient(client), metadata_only=args.metadata_only)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k:result[k] for k in ("protocol_sha256","search_complete","prisma","draft_status","execution_complete")},
                     indent=2), flush=True)
    if not result["execution_complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
