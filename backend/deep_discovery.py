"""Opt-in metadata-only deep search; never changes production SLR or PDF gates."""
from urllib.parse import quote
from backend.slr import (BASE, canonical, doi_value, exact_metadata, require,
                         screen, phrase_in, sha, search_parameters, search_rows, validate_protocol, failure)

CITATION_API = "https://api.opencitations.net/index/v2"
PAGE_ROWS = 50
MAX_PAGES = 3
SEED_LIMIT = 2
EDGE_LIMIT = 10
MAX_RESPONSE = 8_000_000


def read_response(response):
    response.raise_for_status()
    require(len(response.content) <= MAX_RESPONSE, "Oversized metadata response")
    return response.json()


def pid_doi(field):
    if not isinstance(field, str):
        return None
    ids = {doi_value(t[4:]) for t in field.split() if t.startswith("doi:")}
    ids.discard(None)
    return next(iter(ids)) if len(ids) == 1 else None


def search_pages(protocol, client, pages=2):
    validate_protocol(protocol)
    require(not protocol["seed_dois"] and len(protocol["queries"]) == 3
            and all(q.get("database","Crossref") == "Crossref" and q["rows"] == PAGE_ROWS
                    for q in protocol["queries"]), "Deep comparison requires three fixed Crossref lanes, no external seeds")
    require(type(pages) is int and 1 <= pages <= MAX_PAGES, "Page budget exceeded")
    queries, records = [], {}
    for i, q in enumerate(protocol["queries"]):
        url, params = search_parameters(q,*protocol["year_range"])
        seen_pages = set()
        for page in range(pages):
            info = {"query_index":i,"page":page+1,"status":"failed","returned":0,
                    "offset":page*PAGE_ROWS,"params":params}
            queries.append(info)
            try:
                r=client.get(url,params={**params, **({"offset":page*PAGE_ROWS} if page else {})})
                read_response(r)
                items,total,field=search_rows("Crossref",r)
                require(isinstance(items,list) and len(items)<=PAGE_ROWS and all(isinstance(x,dict) for x in items)
                        and type(total) is int and total>=len(items),"Malformed search page")
                raw=[item.get(field) for item in items]
                signature=sha(canonical(raw))
                require(signature not in seen_pages,"Repeated search page")
                seen_pages.add(signature)
                info.update(returned=len(raw),reported_total=total,response_sha256=sha(r.content),
                            invalid_dois=sum(doi_value(d) is None for d in raw),status="completed")
                for j,d in enumerate(raw):
                    d=doi_value(d)
                    if d:
                        records.setdefault(d,[]).append({"kind":"query","query_index":i,"page":page+1,"row":j})
                if len(items)<PAGE_ROWS or (page+1)*PAGE_ROWS>=total:
                    info["stop"]="exhausted_or_short_page"
                    break
                if page+1 == pages:
                    info["stop"]="page_budget"
                    break
            except Exception as exc:
                info.update(status="failed",**failure(exc))
                break
    return queries,records


def citation_candidates(seed, direction, client):
    require(direction in ("citations","references") and doi_value(seed)==seed,"Invalid citation request")
    url=f"{CITATION_API}/{direction}/doi:"+quote(seed,safe="/")
    r=client.get(url)
    rows=read_response(r)
    require(isinstance(rows,list) and len(rows)<=10000 and all(isinstance(x,dict) for x in rows),"Malformed citation list")
    source,target=("cited","citing") if direction=="citations" else ("citing","cited")
    matches, invalid = set(),0
    for row in rows:
        # Require the returned edge to identify the exact seed and a distinct DOI.
        a,b=pid_doi(row.get(source)),pid_doi(row.get(target))
        if a!=seed or b is None or b==seed:
            invalid+=1
            continue
        matches.add(b)
    selected=sorted(matches)[:EDGE_LIMIT]
    return selected,{"seed":seed,"direction":direction,"status":"completed","returned_edges":len(rows),
                     "invalid_edges":invalid,"unique_valid_targets":len(matches),"selected":len(selected),
                     "response_sha256":sha(r.content),"truncated":len(matches)>EDGE_LIMIT}


def verify(doi, protocol, client):
    try:
        paper=exact_metadata(doi,client)
        state,reason,flags=screen(paper,protocol)
        return {"metadata":paper,"status":state or "retrieval_deferred","reason":reason,"flags":flags}
    except Exception as exc:
        return {"status":"metadata_unavailable",**failure(exc)}


def seed_matches(record, groups):
    if record["status"] != "retrieval_deferred":
        return False
    title = record.get("metadata",{}).get("title","")
    return all(any(phrase_in(title, term) for term in group) for group in groups)


def discover(protocol, client, pages=2, expand=True, notify=None, seed_groups=()):
    require(isinstance(seed_groups,(tuple,list)) and len(seed_groups)<=4
            and all(isinstance(g,(tuple,list)) and 1<=len(g)<=12 and all(
                isinstance(t,str) and 1<=len(t.strip())<=100 for t in g) for g in seed_groups),
            "Invalid seed concept groups")
    notify=notify or (lambda *_:None)
    queries,origins=search_pages(protocol,client,pages)
    # Query rank interleaving, independent of gold labels.
    order=sorted(origins,key=lambda d:(min((o["page"],o["row"],o["query_index"]) for o in origins[d]),d))
    records={}
    for i,d in enumerate(order):
        notify("verification",f"{i+1}/{len(order)}")
        records[d]=verify(d,protocol,client)
    seeds=[d for d in order if seed_matches(records[d],seed_groups)][:SEED_LIMIT]
    edges=[]
    if expand:
        for seed in seeds:
            for direction in ("references","citations"):
                try:
                    targets,info=citation_candidates(seed,direction,client)
                    edges.append(info)
                    for d in targets:
                        origins.setdefault(d,[]).append({"kind":"citation","direction":direction,"seed":seed})
                        if d not in records:
                            records[d]=verify(d,protocol,client)
                except Exception as exc:
                    edges.append({"seed":seed,"direction":direction,"status":"failed",**failure(exc)})
    return {"protocol":protocol,"protocol_sha256":sha(canonical(protocol)),"page_budget":pages,
            "citation_seed_budget":SEED_LIMIT,"seed_concept_groups":seed_groups,"citation_target_budget_per_direction":EDGE_LIMIT,
            "searches":queries,"citation_seeds":seeds if expand else [],"citation_searches":edges,"citation_expansion_status":("disabled" if not expand else "no_eligible_seeds" if not seeds else "attempted"),
            "records":[dict(doi=d,origins=origins[d],**r) for d,r in records.items()],
            "execution_complete":all(q["status"]=="completed" for q in queries+edges),
            "notice":"Experimental metadata-only discovery. Citation links are not proof of relevance, full-text eligibility or evidence support."}
