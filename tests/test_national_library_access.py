from io import BytesIO
import httpx
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from backend.national_library_access import catalogue_candidates,retrieve_library,CATALOGUE,LICENSE,archive_url
from backend.slr import collected_evidence

DOI="10.1234/example"
TITLE="Controlled alpha experiment"
URL="https://d-nb.info/1234567890/34"
PAPER={"doi":DOI,"title":TITLE,"publisher_vor_license":LICENSE}
XML=b'''<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
<records><record><recordData><record xmlns="http://www.loc.gov/MARC21/slim">
<controlfield tag="001">1234567890</controlfield>
<datafield tag="024"><subfield code="a">10.1234/example</subfield><subfield code="2">doi</subfield></datafield>
<datafield tag="506"><subfield code="u">http://purl.org/coar/access_right/c_abf2</subfield></datafield>
<datafield tag="856"><subfield code="u">https://d-nb.info/1234567890/34</subfield><subfield code="x">Langzeitarchivierung Nationalbibliothek</subfield></datafield>
</record></recordData></record></records></searchRetrieveResponse>'''

def pdf(doi=DOI,license=True):
    w=PdfWriter()
    for lines in ([TITLE,doi,"The controlled alpha experiment measured an independent reproducible outcome."],
                  ["Open Access This article is licensed under a Creative Commons Attribution 4.0 International License." if license else "All rights reserved."]):
        p=w.add_blank_page(width=600,height=800)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        p[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):w._add_object(font)})})
        st=DecodedStreamObject();st.set_data(("BT /F1 12 Tf 50 750 Td "+" 0 -20 Td ".join("("+v+") Tj" for v in lines)+" ET").encode());p[NameObject("/Contents")]=w._add_object(st)
    b=BytesIO();w.write(b);return b.getvalue()

def test_catalogue_requires_exact_doi_open_access_archive_id_and_host():
    assert catalogue_candidates(XML,DOI)==[URL]
    for x in (XML.replace(b"10.1234/example",b"10.1234/wrong"),XML.replace(b"c_abf2",b"closed"),XML.replace(b"1234567890/34",b"1234567891/34"),XML.replace(b"d-nb.info",b"d-nb.info.evil.test")):
        assert catalogue_candidates(x,DOI)==[]
    assert not archive_url("https://d-nb.info/1234567890/34?x=1")

def test_actual_route_provenance_and_end_page_license():
    def run(raw,paper=PAPER):
        def handler(req):
            if req.url.host=="services.dnb.de":
                assert req.url.params["query"]=='"'+DOI+'"'
                return httpx.Response(200,content=XML)
            assert str(req.url)==URL
            return httpx.Response(200,content=raw)
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:return retrieve_library(paper,"controlled alpha experiment",c,5)
    d=run(pdf())
    assert d["format"]=="National library VOR PDF" and len(collected_evidence(d,PAPER,5))>=1
    assert run(pdf(doi="10.1234/wrong")) is None
    assert run(pdf(license=False)) is None
    assert run(pdf(),dict(PAPER,publisher_vor_license="https://example.org/")) is None
