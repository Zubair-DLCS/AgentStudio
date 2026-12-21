"""API integration tests: real protocol runner, explicit offline registry/model fixtures."""
import copy
import io
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from fastapi.testclient import TestClient
from backend.main import app
from backend import slr, slr_workspace as ws
from backend.synthesis import synthesize
from test_slr import P, Client, retrieval


real_execute=ws.execute


class OfflineClient:
    def __init__(self, **kwargs): self.client=Client()
    def __enter__(self): return self.client
    def __exit__(self, *args): pass


def writer(label, payload, instructions=""):
    if label=="Literature writer":
        return json.dumps([{"claim":"The transformer was evaluated on a translation task.","citations":["E1"]},
                           {"claim":"Fabricated fixture.","citations":["E999"]}])
    if label=="Evidence auditor": return "SUPPORTED"
    # Revision may be performed; retain the valid original if revision is invalid.
    return "[]"


def fixture_execute(protocol, metadata_only, notify):
    def run(p, c, **kwargs):
        # Replace only external data/provider; execute the actual protocol pipeline.
        return slr.run(p, c.client, retrieval=retrieval,
                       writer=lambda objective,evidence,revise:synthesize(objective,evidence,model=writer,revise=revise),**kwargs)
    return real_execute(protocol,metadata_only,notify,runner=run,model=writer,client_factory=OfflineClient)


class WorkspaceTests(unittest.TestCase):
    def setUp(self): self.client=TestClient(app)
    def request(self, **extra):
        return dict(protocol=copy.deepcopy(P),metadata_only=False,allow_external=True,**extra)
    def run_fixture(self,metadata_only=False,protocol=None):
        payload=self.request();payload["metadata_only"]=metadata_only
        if protocol is not None:payload["protocol"]=protocol
        with patch.dict("os.environ",{"AGENTSTUDIO_PROVIDER":"ollama"}),patch.object(ws,"execute",fixture_execute):
            r=self.client.post("/api/research/protocol/run",json=payload)
        self.assertEqual(r.status_code,200,r.text[:1000])
        events=[json.loads(l) for l in r.text.splitlines()]
        self.assertEqual(events[-1]["stage"],"result",events)
        return events,events[-1]["bundle"]

    def test_protocol_consent_and_demo_fail_closed(self):
        with patch.dict("os.environ",{"AGENTSTUDIO_PROVIDER":"demo"}):
            c=self.client.get("/api/research/protocol/config").json()
            self.assertFalse(c["live_draft_available"])
            self.assertEqual(self.client.post("/api/research/protocol/run",json=self.request()).status_code,400)
            p=self.request();p.update(metadata_only=True,allow_external=False)
            self.assertEqual(self.client.post("/api/research/protocol/run",json=p).status_code,400)
            p["allow_external"]=True;p["protocol"]["max_retrieval"]=21
            self.assertEqual(self.client.post("/api/research/protocol/run",json=p).status_code,400)

    def test_api_e2e_actual_pipeline_word_ledger_packets(self):
        events,bundle=self.run_fixture()
        stages=[x["stage"] for x in events]
        for stage in ("protocol","discovery","screening","retrieval","synthesis","citation_audit","result"):
            self.assertIn(stage,stages)
        r=bundle["report"];self.assertTrue(r["execution_complete"]);self.assertEqual(r["prisma"]["unique_records"],7)
        self.assertEqual(len(r["draft_review"]["claims"]),1);self.assertEqual(len(r["draft_review"]["rejected"]),1)
        self.assertEqual(r["draft_review"]["claims"][0]["citations"],["E1"])
        self.assertTrue(bundle["citation_audit"]["execution_complete"])
        p={"bundle":bundle}
        ledger=self.client.post("/api/research/protocol/ledger",json=p)
        self.assertEqual(ledger.status_code,200,ledger.text)
        self.assertEqual(slr.sha(ledger.content),bundle["report_sha256"])
        word=self.client.post("/api/research/protocol/export",json=p)
        self.assertEqual(word.status_code,200,word.text[:200])
        text="\n".join(x.text for x in Document(io.BytesIO(word.content)).paragraphs)
        for expected in ("Preliminary Draft","The transformer was evaluated","Rejected claims",
                         "Source SHA-256","10.48550/arxiv.1706.03762","not independent"):
            self.assertIn(expected,text)
        response=self.client.post("/api/research/protocol/packets",json=p)
        self.assertEqual(response.status_code,200,response.text[:150])
        with ZipFile(io.BytesIO(response.content)) as z:
            self.assertEqual(set(z.namelist()),{"A.json","B.json","criteria.json","README.txt"})
            a,b=[json.loads(z.read(x)) for x in ("A.json","B.json")]
            self.assertEqual(a,b);self.assertEqual(a["source_report_sha256"],slr.sha(ledger.content))
            self.assertIsNone(a["reviewer_id"]);self.assertIsNone(a["answers"][0]["eligibility"])
            self.assertNotIn("draft_review",a);self.assertNotIn("E999",z.read("A.json").decode())

    def test_v2_title_field_survives_api_and_word_export(self):
        p=copy.deepcopy(P);p["protocol"]=slr.VERSION_V2
        p["queries"]=[{"query":"transformer","rows":10,"field":"title"}]
        _,bundle=self.run_fixture(True,p)
        self.assertTrue(bundle["report"]["execution_complete"])
        self.assertEqual(bundle["report"]["searches"][0]["params"]["query.title"],"transformer")
        word=self.client.post("/api/research/protocol/export",json={"bundle":bundle})
        self.assertEqual(word.status_code,200,word.text[:200])
        text="\n".join(x.text for x in Document(io.BytesIO(word.content)).paragraphs)
        self.assertIn("Crossref · query.title: transformer",text)

    def test_metadata_only_and_tamper_rejection(self):
        _,bundle=self.run_fixture(True)
        self.assertEqual(bundle["mode"],"metadata_only");self.assertIsNone(bundle["report"]["draft_review"])
        self.assertIsNone(bundle["citation_audit"])
        p={"bundle":bundle}
        self.assertEqual(self.client.post("/api/research/protocol/export",json=p).status_code,200)
        self.assertEqual(self.client.post("/api/research/protocol/packets",json=p).status_code,400)
        bundle["report"]["prisma"]["unique_records"]+=1
        self.assertEqual(self.client.post("/api/research/protocol/export",json=p).status_code,400)


if __name__=="__main__": unittest.main()
