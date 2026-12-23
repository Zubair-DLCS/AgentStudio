import copy
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from backend import discovery_v5 as v5
from backend.slr import canonical, sha
from backend.main import app
from benchmarks.discovery_v5 import COHORT, plan, score, checked_labels
from benchmarks.published_review_discovery import REVIEWS
from benchmarks.phase5_holdout import COHORT as P5
from benchmarks.phase6_discovery import COHORT as P6
from benchmarks.final_scientific_validation import COHORT as FINAL
from benchmarks.phase7_holdout import COHORT as P7
from test_slr import response, crossref

A="10.1234/one"
B="10.1234/two"
G="10.1234/graph"

class Client:
    def __init__(self,provider,fail=False,repeat=False):
        self.provider,self.fail,self.repeat=provider,fail,repeat
        self.calls=[]
    def get(self,url,**kwargs):
        self.calls.append((url,kwargs))
        if "params" in kwargs:
            p=kwargs["params"]
            if self.fail:return response({},url,429)
            page=(p.get("offset",p.get("f",0))//50 if self.provider!="Europe PMC" else
                  (0 if p["cursorMark"]=="*" else int(p["cursorMark"])))
            if self.repeat:page=0
            ids=[A]+[f"10.1234/{self.provider.replace(' ','-').lower()}-{page}-{i}" for i in range(49)]
            title="Virtual reality journalism"
            if self.provider=="Crossref":
                return response({"message":{"total-results":150,"items":[{"DOI":d,"title":[title]} for d in ids]}},url)
            if self.provider=="DBLP":
                return response({"result":{"hits":{"@total":"150","hit":[{"info":{"doi":d,"title":title}} for d in ids]}}},url)
            return response({"hitCount":150,"nextCursorMark":str(page+1),
                             "resultList":{"result":[{"doi":d,"title":title} for d in ids]}},url)
        d=url.split("/works/",1)[1]
        return response({"message":crossref(d,"Virtual reality journalism",reference=[{"DOI":G},{"DOI":G},{"DOI":d}])},url)

def clients(**kw):
    return {p:Client(p,**kw) for p in ("Crossref","Europe PMC","DBLP")}

@pytest.mark.parametrize("review",list(COHORT))
def test_frozen_plan_is_disjoint_and_valid(review):
    assert not set(COHORT)&(set(REVIEWS)|set(P5)|set(P6)|set(FINAL)|set(P7))
    p=plan(review); ls=v5.lanes(p)
    assert 3<=len(ls)<=8 and len({(l["provider"],l["query"]) for l in ls})==len(ls)
    assert p["blocked_graph_dois"]==[COHORT[review]["review_doi"]]
    assert p["eligibility"]["seed_dois"]==[] and p["eligibility"]["queries"]==[]
    assert ls[1]["provider"]==("DBLP" if p["domain"]=="computing" else "Europe PMC")

def test_query_injection_and_hidden_seed_rejected():
    p=plan("Low_2023")
    p=copy.deepcopy(p);p["blocks"][0][0]='x") OR *:*'
    with pytest.raises(ValueError):v5.checked_plan(p)
    p=copy.deepcopy(plan("Low_2023"));p["eligibility"]["seed_dois"]=[A]
    with pytest.raises(ValueError):v5.checked_plan(p)

def test_interleaving_distinct_registry_fusion_and_graph():
    p=copy.deepcopy(plan("Sanchez-Acedo_2023"))
    p["blocked_graph_dois"]=[A]
    r=v5.discover(p,clients())
    assert r["execution_complete"] and not r["review_ready"]
    assert r["plan_sha256"]==sha(canonical(p))
    assert [s["lane"] for s in r["searches"][:3]]==[0,1,2]
    assert all(s["page"]==0 for s in r["searches"][:3])
    assert sum(s["requested"] for s in r["searches"][:3])==150
    assert len(r["initial_verified_attempts"])==v5.VERIFY_LIMIT
    assert A not in r["graph_seeds"] and len(r["graph_seeds"])<=v5.GRAPH_SEEDS
    assert G in r["graph_new_dois"] and len(r["graph_new_dois"])==1
    assert len({x["doi"] for x in r["records"]})==len(r["records"])
    row=next(x for x in r["records"] if x["doi"]==G)
    assert row["status"]=="retrieval_deferred" and len(row["origins"])==len(r["graph_seeds"])
    assert v5.followup(r,[G])["seed_dois"]==[G]
    unverified=next(x["doi"] for x in r["records"] if x["status"]=="unverified_candidate")
    with pytest.raises(ValueError):v5.followup(r,[unverified])
    m=score(r,{"dois":[A]}, {A:1,G:1,B:0})
    assert m["baseline_150"]["recovered"]==1
    assert m["redesign_with_graph"]["recovered"]==2
    assert m["graph_only"]["recovered"]==1
    assert m["redesign_with_graph"]["unknown"]>0

def test_repeated_pages_and_provider_failure_are_not_complete():
    p=plan("Wolters_2018")
    c=clients();c["Europe PMC"]=Client("Europe PMC",fail=True)
    c["Crossref"]=Client("Crossref",repeat=True)
    r=v5.discover(p,c)
    assert not r["execution_complete"]
    assert any(x.get("http_status")==429 for x in r["searches"])
    assert any(x.get("error_type")=="ValueError" for x in r["searches"])

def test_bad_reference_source_and_metadata_not_accepted():
    class Wrong:
        def get(self,url,**kwargs):return response({"message":crossref(B,"Wrong",reference=[{"DOI":G}])},url)
    with pytest.raises(ValueError):v5.references(A,Wrong())
    with patch("backend.discovery_v5.verify",return_value={"status":"metadata_unavailable"}):
        r=v5.discover(plan("Low_2023"),clients())
    assert r["metadata_unavailable"]==v5.VERIFY_LIMIT and not r["execution_complete"]
    assert not r["graph_seeds"]

def test_api_consent_and_stream():
    c=TestClient(app)
    p=plan("Low_2023")
    assert c.post("/research/protocol/discovery-v5",json={"plan":p,"allow_external":False}).status_code==400
    with patch("backend.discovery_v5.run_live",return_value={"review_ready":False}) as run:
        r=c.post("/research/protocol/discovery-v5",json={"plan":p,"allow_external":True})
    assert r.status_code==200 and '"stage": "result"' in r.text
    run.assert_called_once()
