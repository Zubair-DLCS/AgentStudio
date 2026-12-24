import httpx
from backend.autonomous import retrieve

def test_retrieve():
    def handler(request):
        assert request.url.host=="www.ebi.ac.uk"
        if request.url.path.endswith("/search"):
            return httpx.Response(200,json={"resultList":{"result":[{"doi":"10.1234/test","pmcid":"PMC123","isOpenAccess":"Y"}]}})
        return httpx.Response(200,content=b"<article><front><article-meta><article-id pub-id-type=\"doi\">10.1234/test</article-id><article-id pub-id-type=\"pmc\">123</article-id></article-meta></front><body><p>RF jamming detection was evaluated using a controlled experimental dataset.</p></body></article>")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=retrieve({"doi":"10.1234/test","title":"Test"},"RF jamming detection",client)
    assert result["passages"][0]["locator"]=="XML body paragraph 1"
    assert result["doi"]=="10.1234/test"
    assert len(result["sha256"])==64


def test_reject_wrong_article_even_when_reference_has_requested_doi():
    def handler(req):
        if req.url.path.endswith("/search"):
            return httpx.Response(200,json={"resultList":{"result":[{"doi":"10.1234/test","pmcid":"PMC123","isOpenAccess":"Y"}]}})
        return httpx.Response(200,content=b'<article><front><article-meta><article-id pub-id-type="doi">10.1234/wrong</article-id></article-meta></front><body><p>Relevant RF jamming detection paragraph but wrong article identity.</p></body><back><ref-list><pub-id pub-id-type="doi">10.1234/test</pub-id></ref-list></back></article>')
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert retrieve({"doi":"10.1234/test","title":"Test"},"RF jamming detection",client) is None


def test_publisher_vor_pdf_requires_current_license_and_exact_front_page_identity():
    from datetime import date
    from io import BytesIO
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    from backend.autonomous import publisher_access, publisher_pdf_url, retrieve
    from backend.slr import collected_evidence, sha
    doi="10.1234/example"
    title="Controlled alpha experiment"
    url="https://link.springer.com/content/pdf/10.1234/example.pdf"
    item={"license":[{"content-version":"vor","URL":"https://creativecommons.org/licenses/by/4.0/",
                       "start":{"date-parts":[[2020,1,1]]}}],
          "link":[{"URL":url,"content-version":"vor","content-type":"application/pdf"}]}
    access=publisher_access(item,today=date(2026,12,24))
    assert access["publisher_pdf_links"]==[url]
    assert publisher_access(dict(item,license=[dict(item["license"][0],**{"content-version":"am"})]))=={}
    assert publisher_access(dict(item,license=item["license"]+[dict(item["license"][0],URL="https://example.org/no")]))=={}
    assert not publisher_pdf_url("https://link.springer.com.evil.example/file")
    assert not publisher_pdf_url("https://link.springer.com@evil.example/file")
    def pdf(identifier):
        w=PdfWriter();page=w.add_blank_page(width=600,height=800)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):w._add_object(font)})})
        stream=DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 50 750 Td ({title}) Tj 0 -20 Td ({identifier}) Tj 0 -20 Td (The controlled alpha experiment measured a reproducible outcome in an independent dataset.) Tj ET".encode())
        page[NameObject("/Contents")]=w._add_object(stream)
        b=BytesIO();w.write(b);return b.getvalue()
    good=pdf(doi);bad=pdf("10.1234/unrelated")
    paper={"doi":doi,"title":title,**access}
    def run(raw):
        def handler(req):
            if req.url.host=="link.springer.com":return httpx.Response(200,content=raw)
            assert req.url.host=="www.ebi.ac.uk"
            return httpx.Response(200,json={"resultList":{"result":[]}})
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            return retrieve(paper,"controlled alpha experiment",c,require_license=True)
    result=run(good)
    assert result["format"]=="Publisher VOR PDF" and result["sha256"]==sha(good)
    assert collected_evidence(result,paper,8)[0]["passage_sha256"]
    assert run(bad) is None
