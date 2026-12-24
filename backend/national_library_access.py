"""German National Library exact-DOI preservation-copy route.

MARC catalogue access flags establish availability, not reuse rights.
Require an independent VOR license, exact DOI/title in the PDF, and
article-level CC BY 4.0 notice before extracting candidate passages.
"""
import hashlib
import re
from io import BytesIO
from urllib.parse import urlsplit
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
from pypdf import PdfReader
from backend.research import normalize_doi
from backend.evidence import extract_pdf

CATALOGUE = "https://services.dnb.de/sru/dnb"
MARC = "{http://www.loc.gov/MARC21/slim}"
SRU = "{http://www.loc.gov/zing/srw/}"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
DOI = re.compile(r"10\.[0-9]{4,9}/[a-z0-9.()_/:;+%-]{1,180}", re.I)
PATH = re.compile(r"/[0-9]{6,15}[0-9Xx]/34")

def archive_url(url):
    if not isinstance(url,str):return False
    try:
        u=urlsplit(url)
        return (u.scheme=="https" and u.netloc=="d-nb.info" and not u.query
                and not u.fragment and PATH.fullmatch(u.path) is not None)
    except ValueError:return False

def catalogue_candidates(raw,doi):
    if len(raw)>2_000_000:return []
    try:root=fromstring(raw)
    except (ParseError,DefusedXmlException):return []
    if root.tag!=SRU+"searchRetrieveResponse":return []
    out=[]
    for record in root.findall("./"+SRU+"records/"+SRU+"record/"+SRU+"recordData/"+MARC+"record"):
        def sub(field,code):return [s.text or "" for s in field.findall(MARC+"subfield") if s.get("code")==code]
        def fields(tag):return [f for f in record.findall(MARC+"datafield") if f.get("tag")==tag]
        ids={normalize_doi(v) for f in fields("024") if sub(f,"2")==["doi"] for v in sub(f,"a")}
        if ids!={doi}:continue
        if not any("http://purl.org/coar/access_right/c_abf2" in sub(f,"u") or
                   "https://purl.org/coar/access_right/c_abf2" in sub(f,"u") for f in fields("506")):continue
        controls=[f.text for f in record.findall(MARC+"controlfield") if f.get("tag")=="001"]
        if len(controls)!=1:continue
        for f in fields("856"):
            if "Langzeitarchivierung Nationalbibliothek" not in sub(f,"x"):continue
            for u in sub(f,"u"):
                if archive_url(u) and urlsplit(u).path=="/"+controls[0]+"/34":out.append(u)
    return list(dict.fromkeys(out))[:3]

def article_license(raw):
    reader=PdfReader(BytesIO(raw))
    if reader.is_encrypted or not 1<=len(reader.pages)<=200:return False
    # In Springer VORs the article-level notice may be near the end, not the
    # front page. Do not accept merely a mention of a license in references.
    for page in reader.pages:
        t=" ".join((page.extract_text() or "").casefold().split())
        t=t.replace("ﬁ","fi").replace("ﬂ","fl")
        if re.search(r"open access\s+this article is licensed under a creative commons attribution 4\.0 international license\b",t):
            return True
    return False

def retrieve_library(paper,objective,client,max_passages):
    from backend.autonomous import permissive_license,verified_pdf_identity
    from pypdf.errors import PdfReadError
    import httpx
    doi=paper["doi"]
    if not DOI.fullmatch(doi) or permissive_license(paper.get("publisher_vor_license"))!=LICENSE:return None
    r=client.get(CATALOGUE,params={"version":"1.1","operation":"searchRetrieve","recordSchema":"MARC21-xml",
                            "maximumRecords":5,"query":'"'+doi+'"'},follow_redirects=False)
    r.raise_for_status()
    for url in catalogue_candidates(r.content,doi):
        try:
            with client.stream("GET",url,follow_redirects=False) as response:
                response.raise_for_status();data=bytearray()
                for chunk in response.iter_bytes():
                    if len(data)+len(chunk)>15_000_000:raise ValueError("PDF too large")
                    data.extend(chunk)
            raw=bytes(data)
            if not verified_pdf_identity(raw,paper) or not article_license(raw):continue
            doc=extract_pdf(raw,objective)
            if not doc["passages"]:continue
            for p in doc["passages"]:p["locator"]="PDF page "+str(p["page"])
            return {**doc,"source_url":url,"name":paper["title"][:300],"doi":doi,"source":paper,
                    "format":"National library VOR PDF","license_url":LICENSE,
                    "location_proof":{"provider":"German National Library","doi":doi,"url":url,
                       "version":"publishedVersion","license":"cc-by","metadata_response_sha256":hashlib.sha256(r.content).hexdigest()},
                    "passages":doc["passages"][:max_passages]}
        except (httpx.HTTPError,PdfReadError,ValueError,TypeError,KeyError):continue
    return None
