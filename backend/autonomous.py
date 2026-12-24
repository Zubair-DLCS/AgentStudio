"""Fixed-host Europe PMC open-access retrieval; no arbitrary URL fetching."""
import httpx
from backend.research import discover,event,normalize_doi
from backend.evidence import extract_pdf
from backend.synthesis import synthesize
import re
from datetime import date
from io import BytesIO
from urllib.parse import urlsplit
from pypdf import PdfReader
from pypdf.errors import PdfReadError

LICENSE=re.compile(r"https?://creativecommons\.org/(?:licenses/by/4\.0|publicdomain/zero/1\.0)/?",re.I)

def permissive_license(value):
    return value.replace("http://","https://").rstrip("/")+"/" if isinstance(value,str) and LICENSE.fullmatch(value) else None

# Only publisher-controlled origins; no redirects, URL supplied by Crossref's
# exact DOI record, explicit current version-of-record license required.
PUBLISHER_PDF_HOSTS=frozenset(("iopscience.iop.org","link.springer.com","www.nature.com",
    "www.mdpi.com","www.frontiersin.org","journals.plos.org","dl.acm.org",
    "ieeexplore.ieee.org","onlinelibrary.wiley.com","www.sciencedirect.com",
    "academic.oup.com","www.tandfonline.com","www.cambridge.org","www.bmj.com"))

def publisher_pdf_url(value):
    if not isinstance(value,str) or len(value)>2000:return False
    try:
        u=urlsplit(value)
        return (u.scheme=="https" and u.hostname in PUBLISHER_PDF_HOSTS and
                not u.username and not u.password and u.port in (None,443) and
                not u.fragment and bool(u.path) and not any(ord(x)<32 for x in value))
    except ValueError:return False

def publisher_access(item,today=None):
    """Return only current VOR license and declared VOR PDF links.
    Unknown or conflicting current rights never become permission.
    """
    today=today or date.today()
    current=[]
    for l in item.get("license") or []:
        if not isinstance(l,dict) or l.get("content-version")!="vor":continue
        try:
            parts=l["start"]["date-parts"][0]
            start=date(*parts)
        except (KeyError,TypeError,ValueError,IndexError):
            return {}
        if start<=today:current.append((start,l.get("URL")))
    if not current:return {}
    last=max(x[0] for x in current)
    rights={permissive_license(v) for d,v in current if d==last}
    if len(rights)!=1 or None in rights:return {}
    links=list(dict.fromkeys(l["URL"] for l in item.get("link") or [] if isinstance(l,dict)
            and l.get("content-version")=="vor" and l.get("content-type","").lower()=="application/pdf"
            and publisher_pdf_url(l.get("URL"))))[:5]
    # DOI-derived routes on fixed publisher hosts are still subject to
    # explicit current registry permission and exact PDF identity validation.
    doi=normalize_doi(item.get("DOI") or "")
    if re.fullmatch(r"10\.1007/[a-z0-9._-]+",doi):
        links.append("https://link.springer.com/content/pdf/"+doi+".pdf")
    if re.fullmatch(r"10\.1038/[a-z0-9._-]+",doi):
        links.append("https://www.nature.com/articles/"+doi.split("/",1)[1]+".pdf")
    return {"publisher_vor_license":rights.pop(),"publisher_pdf_links":list(dict.fromkeys(links))[:5]}

def verified_pdf_identity(data,paper):
    """Verify exact DOI and normalized title in first-page text, not references."""
    if not data.startswith(b"%PDF-"):return False
    reader=PdfReader(BytesIO(data))
    if reader.is_encrypted or not 1<=len(reader.pages)<=200:return False
    first=(reader.pages[0].extract_text() or "")[:6000]
    # Restrict to front-page title/header; never infer identity from a link.
    compact=first.casefold()
    doi=paper["doi"].casefold()
    doi_found=re.search(r"(?<![0-9])"+re.escape(doi)+r"(?![a-z0-9._()/;:+-])",compact)
    def normalized(s):return "".join(re.findall(r"[^\W_]+",s.casefold()))
    title=normalized(paper["title"])
    return bool(doi_found and len(title)>=12 and title in normalized(first))

def retrieve_publisher(paper,objective,client,max_passages):
    license_url=permissive_license(paper.get("publisher_vor_license"))
    if not license_url:return None
    for url in paper.get("publisher_pdf_links",[])[:5]:
        if not publisher_pdf_url(url):continue
        try:
            with client.stream("GET",url,follow_redirects=False) as response:
                response.raise_for_status()
                data=bytearray()
                for chunk in response.iter_bytes():
                    if len(data)+len(chunk)>15_000_000:raise ValueError("PDF too large")
                    data.extend(chunk)
            raw=bytes(data)
            if not verified_pdf_identity(raw,paper):continue
            doc=extract_pdf(raw,objective)
            for p in doc["passages"]:p["locator"]="PDF page "+str(p["page"])
            return {**doc,"source_url":url,"name":paper["title"][:300],"doi":paper["doi"],
                    "source":paper,"format":"Publisher VOR PDF","license_url":license_url,
                    "passages":doc["passages"][:max_passages]}
        except (httpx.HTTPError,PdfReadError,ValueError,TypeError,KeyError):
            continue
    return None


def retrieve_pmc_or_arxiv(paper, objective, client, max_passages=8, *, require_license=False):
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
        if require_license:
            # NCBI BioC is a separately hosted OA full-text service. Its own
            # document identity and article-level rights must independently pass.
            from backend.bioc_access import retrieve_bioc
            try:
                doc=retrieve_bioc(pmc,paper,objective,client,max_passages)
                if doc:return doc
            except (httpx.HTTPError,ValueError,TypeError,KeyError):
                pass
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

def retrieve(paper, objective, client, max_passages=8, *, require_license=False):
    if require_license and paper.get("publisher_pdf_links"):
        # Try explicit publisher route first; fall back to exact PMC XML if unavailable.
        doc=retrieve_publisher(paper,objective,client,max_passages)
        if doc and doc["passages"]:return doc
    try:
        doc=retrieve_pmc_or_arxiv(paper,objective,client,max_passages,require_license=require_license)
        if doc:return doc
    except (httpx.HTTPError,PdfReadError,ValueError):
        if not require_license:raise
    if require_license and paper.get("metadata_response_sha256"):
        from backend.national_library_access import retrieve_library
        try:
            doc=retrieve_library(paper,objective,client,max_passages)
            if doc:return doc
        except (httpx.HTTPError,ValueError,TypeError,KeyError):pass
        from backend.licensed_locations import retrieve_locations
        try:return retrieve_locations(paper,objective,client,max_passages)
        except (httpx.HTTPError,ValueError,TypeError,KeyError):return None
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
