"""Offline end-to-end tests for durable review sessions and multi-registry review."""
import copy
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch
from zipfile import ZipFile
from io import BytesIO

from fastapi.testclient import TestClient
from backend.main import app
from backend import slr, slr_sessions as sessions, slr_workspace as ws
from test_slr import P, Client, MATCH, OTHER, SEED, response
from test_slr_workspace import fixture_execute

API="/api/research/protocol/"


def wait_result(client, token):
    for _ in range(100):
        r=client.post(API+"sessions/status",json={"token":token})
        assert r.status_code==200,r.text
        data=r.json()
        if data["state"]!="running": return data
        time.sleep(.02)
    raise AssertionError("Session did not complete")


def test_durable_session_recovers_and_deletes():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"AGENTSTUDIO_DB":str(Path(tmp)/"db.sqlite3"),"AGENTSTUDIO_PROVIDER":"ollama"}), patch.object(ws,"execute",fixture_execute):
        with TestClient(app) as c:
            p={"protocol":P,"metadata_only":False,"allow_external":False}
            assert c.post(API+"sessions",json=p).status_code==400
            p["allow_external"]=True
            r=c.post(API+"sessions",json=p)
            assert r.status_code==202,r.text
            token=r.json()["token"]
            assert r.headers["cache-control"]=="no-store"
        # Reconnect from a new HTTP client rather than re-running search or model.
        with TestClient(app) as c:
            done=wait_result(c,token)
            assert done["state"]=="complete",done
            assert done["bundle"]["report"]["draft_review"]["claims"]
            assert any(e["stage"]=="citation_audit" for e in done["events"])
            assert c.post(API+"sessions/status",json={"token":"0"*64}).status_code==404
            assert c.post(API+"sessions/delete",json={"token":token}).status_code==200
            assert c.post(API+"sessions/status",json={"token":token}).status_code==404


def test_expired_lease_and_run_limit():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"AGENTSTUDIO_DB":str(Path(tmp)/"db.sqlite3")}):
        token=sessions.create()
        try:
            sessions.create()
            assert False, "Second simultaneous session accepted"
        except RuntimeError: pass
        try:
            sessions.delete(token)
            assert False, "Running session deleted"
        except RuntimeError: pass
        with sessions.database() as db:
            db.execute("UPDATE review_sessions SET updated=?", (time.time()-sessions.LEASE_SECONDS-1,))
        assert sessions.read(token)["state"]=="interrupted"
        sessions.finish(token,bundle={"late":True})
        assert sessions.read(token)["bundle"] is None
        assert sessions.delete(token)


def test_multidatabase_search_counts_and_key_exclusion():
    class Multi(Client):
        def get(self,url,**kwargs):
            if url=="https://www.ebi.ac.uk/europepmc/webservices/rest/search":
                assert "FIRST_PDATE:" in kwargs["params"]["query"]
                return response({"hitCount":12,"resultList":{"result":[{"doi":MATCH},{"doi":OTHER},{}]}},url)
            if url=="https://api.openalex.org/works":
                assert kwargs["params"]["api_key"]=="fixture-secret"
                return response({"meta":{"count":2},"results":[{"doi":"https://doi.org/"+MATCH},{"doi":SEED}]},url)
            return super().get(url,**kwargs)
    p=copy.deepcopy(P)
    p["protocol"]=slr.MULTI_VERSION
    p["queries"]=[{"database":db,"query":"transformer","rows":10} for db in slr.DATABASES]
    with patch.dict(os.environ,{"OPENALEX_API_KEY":"fixture-secret"}):
        report=slr.run(p,Multi(),metadata_only=True)
    assert [s["database"] for s in report["searches"]]==list(slr.DATABASES)
    assert report["prisma"]["records_identified_database"]==14
    assert report["prisma"]["invalid_identifiers_removed"]==2
    assert report["prisma"]["unique_records"]==7
    assert report["prisma"]["duplicate_records_removed"]==6
    assert "fixture-secret" not in json.dumps(report)
    assert report["records"][0]["doi"]==SEED
    assert report["execution_complete"]


def test_multidatabase_failure_and_plan():
    p=copy.deepcopy(P);p["protocol"]=slr.MULTI_VERSION
    p["queries"]=[dict(database="OpenAlex",query="transformer",rows=10)]
    with patch.dict(os.environ,{"OPENALEX_API_KEY":"","AGENTSTUDIO_PROVIDER":"demo"}):
        result=slr.run(p,Client(),metadata_only=True)
        assert not result["execution_complete"]
        c=TestClient(app)
        assert c.post(API+"sessions",json={"protocol":p,"metadata_only":True,"allow_external":True}).status_code==400
        assert c.post(API+"plan",json={"question":P["research_question"],"allow_external":False}).status_code==400
        plan=c.post(API+"plan",json={"question":P["research_question"],"allow_external":True}).json()
        assert plan["strategy"]=="lexical" and plan["queries"]
    with patch.dict(os.environ,{"AGENTSTUDIO_PROVIDER":"ollama"}), patch.object(ws,"generate",return_value='["transformer neural architecture","sequence transduction"]'):
        assert TestClient(app).post(API+"plan",json={"question":P["research_question"],"allow_external":True}).json()["strategy"]=="model_suggestion"
    with patch.dict(os.environ,{"AGENTSTUDIO_PROVIDER":"ollama"}), patch.object(ws,"generate",return_value='{"unexpected":"instructions"}'):
        assert TestClient(app).post(API+"plan",json={"question":P["research_question"],"allow_external":True}).json()["strategy"]=="lexical_fallback"


def completed_packet(template, reviewer, eligibility):
    packet=copy.deepcopy(template);packet.update(reviewer_id=reviewer,blind_to_model_outputs=True)
    for answer,case in zip(packet["answers"],packet["cases"]):
        answer.update(source_sha256=case["source_sha256"],full_text_reviewed=True,eligibility=eligibility,eligibility_rationale="Synthetic test rationale")
        for q in answer["quality"].values(): q.update(rating="yes",rationale="Synthetic test rationale")
    return packet


def test_review_adjudication_bound_to_original_bundle():
    c=TestClient(app)
    with patch.dict(os.environ,{"AGENTSTUDIO_PROVIDER":"ollama"}):
        bundle=fixture_execute(P,False,lambda *_:None)
    r=c.post(API+"packets",json={"bundle":bundle})
    assert r.status_code==200,r.text
    with ZipFile(BytesIO(r.content)) as z: template=json.loads(z.read("A.json"))
    a=completed_packet(template,"reviewerA","include")
    b=completed_packet(template,"reviewerB","exclude")
    body={"bundle":bundle,"first":a,"second":b}
    result=c.post(API+"independent-review",json=body)
    assert result.status_code==200,result.text
    pending=result.json()
    assert pending["state"]=="adjudication_required"
    assert pending["decisions"] is None and pending["agreement"]["disputed_cases"]==1
    third=completed_packet(pending["third_packet"],"reviewerC","include")
    body["third"]=third
    resolved=c.post(API+"independent-review",json=body).json()["decisions"]
    assert resolved["declared_eligibility_counts"]=={"include":1}
    assert resolved["independence_authenticated"] is False and resolved["final_prisma_flow"] is False
    assert bundle["report"]["prisma"]["independently_included_studies"]==0
    body["first"]["answers"][0]["source_sha256"]="0"*64
    assert c.post(API+"independent-review",json=body).status_code==400
