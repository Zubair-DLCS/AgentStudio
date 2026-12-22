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

from backend.autonomous import retrieve, balanced_evidence
from backend.research import BASE, normalize_doi, record
from backend.synthesis import synthesize, quarantine_passage

VERSION = "agentstudio-slr-protocol-v1"
MULTI_VERSION = "agentstudio-slr-protocol-v2"
CITATION_VERSION = "agentstudio-slr-protocol-v3"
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
    if isinstance(p, dict) and p.get("protocol") == CITATION_VERSION:
        fields.add("citation_budget")
    require(isinstance(p, dict) and set(p) == fields and p["protocol"] in (VERSION, MULTI_VERSION, CITATION_VERSION), "Invalid protocol fields/version")
    require(isinstance(p["research_question"], str) and 5 <= len(p["research_question"].strip()) <= 1500,
            "Invalid research question")
    q = p["queries"]
    query_fields = {"query", "rows"} if p["protocol"]==VERSION else {"query", "rows", "database"}
    require(isinstance(q, list) and len(q) <= 10 and all(isinstance(x, dict) and set(x) == query_fields
                and x.get("database", "Crossref") in DATABASES
                and isinstance(x["query"], str) and 3 <= len(x["query"].strip()) <= 250
                and type(x["rows"]) is int and 1 <= x["rows"] <= 100 for x in q), "Invalid scholarly database queries")
    require(len({(x.get("database","Crossref"),x["query"].strip()) for x in q}) == len(q), "Duplicate query")
    citations = p.get("citation_budget", 0)
    require(type(citations) is int and 0 <= citations <= 50, "Invalid citation budget (0–50)")
    require(sum(x["rows"] for x in q) + citations <= 150, "Total database and citation row budget exceeds 150")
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
    def __init__(self, client, clock=time.monotonic, sleep=time.sleep):
        self.client, self.clock, self.sleep = client, clock, sleep
        self.next_request = clock()
        self.blocked = False

    def get(self, url, **kwargs):
        if self.blocked:
            raise TimeoutError("Registry cooldown exceeds run retry budget")
        for attempt in range(3):
            self.sleep(max(0, self.next_request-self.clock()))
            try:
                response = self.client.get(url, **kwargs)
            except httpx.TransportError:
                self.next_request = self.clock() + 2**(attempt+1)
                if attempt == 2:
                    raise
                continue
            self.next_request = self.clock() + 1
            if response.status_code not in (408,429,500,502,503,504):
                return response
            value = response.headers.get("Retry-After", "")
            try:
                wait = int(value) if value.isascii() and value.isdecimal() and len(value) < 12 else (
                    max(0, parsedate_to_datetime(value).timestamp()-time.time()) if value else 0)
            except (ValueError, TypeError, OverflowError, OSError):
                wait = 0
            delay = max(2**(attempt+1), wait)
            if delay > 30:
                # Do not evade an extended server cooldown with subsequent lookups.
                self.blocked = True
                raise TimeoutError("Registry requested a cooldown above the run's retry budget")
            self.next_request = self.clock()+delay
            if attempt == 2:
                return response

    def stream(self, *args, **kwargs):
        return self.client.stream(*args, **kwargs)


