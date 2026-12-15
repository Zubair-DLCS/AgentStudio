"""Observable scholarly discovery. Metadata is not claim-level evidence."""
import re
import httpx
from datetime import datetime, timezone

BASE = "https://api.crossref.org"

def event(stage, message, **extra):
    return {"stage": stage, "message": message,
            "timestamp": datetime.now(timezone.utc).isoformat(), **extra}

def normalize_doi(value):
    return re.sub(r"^https?://(?:dx\\.)?doi\\.org/", "", value.strip(), flags=re.I).lower()

def record(item):
    doi = normalize_doi(item.get("DOI", ""))
    date = item.get("published", {}).get("date-parts", [[]])[0]
    return {"doi": doi, "title": (item.get("title") or [""])[0],
            "authors": [" ".join(filter(None, [a.get("given"), a.get("family")])) for a in item.get("author", [])],
            "year": date[0] if date else None, "url": "https://doi.org/" + doi,
            "source": "Crossref", "evidence_level": "metadata_only"}

def discover(manuscript, objective, limit=10, client=None):
    query = objective.strip()
    yield event("input", "Research objective and manuscript received", manuscript_characters=len(manuscript))
    yield event("search", "Searching Crossref using the supplied objective", query=query)
    own = client is None
    client = client or httpx.Client(timeout=20, headers={"User-Agent": "AgentStudioResearch/0.2"})
    try:
        response = client.get(BASE + "/works", params={"query.bibliographic": query, "rows": limit})
        response.raise_for_status()
        items = response.json()["message"]["items"]
        seen = set()
        count = 0
        for item in items:
            doi = normalize_doi(item.get("DOI", ""))
            if not doi or doi in seen:
                continue
            seen.add(doi)
            yield event("verify", "Checking DOI metadata", doi=doi)
            try:
                check = client.get(BASE + "/works/" + doi)
                check.raise_for_status()
                paper = record(check.json()["message"])
                if paper["doi"] != doi or not paper["title"]:
                    raise ValueError("Metadata mismatch")
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                yield event("warning", "DOI metadata verification failed", doi=doi)
                continue
            count += 1
            yield event("paper", "DOI metadata retrieved", paper=paper)
        yield event("complete", "Discovery finished; relevance and claim support are not verified", count=count)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        yield event("error", "Scholarly search failed; no results fabricated")
    finally:
        if own:
            client.close()
