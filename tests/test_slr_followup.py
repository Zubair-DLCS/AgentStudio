"""Synthetic regression cases only; not independent reviewer evidence."""
import copy
import json

import unittest

from backend.slr import run, sha
from backend.slr_citations import recommendations
from backend.slr_review import blank, packet_cases, criteria_checked, compare, third_template, resolve
from test_slr import P, Client, retrieval


def report_for_claim(claim="The sample was evaluated."):
    evidence = [dict(passage=t, passage_sha256=sha(t)) for t in
                ("The sample was evaluated.", "The authors discuss related work.")]
    return {"draft_evidence":evidence,"draft_review":{"sources":{"E1":evidence[0],"E2":evidence[1]},
            "claims":[dict(claim=claim,citations=["E1","E2"],status="model_supported_not_human_verified")]}}


def model(label, payload, instructions=""):
    passages=json.loads(payload)["passages"]
    return "SUPPORTED" if any(p["text"]=="The sample was evaluated." for p in passages) else "UNSUPPORTED"


def template():
    r=run(copy.deepcopy(P),Client(),retrieval=retrieval,
          writer=lambda objective,evidence,revise:{"sources":{f"E{i+1}":e for i,e in enumerate(evidence)},"claims":[]})
    return blank(packet_cases(r),criteria_checked([{"id":"design","question":"Is the design described?"}]),r["protocol"],"0"*64)


def filled(t, reviewer, eligibility="include", rating="yes"):
    p=copy.deepcopy(t); p.update(reviewer_id=reviewer,blind_to_model_outputs=True)
    for a,c in zip(p["answers"],p["cases"]):
        a.update(source_sha256=c["source_sha256"],full_text_reviewed=True,eligibility=eligibility,
                 eligibility_rationale="Synthetic test reason")
        a["quality"]["design"]={"rating":rating,"rationale":"Synthetic test rating"}
    return p




class FollowupTests(unittest.TestCase):
    def test_redundant_citation_recommendation_retains_original(self):
        report=report_for_claim(); original=copy.deepcopy(report)
        result=recommendations(report,model)
        assert result["execution_complete"] and result["recommendations_changed"]==1
        assert result["claims"][0]["recommended_citations"]==["E1"]
        assert report==original

    def test_joint_evidence_is_not_dropped(self):
        result=recommendations(report_for_claim(),lambda l,p,i:"SUPPORTED" if len(json.loads(p)["passages"])==2 else "UNSUPPORTED")
        assert result["claims"][0]["status"]=="joint_support_requires_review"
        assert result["claims"][0]["recommended_citations"]==["E1","E2"]

    def test_absence_scope_kept_and_failed_model_fails_closed(self):
        r=recommendations(report_for_claim("The supplied passages do not report latency."),lambda *a:"NOT_REPORTED")
        assert r["claims"][0]["recommended_citations"]==["E1","E2"]
        assert r["claims"][0]["standalone"]=={}
        def bad(*a): raise TimeoutError("test")
        for failing in (bad,lambda *a:"Maybe"):
            r=recommendations(report_for_claim(),failing)
            assert not r["execution_complete"] and r["recommendations_changed"]==0

    def test_source_tampering_rejected(self):
        r=report_for_claim(); r["draft_evidence"][0]["passage"]="Modified"
        with self.assertRaisesRegex(ValueError,"hash mismatch"):
            recommendations(r,model)

    def test_blank_packets_exclude_model_outputs(self):
        t=template()
        assert len(t["cases"])==1 and t["answers"][0]["eligibility"] is None
        assert t["answers"][0]["quality"]["design"]["rating"] is None
        serialized=json.dumps(t)
        assert "draft_review" not in serialized and "E999" not in serialized

    def test_review_disagreement_and_third_only_changes_disputed_fields(self):
        t=template(); a=filled(t,"A"); b=filled(t,"B","exclude")
        _,_,s=compare(a,b,t); assert s["eligibility_agreement"]==0 and s["quality_agreement"]["design"]==1
        assert s["disputed_cases"]==1
        with self.assertRaisesRegex(ValueError,"Adjudication"):
            resolve(a,b,None,t)
        c=filled(third_template(t,s),"C","unclear","no")
        r=resolve(a,b,c,t)
        assert r["records"][0]["declared_eligibility"]=="unclear"
        assert r["records"][0]["quality"]["design"]["rating"]=="yes"
        assert not r["final_prisma_flow"] and not r["independence_authenticated"]
        assert len(r["review_packet_sha256"]["third"])==64

    def test_unblinded_duplicate_source_changed_and_reserved_criteria_rejected(self):
        t=template(); a=filled(t,"A"); b=filled(t,"a")
        with self.assertRaisesRegex(ValueError,"distinct"): compare(a,b,t)
        b=filled(t,"B"); b["answers"][0]["source_sha256"]="1"*64
        with self.assertRaisesRegex(ValueError,"Exact source"): compare(a,b,t)
        b=filled(t,"B"); b["blind_to_model_outputs"]=False
        with self.assertRaisesRegex(ValueError,"blind reviewer"): compare(a,b,t)
        b=filled(t,"B"); b["quality_criteria"][0]["question"]="Changed design?"
        with self.assertRaisesRegex(ValueError,"changed"): compare(a,b,t)
        with self.assertRaisesRegex(ValueError,"Invalid quality criterion"):
            criteria_checked([{"id":"eligibility","question":"Is it eligible?"}])