def exact_metadata(doi, client, reference_sink=None):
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
    else:
        response = client.get(BASE + "/works/" + quote(doi, safe="/"))
        response.raise_for_status()
        item = response.json()["message"]
        paper = record(item)
        paper.update(publication_type=item.get("type"),
                     registry_update=bool(item.get("update-to") or item.get("updated-by")))
    require(paper["doi"] == doi and isinstance(paper["title"], str) and paper["title"].strip(), "Registry identity mismatch")
    paper["metadata_response_sha256"] = sha(response.content)
    if reference_sink is not None and paper["source"] == "Crossref":
        refs = item.get("reference")
        if isinstance(refs, list):
            # Bound local processing and never send untrusted titles to a model.
            reference_sink[doi] = (len(refs), [(i, doi_value(r.get("DOI")),
                r.get("article-title", "")[:500] if isinstance(r.get("article-title"), str) else "")
                for i, r in enumerate(refs[:300]) if isinstance(r, dict)])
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
            and u.port in (None, 443) and u.hostname in ("arxiv.org", "www.ebi.ac.uk"), "Unsupported source URL")
    if paper["doi"].startswith("10.48550/arxiv."):
        require(doc["source_url"] == "https://arxiv.org/pdf/" + paper["doi"].split("arxiv.",1)[1],
                "arXiv source route mismatch")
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
    citation_rows = sum(o["method"] == "backward_citation" for r in rows for o in r["origins"])
    if report["protocol"]["protocol"] == CITATION_VERSION:
        expansion = report["citation_expansion"]
        require(citation_rows == expansion["selected"] <= report["protocol"]["citation_budget"],
                "Citation identification counts do not reconcile")
        by_doi = {r["doi"]: r for r in rows}
        anchors = {a["doi"] for a in expansion["anchors"]}
        for row in rows:
            for origin in row["origins"]:
                if origin["method"] == "backward_citation":
                    anchor = by_doi.get(origin["anchor_doi"], {})
                    require(origin["anchor_doi"] in anchors and origin["anchor_doi"] != row["doi"]
                            and any(o["method"] in ("database", "explicit_doi_seed") for o in anchor.get("origins", []))
                            and origin["anchor_metadata_sha256"] == anchor.get("metadata", {}).get("metadata_response_sha256")
                            and type(origin["reference_index"]) is int and 0 <= origin["reference_index"] < 300,
                            "Invalid citation provenance")
    else:
        require(citation_rows == 0, "Unexpected citation origins")
    invalid = len(report["invalid_identifiers"])
    duplicate = sum(len(r["origins"])-1 for r in rows)
    require(db + seed + citation_rows == len(rows) + invalid + duplicate, "Identification counts do not reconcile")
    sought = status["not_retrieved"] + status["retrieved_without_passages"] + status["fulltext_review_required"]
    return {"records_identified_database": db, "records_identified_other_methods": seed + citation_rows,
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
        return BASE + "/works", {"query.bibliographic":q["query"],"rows":q["rows"],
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


STOPWORDS = frozenset("a an and are as at be by for from how in into is it of on or that the their to using was were what which with".split())


def title_priority(title, protocol):
    """Deterministic lexical priority, not a relevance or eligibility decision."""
    def tokens(s):
        return {w[:-1] if len(w) > 4 and w.endswith("s") else w
                for w in norm(s).split() if len(w) >= 3 and w not in STOPWORDS}
    terms = tokens(protocol["research_question"] + " " + " ".join(q["query"] for q in protocol["queries"]))
    return (sum(phrase_in(title, p) for p in protocol["include_title_any"]),
            len(tokens(title) & terms))


def expand_citations(protocol, rows, metadata, refs, identify, notify):
    """Single-hop, bounded expansion of verified, eligible metadata anchors.

    Unknown-reference titles remain eligible for discovery; exact registry
    checks and the same declared screening rules apply to every added DOI.
    """
    budget = protocol["citation_budget"]
    audit = {"method": "ranked_single_hop_crossref_references", "budget": budget,
             "selected": 0, "anchors": [], "duplicate_or_existing": 0,
             "missing_or_invalid_doi": 0, "unsafe_title": 0,
             "eligible_anchors_with_references": 0}
    if not budget:
        return audit
    known = {r["doi"] for r in rows}
    ranked = []
    for i, row in enumerate(rows):
        d = row["doi"]
        if d not in refs or d not in metadata or not isinstance(metadata[d], dict):
            continue
        paper = metadata[d]
        state, _, _ = screen(paper, protocol)
        if state is not None or not refs[d][1]:
            continue
        score = title_priority(paper["title"], protocol)
        ranked.append((-score[0], -score[1], i, d))
    ranked.sort()
    audit["eligible_anchors_with_references"] = len(ranked)
    lanes = []
    for _, _, _, anchor in ranked[:8]:
        total, available = refs[anchor]
        audit["anchors"].append({"doi": anchor, "reference_count": total,
                                 "inspected": min(total,300),
                                 "metadata_sha256": metadata[anchor]["metadata_response_sha256"]})
        options = []
        for i, doi, title in available:
            if not doi:
                audit["missing_or_invalid_doi"] += 1
            elif doi in known:
                audit["duplicate_or_existing"] += 1
            elif quarantine_passage(title)[1]:
                audit["unsafe_title"] += 1
            else:
                score = title_priority(title, protocol)
                options.append((-score[0], -score[1], i, doi))
        lanes.append((anchor, iter(sorted(options))))
    notify("discovery", f"Citation expansion: up to {budget} new DOIs from {len(lanes)} verified anchors")
    while lanes and audit["selected"] < budget:
        remaining = []
        for anchor, lane in lanes:
            for _, _, i, doi in lane:
                if doi in known:
                    audit["duplicate_or_existing"] += 1
                    continue
                identify(doi, {"method": "backward_citation", "anchor_doi": anchor,
                               "anchor_metadata_sha256": metadata[anchor]["metadata_response_sha256"],
                               "reference_index": i})
                known.add(doi)
                audit["selected"] += 1
                remaining.append((anchor, lane))
                break
            if audit["selected"] >= budget:
                break
        lanes = remaining
    return audit


def run(protocol, client, *, retrieval=retrieve, writer=synthesize, metadata_only=False, notify=None):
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
    if protocol["protocol"] in (MULTI_VERSION, CITATION_VERSION):
        # Interleave search lanes by best returned rank; explicit seeds remain
        # first. This reduces first-database bias within the retrieval budget.
        def rank(row):
            if any(o["method"]=="explicit_doi_seed" for o in row["origins"]):
                return (-1,min(o["index"] for o in row["origins"] if o["method"]=="explicit_doi_seed"),0)
            return min((o["row"],o["query_index"],1) for o in row["origins"])
        report["records"].sort(key=rank)
    metadata_cache = {}
    if protocol["protocol"] == CITATION_VERSION:
        refs = {}
        # Resolve first-stage identities before choosing expansion anchors.
        for i, row in enumerate(report["records"], 1):
            notify("screening", f"Verifying discovery record {i} of {len(report['records'])}")
            try:
                metadata_cache[row["doi"]] = exact_metadata(row["doi"], client, refs)
            except Exception as exc:
                metadata_cache[row["doi"]] = exc
        report["citation_expansion"] = expand_citations(protocol, report["records"], metadata_cache, refs, identify, notify)
        # New records follow the original lane order until verified below.
        report["records"].extend(r for d,r in by_doi.items() if d not in metadata_cache)
        for row in report["records"]:
            if row["doi"] not in metadata_cache:
                try:
                    metadata_cache[row["doi"]] = exact_metadata(row["doi"], client)
                except Exception as exc:
                    metadata_cache[row["doi"]] = exc
        def retrieval_rank(row):
            paper = metadata_cache[row["doi"]]
            seed = any(o["method"] == "explicit_doi_seed" for o in row["origins"])
            score = title_priority(paper["title"], protocol) if isinstance(paper, dict) else (-1,-1)
            return (not seed, -score[0], -score[1])
        report["records"].sort(key=retrieval_rank)
    attempts = 0
    for i, row in enumerate(report["records"], 1):
        notify("screening", f"Checking record {i} of {len(report['records'])}")
        try:
            if row["doi"] in metadata_cache:
                paper = metadata_cache[row["doi"]]
                if isinstance(paper, Exception):
                    raise paper
            else:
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
                            max_passages=protocol["max_passages_per_paper"])
            if not doc:
                row.update(status="not_retrieved", reason="no_supported_open_access_route")
                continue
            evidence = collected_evidence(doc, paper, protocol["max_passages_per_paper"])
            row["retrieval"] = {"source_url": doc["source_url"], "source_sha256": doc["sha256"],
                                "format": doc.get("format"), "candidate_passages": len(evidence)}
            row.update(status="fulltext_review_required" if evidence else "retrieved_without_passages",
                       reason="independent_eligibility_and_quality_pending" if evidence else "no_relevant_extractable_passages")
            report["evidence"].extend(evidence)
        except Exception as exc:
            row.update(status="not_retrieved", reason="retrieval_or_validation_failed", **failure(exc))
    report["prisma"] = counts(report)
    report["search_complete"] = all(q["status"] == "completed" for q in report["searches"])
    selected = balanced_evidence(report["evidence"], protocol["max_evidence_passages"])
    report["draft_evidence"] = selected
    report["draft_status"] = "not_requested" if metadata_only else "abstained_no_evidence"
    if not metadata_only and selected:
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
