"""Bounded scholarly search plus optional local Hugging Face semantic ranking."""
import os
import re
import math
from collections import Counter
from functools import lru_cache
from html import unescape
from urllib.parse import quote
import httpx
from backend.research import terms
from backend.slr import PacedClient, doi_value, exact_metadata, sha, RETRACTION

MODEL = "BAAI/bge-small-en-v1.5"

def clean(value):
    return unescape(re.sub(r"<[^>]*>", " ", value if isinstance(value, str) else ""))[:6000].strip()

def tokens(text):
    return Counter(terms(text))

def lexical(query, texts):
    target = tokens(query)
    return [sum((target & tokens(t)).values()) / max(1, sum(target.values())) for t in texts]

@lru_cache(maxsize=1)
def load_embedder(revision):
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(MODEL, revision=revision, local_files_only=True,
                               trust_remote_code=False, device="cpu", model_kwargs={"use_safetensors": True})
    model.max_seq_length = 256
    return model

def local_embeddings(query, texts):
    revision = os.getenv("AGENTSTUDIO_HF_REVISION", "")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Pinned Hugging Face model revision not configured")
    model = load_embedder(revision)
    return model.encode(["Represent this sentence for searching relevant passages: " + query] + texts,
                        normalize_embeddings=True, show_progress_bar=False).tolist()

def rank(query, candidates, semantic=False, embedder=None):
    texts = [c["title"] + "\n" + c.get("abstract", "") for c in candidates]
    scores = lexical(query, texts)
    status = "not_requested"
    similarities = None
    if semantic and texts:
        try:
            vectors = (embedder or local_embeddings)(query, texts)
            if len(vectors) != len(texts) + 1 or not vectors[0]:
                raise ValueError("Invalid embedding output")
            def cosine(a, b):
                if len(a) != len(b) or not all(math.isfinite(float(x)) for x in a+b):
                    raise ValueError("Invalid vectors")
                den = math.sqrt(sum(x*x for x in a)*sum(x*x for x in b))
                if not den:
                    raise ValueError("Zero embedding")
                return sum(x*y for x, y in zip(a,b))/den
            similarities = [cosine(vectors[0], v) for v in vectors[1:]]
            status = "hybrid"
        except Exception:
            status = "lexical_fallback"
    elif semantic:
        status = "no_candidates"
    def ranks(values):
        return {index: r+1 for r,index in enumerate(sorted(range(len(values)), key=lambda i:(-values[i], candidates[i]["doi"])))}
    lr = ranks(scores)
    sr = ranks(similarities) if similarities is not None else {}
    result = []
    for i,c in enumerate(candidates):
        fused = 1/(60+lr[i]) + (1/(60+sr[i]) if sr else 0)
        result.append(dict(c, lexical_overlap=round(scores[i],4),
                           semantic_similarity=round(similarities[i],4) if sr else None, rank_score=fused))
    return sorted(result, key=lambda x:(-x["rank_score"],x["doi"])), status

def lanes(query):
    keywords = list(dict.fromkeys(terms(query)))[:10]
    return list(dict.fromkeys([query.strip(), " ".join(keywords)])) if keywords else [query.strip()]

def openalex_abstract(index):
    """Reconstruct only bounded, well-formed inverted-index abstracts."""
    if not isinstance(index, dict) or len(index) > 2000:
        return ""
    words = {}
    for word, positions in index.items():
        if not isinstance(word, str) or len(word)>200 or not isinstance(positions, list):
            return ""
        for position in positions[:2000]:
            if type(position) is not int or not 0 <= position < 2000 or position in words:
                return ""
            words[position] = word
    if not words or len(words) != max(words)+1:
        return ""
    return clean(" ".join(words[i] for i in range(len(words))))


