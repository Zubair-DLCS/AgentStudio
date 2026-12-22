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
