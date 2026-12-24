from io import BytesIO
import httpx
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
from backend.licensed_locations import location_candidates,retrieve_locations,CC_BY
from backend.slr import collected_evidence

DOI="10.1234/licensed"
TITLE="A controlled environmental study"
URL="https://repository.tudelft.nl/example.pdf"

def pdf(rights):
    w=PdfWriter();p=w.add_blank_page(width=600,height=800)
    f=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
    p[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):w._add_object(f)})})
    s=DecodedStreamObject();s.set_data(f"BT /F1 10 Tf 20 750 Td ({TITLE}) Tj 0 -20 Td ({DOI}) Tj 0 -20 Td ({rights}) Tj 0 -20 Td (The controlled environmental study analyzed energy demand from observations.) Tj ET".encode())
    p[NameObject("/Contents")]=w._add_object(s)
    b=BytesIO();w.write(b);return b.getvalue()

def test_location_rights_version_and_identity():
    loc={"is_oa":True,"license":"cc-by","version":"acceptedVersion","pdf_url":URL}
    data={"doi":"https://doi.org/"+DOI,"locations":[loc,dict(loc,license="other-oa"),dict(loc,pdf_url="https://evil.example/pdf")]}
    assert len(location_candidates(data,DOI))==1
    assert location_candidates(data,"10.1234/wrong")==[]
    paper={"doi":DOI,"title":TITLE}
    def run(rights):
        def handler(req):
            if req.url.host=="api.openalex.org":return httpx.Response(200,json=data)
            assert req.url.host=="repository.tudelft.nl"
            return httpx.Response(200,content=pdf(rights))
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            return retrieve_locations(paper,"environmental energy demand",c,5)
    good=run("This article is licensed under Creative Commons Attribution 4.0 International.")
    assert good["license_url"]==CC_BY and good["location_proof"]["version"]=="acceptedVersion"
    assert collected_evidence(good,paper,5)
    assert run("This article is openly readable but no reuse terms were provided.") is None
    assert run("This article is licensed under Creative Commons Attribution 3.0.") is None
