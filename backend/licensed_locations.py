"""Exact DOI, source-version aware OpenAlex location retrieval.
No blanket OA flag confers permission; only supported explicit rights.
"""
import hashlib
import re
from urllib.parse import quote,urlsplit
import httpx
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from io import BytesIO
from backend.research import normalize_doi
from backend.evidence import extract_pdf

REPOSITORIES=frozenset({
    "arxiv.org","zenodo.org","hal.science","inria.hal.science","archive.org",
    "repository.tudelft.nl","pure.tue.nl","research.tue.nl","ir.cwi.nl",
    "research-repository.griffith.edu.au","eprints.qut.edu.au","eprints.soton.ac.uk",
    "eprints.whiterose.ac.uk","www.repository.cam.ac.uk","ora.ox.ac.uk",
    "researchonline.lshtm.ac.uk","dspace.mit.edu","www.scielo.br",
    "pmc.ncbi.nlm.nih.gov","europepmc.org","core.ac.uk","www.osti.gov",
    "figshare.com","osf.io","scholarworks.umass.edu","research-repository.uwa.edu.au",
    "researchportal.bath.ac.uk","research.manchester.ac.uk","pure.au.dk","centaur.reading.ac.uk","d-nb.info",
    "findresearcher.sdu.dk","ris.utwente.nl","repository.lboro.ac.uk",
    "eprints.nottingham.ac.uk","research.ed.ac.uk","discovery.ucl.ac.uk",
    "repository.upenn.edu","openaccess.city.ac.uk","edoc.hu-berlin.de"})
CC_BY="https://creativecommons.org/licenses/by/4.0/"
CC0="https://creativecommons.org/publicdomain/zero/1.0/"

def safe_location(url):
    from backend.autonomous import publisher_pdf_url
    if publisher_pdf_url(url):return True
    if not isinstance(url,str) or len(url)>2000:return False
    try:
        u=urlsplit(url)
        return (u.scheme=="https" and u.hostname in REPOSITORIES and not u.username and not u.password
                and u.port in (None,443) and not u.fragment and bool(u.path)
                and not any(ord(x)<32 for x in url))
    except ValueError:return False

def location_candidates(record,doi):
    if normalize_doi(record.get("doi") or "")!=doi:return []
    out=[]
    for loc in record.get("locations") or []:
        if not isinstance(loc,dict) or loc.get("is_oa") is not True:continue
        license=loc.get("license");version=loc.get("version");url=loc.get("pdf_url")
        if version not in ("publishedVersion","acceptedVersion","submittedVersion"):continue
        if license not in ("cc-by","cc0"):continue
        if not safe_location(url):continue
        out.append({"url":url,"license":license,"version":version})
    return list({x["url"]:x for x in out}.values())[:5]

def explicit_pdf_license(data,license):
    """OA service's normalized license does not establish CC version.
    Require the first-page article's own explicit version/attribution notice.
    """
    reader=PdfReader(BytesIO(data))
    if reader.is_encrypted or not 1<=len(reader.pages)<=200:return None
    first=" ".join((reader.pages[0].extract_text() or "").casefold().split())
    # Require a rights statement surrounding the exact license, not a reference.
    if license=="cc-by":
        pattern=r"(?:this (?:article|work|paper)|licensed under|distributed under|open access article).{0,220}(?:creative commons attribution(?: \(cc by\))? 4\.0|creativecommons\.org/licenses/by/4\.0)"
        return CC_BY if re.search(pattern,first) else None
    if license=="cc0":
        pattern=r"(?:this (?:article|work|paper)|dedicated to|released under).{0,220}(?:cc0 1\.0|creativecommons\.org/publicdomain/zero/1\.0)"
        return CC0 if re.search(pattern,first) else None
    return None

def retrieve_locations(paper,objective,client,max_passages):
    from backend.autonomous import verified_pdf_identity
    doi=paper["doi"]
    r=client.get("https://api.openalex.org/works/https://doi.org/"+quote(doi,safe="/"),
                 params={"select":"doi,locations"},follow_redirects=False)
    r.raise_for_status()
    candidates=location_candidates(r.json(),doi)
    for loc in candidates:
        try:
            with client.stream("GET",loc["url"],follow_redirects=False) as response:
                response.raise_for_status()
                data=bytearray()
                for chunk in response.iter_bytes():
                    if len(data)+len(chunk)>15_000_000:raise ValueError("PDF too large")
                    data.extend(chunk)
            raw=bytes(data)
            if not verified_pdf_identity(raw,paper):continue
            license_url=explicit_pdf_license(raw,loc["license"])
            # The exact registry's explicit VOR rights also apply to a
            # matching publishedVersion, never to a submitted manuscript.
            if not license_url and loc["version"]=="publishedVersion":
                from backend.autonomous import permissive_license
                vor=permissive_license(paper.get("publisher_vor_license"))
                if vor=={"cc-by":CC_BY,"cc0":CC0}.get(loc["license"]):license_url=vor
            if not license_url:continue
            doc=extract_pdf(raw,objective)
            for p in doc["passages"]:p["locator"]="PDF page "+str(p["page"])
            if not doc["passages"]:continue
            return {**doc,"source_url":loc["url"],"name":paper["title"][:300],"doi":doi,
                    "source":paper,"format":"Licensed repository PDF","license_url":license_url,
                    "location_proof":{"provider":"OpenAlex","doi":doi,"url":loc["url"],
                                      "license":loc["license"],"version":loc["version"],
                                      "metadata_response_sha256":hashlib.sha256(r.content).hexdigest()},
                    "passages":doc["passages"][:max_passages]}
        except (httpx.HTTPError,PdfReadError,ValueError,TypeError,KeyError):
            continue
    return None
