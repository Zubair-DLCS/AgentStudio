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
