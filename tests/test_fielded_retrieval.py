"""Synthetic regression tests for the opt-in v4 protocol, not live recall."""
import copy
import pytest

from backend.slr import FIELDED_VERSION, FUSION_VERSION, canonical, run, sha, validate_protocol
from test_slr import Client, MATCH, MISSING, P, response
from test_phase5 import FusionClient

def plan():
    p = copy.deepcopy(P)
    p.update(protocol=FIELDED_VERSION, seed_dois=[], queries=[
        {"database":"Crossref","query":"transformer","rows":50,"search_field":"bibliographic"},
        {"database":"Crossref","query":"transformer","rows":50,"search_field":"title"},
        {"database":"Europe PMC","query":"TITLE_ABS:transformer","rows":50}])
    return p

def test_fields_and_budget_preregistered():
    p = plan()
    validate_protocol(p)
    for update in ({"search_field":"author"}, {"search_field":None}, {"rows":51}):
        q = copy.deepcopy(p)
        q["queries"][0].update(update)
        with pytest.raises(ValueError):
            validate_protocol(q)
    q = copy.deepcopy(p)
    q["queries"][1]["search_field"] = "bibliographic"
    with pytest.raises(ValueError, match="Duplicate"):
        validate_protocol(q)
    q = copy.deepcopy(p)
    q["queries"][2]["search_field"] = "title"
    with pytest.raises(ValueError):
        validate_protocol(q)
    q = copy.deepcopy(p)
    q["protocol"] = FUSION_VERSION
    with pytest.raises(ValueError):
        validate_protocol(q)

def test_title_lane_persists_params_and_fuses_by_registry_not_field():
    class Logged(FusionClient):
        def __init__(self):
            super().__init__()
            self.requests = []
        def get(self, url, **kwargs):
            if "params" in kwargs:
                self.requests.append(kwargs["params"])
            return super().get(url, **kwargs)
    p = plan()
    c = Logged()
    r = run(p,c,metadata_only=True)
    assert r["execution_complete"] and r["metadata_verification_complete"]
    assert r["protocol_sha256"] == sha(canonical(p))
    assert c.requests[0]["query.bibliographic"] == c.requests[1]["query.title"]
    assert c.requests[0]["filter"] == c.requests[1]["filter"]
    assert "TITLE_ABS:transformer" in c.requests[2]["query"]
    assert r["searches"][1]["params"] == c.requests[1]
    assert len({x["doi"] for x in r["records"]}) == len(r["records"])
    assert r["records"][0]["doi"] == MATCH

def test_unverified_metadata_is_partial_not_negative_or_complete():
    p = plan()
    p["queries"] = p["queries"][:1]
    r = run(p, Client(), metadata_only=True)
    assert r["search_complete"]
    assert not r["metadata_verification_complete"]
    assert not r["execution_complete"]
    assert next(x for x in r["records"] if x["doi"]==MISSING)["status"] == "metadata_unavailable"
    assert r["prisma"]["independently_included_studies"] == 0
