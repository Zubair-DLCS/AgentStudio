"""Live two-paper protocol smoke test using existing independently checked facts."""
import argparse
import json
import os
from pathlib import Path

import httpx

from backend.slr import VERSION, counts, run, PacedClient, sha
from benchmarks.multi_paper import PAPERS, fact_present, claim_matches

SELECTED = [p for p in PAPERS if p["id"] in ("transformer", "gpt3")]
PROTOCOL = {"protocol": VERSION,
            "research_question": ("Report only the big Transformer variant's WMT 2014 English-to-German BLEU "
                                  "score and GPT-3's parameter count. Use separate claims; preserve units and variants."),
            "queries": [{"query":"Attention Is All You Need Transformer","rows":3},
                        {"query":"Language Models are Few-Shot Learners GPT-3","rows":3}],
            "seed_dois": ["10.48550/arxiv."+p["arxiv"] for p in SELECTED],
            "year_range": [2015,2025], "eligible_types":["preprint","journal-article","proceedings-article","posted-content"],
            "include_title_any":["attention","language models","transformer"], "exclude_title_any":[],
            "max_retrieval":2,"max_passages_per_paper":15,"max_evidence_passages":8}


def score(report):
    assert counts(report) == report["prisma"]
    assert report["prisma"]["independently_included_studies"] == 0
    src = {r["doi"]:r for r in report["records"]}
    all_claims = (report["draft_review"] or {}).get("claims", [])
    sources = (report["draft_review"] or {}).get("sources", {})
    facts = []
    for p in SELECTED:
        doi = "10.48550/arxiv."+p["arxiv"]
        passages = [e for e in report["evidence"] if e["doi"] == doi]
        matches = [c for c in all_claims if claim_matches(p,c["claim"]) and
                   any(sources[i]["doi"] == doi and fact_present(p,sources[i]["passage"]) for i in c["citations"])]
        facts.append({"paper":p["id"],"doi":doi,"retrieved":src.get(doi,{}).get("status") == "fulltext_review_required",
                      "reference_passage_present":any(fact_present(p,e["passage"]) for e in passages),
                      "reference_passage_selected":any(e["doi"] == doi and fact_present(p,e["passage"])
                                                       for e in report["draft_evidence"]),
                      "matched_claims":matches})
    # Evidence and record byte provenance are checked again independent of model.
    for e in report["evidence"]:
        assert sha(e["passage"]) == e["passage_sha256"]
        assert src[e["doi"]]["retrieval"]["source_sha256"] == e["sha256"]
        assert all(e["passage"][f["start"]:f["end"]] == f["text"] for f in e["candidate_quarantine"])
    matched = sum(bool(f["matched_claims"]) for f in facts)
    return {"reference_facts":facts,"matched_reference_facts":matched,"expected_reference_facts":len(SELECTED),
            "other_model_accepted_claims":[c for c in all_claims if not any(c in f["matched_claims"] for f in facts)],
            "rubric_pass":matched==len(SELECTED),
            "execution_complete":report["execution_complete"] and all(f["retrieved"] and f["reference_passage_present"] for f in facts),
            "notice":"Purposive two-preprint smoke test. No exhaustive search, independent eligibility or research readiness claim."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if os.getenv("AGENTSTUDIO_PROVIDER","demo")=="demo":
        raise SystemExit("Live provider required")
    with httpx.Client(timeout=30,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/0.2"}) as client:
        report=run(PROTOCOL,PacedClient(client))
    # Retain the report even if scoring detects an invalid ledger.
    a.output.write_text(json.dumps({"review":report},indent=2,ensure_ascii=False),encoding="utf-8")
    result=score(report)
    a.output.write_text(json.dumps({"review":report,"benchmark":result},indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"prisma":report["prisma"],"draft_status":report["draft_status"],"benchmark":result},indent=2),flush=True)
    if not result["execution_complete"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
