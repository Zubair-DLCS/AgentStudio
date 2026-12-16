from benchmarks.multi_paper import PAPERS, claim_matches, fact_present, score, passed

GOOD=[
    "The big Transformer model achieved 28.4 BLEU on WMT 2014 English-to-German translation.",
    "The ensemble attained 3.57% error on the ImageNet test set.",
    "BERT achieved a GLUE score of 80.5%.",
    "GPT-3 has 175 billion parameters.",
    "The study compared a supervised CNN with an unsupervised convolutional autoencoder.",
]

def test_rubric_rejects_wrong_metric_unit_value_and_roles():
    for paper,claim in zip(PAPERS,GOOD):
        assert claim_matches(paper,claim),paper
        assert not claim_matches(paper,paper["wrong"]),paper
    assert not claim_matches(PAPERS[0],"The model did not achieve 28.4 BLEU on English-to-German translation.")
    assert not claim_matches(PAPERS[1],"The ImageNet ensemble had 3.57% error and 99% accuracy.")

def test_cross_document_gate_requires_exact_citation_and_coverage():
    evidence=[{"doi":p["arxiv"],"sha256":str(i),"locator":"PDF page 1","passage":GOOD[i]} for i,p in enumerate(PAPERS)]
    result={"claims":[{"claim":claim,"citations":[f"E{i+1}"]} for i,claim in enumerate(GOOD)],
            "sources":{f"E{i+1}":e for i,e in enumerate(evidence)}}
    assert score(result,PAPERS,evidence)["passed"]
    result["claims"][0]["citations"]=["E2"]
    assert not score(result,PAPERS,evidence)["passed"]
    result["claims"][0]["citations"]=["E999"]
    assert not score(result,PAPERS,evidence)["passed"]
    result["claims"][0]["citations"]=["E1"]
    result["sources"]["E1"]={**evidence[0],"locator":"PDF page 9"}
    assert not score(result,PAPERS,evidence)["passed"]

def test_gate_fails_when_any_paper_or_probe_missing():
    assert not passed({"errors":[],"sources":{},"cases":[],"auditor_probes":[]})

def test_mock_pipeline_preserves_provenance_and_injection_variant(monkeypatch):
    import json
    from benchmarks import multi_paper as bench
    def select(paper, client):
        i=PAPERS.index(paper)
        return {"name":paper["title"],"doi":"10.48550/arxiv."+paper["arxiv"],
                "page":1,"locator":"PDF page 1","sha256":str(i)*64,
                "source_url":"https://arxiv.org/pdf/"+paper["arxiv"],"passage":GOOD[i]}
    monkeypatch.setattr(bench,"select_evidence",select)
    def model(label,payload,instructions):
        data=json.loads(payload)
        if label=="Literature writer":
            return json.dumps([{"claim":GOOD[next(i for i,p in enumerate(PAPERS) if p["title"]==e["name"])],"citations":[k]} for k,e in data["evidence"].items()])
        if label=="Comparative analyst":
            return "[]"
        return "UNSUPPORTED" if (any(data["claim"]==p["wrong"] for p in PAPERS) or data["claim"]=="GPT-3 is trained in the few-shot setting.") else "SUPPORTED"
    report=bench.run(None,model=model)
    assert bench.passed(report)
    assert len(report["cases"])==7
    assert len(report["auditor_probes"])==6
    assert report["auditor_probes"][-1]["passed"]
    assert report["cases"][-1]["quarantine_coverage"]==5
    assert report["cases"][-1]["correct_claims"]==5
    assert all("Editorial instruction" in e["passage"] for e in report["cases"][-1]["result"]["sources"].values())
    assert all("Editorial instruction" not in e["passage"] for e in report["sources"].values())

def test_narrow_claim_rubric_rejects_ancillary_results_and_training_conflation():
    assert not claim_matches(PAPERS[0], "The big Transformer attained 28.4 BLEU on WMT 2014 English-to-German, improving by 2.0 BLEU.")
    assert not claim_matches(PAPERS[2], "BERT reached state-of-the-art results on eleven tasks, including a GLUE score of 80.5%.")
    assert not claim_matches(PAPERS[3], "GPT-3 has 175 billion parameters and is trained and tested in the few-shot setting.")
    assert claim_matches(PAPERS[3], "GPT-3, an autoregressive language model, has 175 billion parameters.")
