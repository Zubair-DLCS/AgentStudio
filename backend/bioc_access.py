"""Strict licensed NCBI BioC fallback for exact Europe PMC identifiers."""
import hashlib
import re
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
from backend.research import normalize_doi,terms

BASE='https://www.ncbi.nlm.nih.gov/research/bionlp/RESTful/pmcoa.cgi/BioC_xml/'
LICENSE='https://creativecommons.org/licenses/by/4.0/'

def parse_bioc(data,pmc,paper,objective,max_passages):
    if len(data)>5_000_000:return None
    try:root=fromstring(data)
    except (ParseError,DefusedXmlException):return None
    docs=root.findall('./document')
    if root.tag!='collection' or len(docs)!=1:return None
    doc=docs[0]
    if doc.findtext('id')!=pmc:return None
    front=[p for p in doc.findall('./passage') if p.findtext('infon[@key="section_type"]')=='TITLE' and p.findtext('infon[@key="type"]')=='front']
    if len(front)!=1:return None
    p=front[0]
    def norm(s):return ''.join(re.findall(r'[^\W_]+',(s or '').casefold()))
    if normalize_doi(p.findtext('infon[@key="article-id_doi"]') or '')!=paper['doi'] or p.findtext('infon[@key="article-id_pmc"]')!=pmc:return None
    if len(norm(paper['title']))<12 or norm(p.findtext('text'))!=norm(paper['title']):return None
    rights=p.findtext('infon[@key="license"]') or ''
    if doc.findtext('infon[@key="license"]')!='CC BY' or not re.search(r'this article is licensed under a creative commons attribution 4\.0 international license',rights,re.I) or not re.search(r'https?://creativecommons\.org/licenses/by/4\.0/',rights,re.I):return None
    selected=[];target=set(terms(objective))
    for i,p in enumerate(doc.findall('./passage'),1):
        if p.findtext('infon[@key="section_type"]') not in ('INTRO','METHODS','RESULTS','DISCUSS','CONCL','CONCLUSION') or p.findtext('infon[@key="type"]')!='paragraph':continue
        passage=' '.join((p.findtext('text') or '').split())[:2000]; score=len(set(terms(passage)) & target)
        if len(passage)>=40 and score:selected.append({'page':1,'locator':f'BioC body passage {i}','passage':passage,'keyword_matches':score})
    selected.sort(key=lambda p:p['keyword_matches'],reverse=True)
    if not selected:return None
    return {'source_url':BASE+pmc+'/unicode','name':paper['title'][:300],'doi':paper['doi'],'sha256':hashlib.sha256(data).hexdigest(),'passages':selected[:max_passages],'source':paper,'format':'NCBI BioC XML','license_url':LICENSE}

def retrieve_bioc(pmc,paper,objective,client,max_passages):
    if not re.fullmatch(r'PMC[0-9]+',pmc):return None
    with client.stream('GET',BASE+pmc+'/unicode',follow_redirects=False) as response:
        response.raise_for_status(); data=bytearray()
        for chunk in response.iter_bytes():
            if len(data)+len(chunk)>5_000_000:raise ValueError('Full text too large')
            data.extend(chunk)
    return parse_bioc(bytes(data),pmc,paper,objective,max_passages)
