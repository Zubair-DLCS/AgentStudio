from unittest.mock import patch
from benchmarks.phase7_retrieval import discover, score
from benchmarks.published_review_discovery import REVIEWS, protocol
from test_slr import response

class Client:
    def __init__(self, fail=False): self.calls=[]; self.fail=fail
    def get(self,url,**kwargs):
        p=kwargs["params"]; self.calls.append(p)
        title="query.title" in p
        if self.fail and title:
            return response({},url,429)
        prefix="title" if title else "bib"
        return response({"message":{"items":[{"DOI":f"10.1234/{prefix}{i}"} for i in range(50)],
                                    "total-results":50}},url)

def test_paired_budget_query_field_and_exact_verification():
    plan=protocol(REVIEWS["Abgaz_2023"],"expanded")
    c=Client()
    with patch("benchmarks.phase7_retrieval.verify",return_value={"metadata":{},"status":"retrieval_deferred"}) as v:
        r=discover(plan,c)
    assert r["execution_complete"]
    assert len(r["records"])==100 and v.call_count==100
    for a,b in zip(c.calls[:3],c.calls[3:]):
        assert a["query.bibliographic"]==b["query.title"]
        assert a["rows"]==b["rows"]==50 and a["filter"]==b["filter"]
    m=score(r,{"10.1234/title0":1,"10.1234/bib0":0})
    assert m["title"]["discovered_recall"]==1
    assert m["bibliographic"]["discovered_recall"]==0
    assert m["title"]["actual_rows"]==m["bibliographic"]["actual_rows"]==150
    assert m["title"]["unknown"]==49

def test_incomplete_arm_not_silently_passed():
    c=Client(fail=True)
    with patch("benchmarks.phase7_retrieval.verify",return_value={"status":"metadata_unavailable"}):
        r=discover(protocol(REVIEWS["Abgaz_2023"],"expanded"),c)
    assert not r["execution_complete"]
    m=score(r,{"10.1234/title0":1,"10.1234/bib0":0})
    assert m["bibliographic"]["search_complete"] and not m["title"]["search_complete"]
