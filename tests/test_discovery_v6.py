import copy
import httpx
import pytest
from backend import discovery_v5 as v5, discovery_v6 as v6
from benchmarks.discovery_v5 import COHORT, plan, score
from benchmarks.discovery_source_aligned import source_plan
from test_discovery_v5 import clients,A,B,G
from test_slr import response


@pytest.mark.parametrize("review",list(COHORT))
def test_lane_diversity_and_bounded_budget(review):
    p=source_plan(review) if review!="Wolters_2018" else plan(review)
    for supplemental in (None,"OpenAlex","Semantic Scholar"):
        s=v6.Strategy(supplemental);ls=s.lanes(p)
        assert 3<=len(ls)<=12 and len(ls)*s.pages*v5.ROWS<=1200
        assert any(l["query"]==p["blocks"][0][0] for l in ls)
        assert len({(l["provider"],l["query"]) for l in ls})==len(ls)
        assert ls[:3]==v6.Strategy().lanes(p)[:3]
        if supplemental:assert any(l["provider"]==supplemental for l in ls)


def test_abstract_coverage_and_rank():
    s=v6.Strategy()
    blocks=[["mixed farming"],["value chain"]]
    x={"message":{"items":[{"abstract":"<jats:p>Farming systems that are mixed improve value chains.</jats:p>"}]}}
    f=s.features("Crossref title",x,0,"Agriculture",blocks)
    assert f=={"abstract_available":True,"title_coverage":0,"metadata_coverage":2}
    a={"doi":A,"titles":["Agriculture"],"origins":[dict(f,kind="search",provider="Crossref title",rank=8,page=0)]}
    b={"doi":B,"titles":["Farming"],"origins":[dict(kind="search",provider="Crossref title",rank=0,page=0,metadata_coverage=0,title_coverage=0)]}
    assert s.ranked({A:a,B:b},blocks)[0]["doi"]==A
    assert "abstract" in s.request({"provider":"Crossref title","query":"mixed farming"},[1900,2023],0,None)[1]["select"]


def test_external_schema_and_secret_isolation():
    s=v6.Strategy("OpenAlex")
    r=response({"meta":{"count":1},"results":[{"doi":"https://doi.org/"+A,"title":"Paper","abstract_inverted_index":{"word":[0]}}]})
    assert s.parse("OpenAlex",r)[0]==[(A,"Paper")]
    url,params=s.request({"provider":"OpenAlex","query":"mixed farming"},[1900,2023],0,None)
    class Stub:
        def get(self,url,**kwargs):
            assert kwargs["params"]["api_key"]=="dummy"
            return r
    v6.KeyedClient(Stub(),"OpenAlex","dummy").get(url,params=params)
    assert "api_key" not in params
    with pytest.raises(ValueError):v6.KeyedClient(Stub(),"OpenAlex","dummy").get("https://evil.example",params=params)
    assert v6.Strategy("Semantic Scholar").parse("Semantic Scholar",response({"total":1,"data":[{"externalIds":{"DOI":A},"title":"Paper"}]}))[0]==[(A,"Paper")]


def test_v6_end_to_end_preserves_verification_and_provenance():
    p=copy.deepcopy(plan("Sanchez-Acedo_2023"));p["blocked_graph_dois"]=[A]
    report=v5.discover(p,clients(),strategy=v6.Strategy())
    assert report["execution_complete"] and report["engine_version"]=="6.0"
    assert report["budget"]["nominal_search_rows"]<=1200 and not report["review_ready"]
    assert len(report["initial_verified_attempts"])==60
    assert A not in report["graph_seeds"]
    assert G in report["graph_new_dois"]
    assert all("metadata_coverage" in o for r in report["records"] for o in r["origins"] if o["kind"]=="search")
    assert score(report,{"dois":[]},{A:1,G:1,B:0})["retained"]["recovered"]==2


def test_no_key_configuration_is_explicit(monkeypatch):
    monkeypatch.delenv("OPENALEX_API_KEY",raising=False)
    monkeypatch.delenv("SEMANTIC_SCHOLAR_API_KEY",raising=False)
    from unittest.mock import patch
    with patch("backend.discovery_v6.httpx.Client"), patch("backend.discovery_v5.discover",return_value={"engine_version":"6.0"}) as run:
        r,_=v6.live(plan("Low_2023"))
    assert r["supplemental_index"]=={"provider":None,"status":"not_configured"}
    assert run.call_args.kwargs["strategy"].external is None


def test_stream_endpoint_requires_consent_and_shares_gate():
    from backend.main import app
    from fastapi.testclient import TestClient
    from unittest.mock import patch
    c=TestClient(app);p=plan("Low_2023")
    assert c.post("/research/protocol/discovery-v6",json={"plan":p,"allow_external":False}).status_code==400
    with patch("backend.discovery_v6.live",return_value=({"review_ready":False},None)):
        r=c.post("/research/protocol/discovery-v6",json={"plan":p,"allow_external":True})
        assert r.status_code==200 and '"stage": "result"' in r.text
