import httpx
from backend.research import discover

def test_discovery():
    item = {"DOI":"10.1234/example","title":["Example"],"author":[{"family":"Smith"}],"published":{"date-parts":[[2025]]}}
    def handler(request):
        if request.url.path == "/works":
            return httpx.Response(200,json={"message":{"items":[item,item,{"DOI":"10.1234/missing"}]}})
        if request.url.path.endswith("missing"):
            return httpx.Response(404)
        return httpx.Response(200,json={"message":item})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        events=list(discover("Manuscript","RF jamming",client=client))
    papers=[e["paper"] for e in events if e["stage"]=="paper"]
    assert len(papers)==1
    assert papers[0]["evidence_level"]=="metadata_only"
    assert any(e["stage"]=="warning" for e in events)
    assert events[-1]["count"]==1

def test_search_failure():
    with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(503))) as client:
        events=list(discover("","RF jamming",client=client))
    assert events[-1]["stage"]=="error"
    assert not any(e["stage"]=="paper" for e in events)

def test_doi_url_and_datacite_registry():
    from backend.research import normalize_doi
    doi = "10.48550/arxiv.1706.03762"
    assert normalize_doi("https://doi.org/10.48550/arXiv.1706.03762") == doi
    def handler(request):
        assert request.url.host == "api.datacite.org"
        return httpx.Response(200, json={"data":{"attributes":{
            "doi":doi,"titles":[{"title":"Attention Is All You Need"}],
            "creators":[{"name":"Vaswani, Ashish"}],"publicationYear":2017}}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        events=list(discover("", "https://doi.org/"+doi, client=client))
    assert events[-1]["count"] == 1
    assert next(e["paper"] for e in events if e["stage"]=="paper")["source"] == "DataCite"

def test_doi_mismatch_fails_closed():
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200,json={"message":{"DOI":"10.1234/different","title":["Wrong"]}}))) as client:
        events=list(discover("", "10.1234/requested", client=client))
    assert events[-1]["stage"] == "error"
    assert not any(e["stage"] == "paper" for e in events)