def search(query, limit, semantic=False, client=None, embedder=None, year_from=None, year_to=None):
    own = client is None
    client = client or httpx.Client(timeout=12, follow_redirects=False, headers={"User-Agent":"AgentStudioAcademic/1.0"})
    providers = ["Crossref", "Europe PMC"]
    if os.getenv("OPENALEX_API_KEY"):
        providers.append("OpenAlex")
    pacers = {p: PacedClient(client) if own else client for p in providers}
    pool, ledger, excluded = {}, [], []
    try:
        for q in lanes(query):
            for provider in providers:
                log = {"provider":provider, "query":q,"requested":25,"status":"failed"}
                ledger.append(log)
                try:
                    if provider == "Crossref":
                        params={"query.bibliographic":q,"rows":25}
                        filters=[f"from-pub-date:{year_from}-01-01" if year_from else "", f"until-pub-date:{year_to}-12-31" if year_to else ""]
                        if any(filters): params["filter"]=",".join(filter(None,filters))
                        r = pacers[provider].get("https://api.crossref.org/works", params=params)
                        r.raise_for_status()
                        body = r.json()["message"]
                        rows = [(x.get("DOI"), (x.get("title") or [""])[0],x.get("abstract")) for x in body["items"]]
                        total = body.get("total-results")
                    elif provider == "Europe PMC":
                        r = pacers[provider].get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                                                params={"query":q if not (year_from or year_to) else f"({q}) AND PUB_YEAR:[{year_from or 1800} TO {year_to or 2100}]","pageSize":25,"format":"json","resultType":"core"})
                        r.raise_for_status()
                        body = r.json()
                        rows = [(x.get("doi"),x.get("title"),x.get("abstractText")) for x in body["resultList"]["result"]]
                        total = body.get("hitCount")
                    else:
                        params={"search":q,"per-page":25,"api_key":os.environ["OPENALEX_API_KEY"]}
                        if year_from or year_to: params["filter"]=f"publication_year:{year_from or 1800}-{year_to or 2100}"
                        r = pacers[provider].get("https://api.openalex.org/works",params=params)
                        r.raise_for_status()
                        body = r.json()
                        rows = [(x.get("doi"),x.get("display_name"),openalex_abstract(x.get("abstract_inverted_index"))) for x in body["results"]]
                        total = body.get("meta",{}).get("count")
                    log.update(status="completed", returned=len(rows), reported_total=total,
                               response_sha256=sha(r.content), missing_doi=0)
                    for d,t,a in rows[:25]:
                        d = doi_value(d)
                        if not d or not clean(t):
                            log["missing_doi"] += 1
                            continue
                        candidate = pool.setdefault(d,{"doi":d,"title":clean(t),"abstract":clean(a),"origins":[]})
                        candidate["origins"].append({"provider":provider,"query":q})
                        if not candidate["abstract"] and a and lexical(candidate["title"], [clean(t)])[0] >= .65:
                            candidate["abstract"]=clean(a)
                except Exception as exc:
                    log.update(error_type=type(exc).__name__, http_status=getattr(getattr(exc,"response",None),"status_code",None))
        ranked, status = rank(query,list(pool.values()),semantic,embedder)
        verified, failures = [], []
        # Bound exact registry calls, keep failures visible, never promote unverified hits.
        for candidate in ranked[:min(limit+8,33)]:
            if len(verified) >= limit:
                break
            try:
                paper = exact_metadata(candidate["doi"],pacers["Crossref"])
                if paper.get("registry_update") or RETRACTION.search(paper["title"]):
                    failures.append({"doi":candidate["doi"],"reason":"registry_update_review_required"})
                    continue
                # Prevent abstract/title attachment to the wrong registry identity.
                if lexical(candidate["title"],[paper["title"]])[0] < .65:
                    failures.append({"doi":candidate["doi"],"reason":"title_identity_mismatch"})
                    continue
                if (year_from or year_to) and (type(paper.get("year")) is not int or not (year_from or 1800)<=paper["year"]<=(year_to or 2100)):
                    excluded.append({"doi":candidate["doi"],"reason":"registry_year_outside_filter_or_missing"})
                    continue
                verified.append({**candidate, **paper, "url":"https://doi.org/"+quote(candidate["doi"],safe="/"),
                                 "evidence_level":"metadata_only", "abstract_status":"provider_supplied_unverified"})
            except Exception as exc:
                failures.append({"doi":candidate["doi"],"reason":type(exc).__name__,
                                 "http_status":getattr(getattr(exc,"response",None),"status_code",None)})
        return {"papers":verified,"searches":ledger,"candidate_count":len(pool),"verification_failures":failures,
                "filter_exclusions":excluded,"year_range":[year_from,year_to],"ranking_mode":status,"model":MODEL if status=="hybrid" else None,
                "model_revision":os.getenv("AGENTSTUDIO_HF_REVISION") if status=="hybrid" else None,
                "execution_complete":all(x["status"]=="completed" for x in ledger) and not failures,
                "notice":"Bounded discovery of DOI-bearing metadata, not an exhaustive systematic search or evidence of claim support. Ranking is advisory; provider abstracts are not verified full-text findings. OpenAlex requires server configuration."}
    finally:
        if own:
            client.close()
