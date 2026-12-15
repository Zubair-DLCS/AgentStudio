import httpx
from backend.autonomous import retrieve

def test_retrieve():
    def handler(request):
        assert request.url.host=="www.ebi.ac.uk"
        if request.url.path.endswith("/search"):
            return httpx.Response(200,json={"resultList":{"result":[{"doi":"10.1234/test","pmcid":"PMC123"}]}})
        return httpx.Response(200,content=b"<article><body><p>RF jamming detection was evaluated using a controlled experimental dataset.</p></body></article>")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=retrieve({"doi":"10.1234/test","title":"Test"},"RF jamming detection",client)
    assert result["passages"][0]["locator"]=="XML body paragraph 1"
    assert result["doi"]=="10.1234/test"
    assert len(result["sha256"])==64
