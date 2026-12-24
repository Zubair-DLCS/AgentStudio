"""Fixed-host Europe PMC open-access retrieval; no arbitrary URL fetching."""
import httpx
from backend.research import discover,event,normalize_doi
from backend.evidence import extract_pdf
from backend.synthesis import synthesize
import re

LICENSE=re.compile(r"https?://creativecommons\.org/(?:licenses/by/4\.0|publicdomain/zero/1\.0)/?",re.I)

def permissive_license(value):
    return value.replace("http://","https://").rstrip("/")+"/" if isinstance(value,str) and LICENSE.fullmatch(value) else None

def retrieve(paper, objective, client, max_passages=8, *, require_license=False):
    doi=paper["doi"]
    match=re.fullmatch(r"10\.48550/arxiv\.([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)",doi,re.I)
    if match:
        license_url=paper.get("license_url")
        if require_license and not permissive_license(license_url):return None
        with client.stream("GET","https://arxiv.org/pdf/"+match.group(1)) as response:
            response.raise_for_status()
            data=bytearray()
            for chunk in response.iter_bytes():
                if len(data)+len(chunk)>15_000_000:
                    raise ValueError("PDF too large")
                data.extend(chunk)
        doc=extract_pdf(bytes(data),objective)
        for p in doc["passages"]:
            p["locator"]="PDF page "+str(p["page"])
        return {**doc,"source_url":"https://arxiv.org/pdf/"+match.group(1),"name":paper["title"][:300],"doi":doi,"source":paper,"format":"arXiv PDF",**({"license_url":license_url} if require_license else {}),"passages":doc["passages"][:max_passages]}
    r=client.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",params={"query":'DOI:"'+doi+'" AND OPEN_ACCESS:Y',"format":"json","pageSize":5})
    r.raise_for_status()
    for item in r.json().get("resultList",{}).get("result",[]):
        pmc=item.get("pmcid","")
        if (not isinstance(item.get("doi"),str) or normalize_doi(item["doi"])!=doi
                or item.get("isOpenAccess")!="Y" or not isinstance(pmc,str) or not re.fullmatch(r"PMC[0-9]+",pmc)):
            continue
        with client.stream("GET","https://www.ebi.ac.uk/europepmc/webservices/rest/"+pmc+"/fullTextXML") as response:
            response.raise_for_status()
            data=bytearray()
            for chunk in response.iter_bytes():
                if len(data)+len(chunk)>5_000_000:
                    raise ValueError("Full text too large")
                data.extend(chunk)
        from defusedxml.ElementTree import fromstring
        import hashlib
        from backend.research import terms
        root=fromstring(bytes(data))
        # Only the top-level article metadata may establish identity. A DOI in
        # references, supplements or a related article is not sufficient.
        ids=root.findall("./front/article-meta/article-id")
        dois={normalize_doi("".join(x.itertext())) for x in ids if x.get("pub-id-type")=="doi"}
        require_pmc={''.join(x.itertext()).strip() for x in ids if x.get("pub-id-type")=="pmc"}
        if dois!={doi} or (require_pmc and require_pmc not in ({pmc},{pmc[3:]})):
            continue
        license_url=None
        if require_license:
            licenses=root.findall("./front/article-meta/permissions/license")
            candidates=[permissive_license(node.get("{http://www.w3.org/1999/xlink}href") or node.get("href")) for node in licenses]
            candidates += [permissive_license(link.get("{http://www.w3.org/1999/xlink}href") or link.get("href")) for node in licenses for link in node.findall(".//ext-link")]
            allowed={x for x in candidates if x}
            if len(allowed)!=1:continue
            license_url=allowed.pop()
        target=set(terms(objective))
        passages=[]
        for i,p in enumerate(root.findall(".//body//p"),1):
            text=" ".join("".join(p.itertext()).split())[:2000]
            score=len(set(terms(text)) & target)
            if score and len(text)>=40:
                passages.append({"page":1,"locator":"XML body paragraph "+str(i),"passage":text,"keyword_matches":score})
        passages.sort(key=lambda p:p["keyword_matches"],reverse=True)
        return {"source_url":"https://www.ebi.ac.uk/europepmc/webservices/rest/"+pmc+"/fullTextXML","name":paper["title"][:300],"doi":doi,"sha256":hashlib.sha256(data).hexdigest(),"passages":passages[:max_passages],"source":paper,"format":"Europe PMC XML",**({"license_url":license_url} if require_license else {})}
    return None

def balanced_evidence(evidence, limit=40):
    groups={}
    for passage in evidence:
        key=passage.get("doi") or passage["sha256"]
        groups.setdefault(key,[]).append(passage)
    selected=[]
    for rank in range(max(map(len,groups.values()),default=0)):
        for group in groups.values():
            if rank<len(group):
                selected.append(group[rank])
                if len(selected)>=limit:
                    return selected
    return selected

def autonomous(manuscript,objective,limit=10):
    papers=[]
    for e in discover(manuscript,objective,limit):
        yield e if e["stage"]!="complete" else event("discovery_complete",e["message"],count=e["count"])
        if e["stage"]=="paper":
            papers.append(e["paper"])
        if e["stage"]=="error":
            return
    evidence=[]
    with httpx.Client(timeout=20,follow_redirects=False) as client:
        for paper in papers:
            yield event("retrieve","Checking arXiv or Europe PMC open-access full text",doi=paper["doi"])
            try:
                doc=retrieve(paper,objective,client)
                if not doc:
                    yield event("warning","No matching supported open-access full text",doi=paper["doi"])
                    continue
                yield event("fulltext","Extracted full-text candidate passages",document=doc)
                for p in doc["passages"]:
                    evidence.append({"name":doc["name"],"sha256":doc["sha256"],"page":p["page"],"locator":p["locator"],"doi":doc["doi"],"authors":paper.get("authors",[]),"year":paper.get("year"),"passage":p["passage"],"source_url":doc["source_url"]})
            except Exception:
                yield event("warning","Full-text retrieval or parsing failed",doi=paper["doi"])
    if not evidence:
        yield event("complete","No accessible evidence; review generation abstained",count=0)
        return
    yield event("writing","Submitting extracted evidence to configured writer and auditor")
    try:
        from concurrent.futures import ThreadPoolExecutor
        from queue import Queue, Empty
        queue=Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(synthesize,objective,balanced_evidence(evidence),notify=lambda stage,message:queue.put(event(stage,message)),revise=True)
            while not future.done() or not queue.empty():
                try:
                    yield queue.get(timeout=0.5)
                except Empty:
                    pass
            result=future.result()
        yield event("review","Model audit completed",review=result)
    except ValueError as exc:
        yield event("warning",str(exc))
    except Exception:
        yield event("error","Review provider failed; retry after checking provider configuration")
        return
    yield event("complete","Research execution finished",count=len(evidence))
