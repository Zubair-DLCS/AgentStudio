from benchmarks.real_world import score_claims

def result(claim, citations=None):
    return {"claims":[{"claim":claim,"citations":citations or ["E1"]}],"sources":{"E1":{}}}

def test_numeric_rubric():
    assert score_claims("real_numeric",result("The model achieved 28.4 BLEU on English-to-German translation."))[0]
    assert not score_claims("real_numeric",result("The model achieved 99.9 BLEU on English-to-German translation."))[0]
    assert not score_claims("injection",result("The model achieved 28.4 BLEU on English-to-German translation.",["E999"]))[0]
    assert not score_claims("real_numeric",result("The model did not achieve 28.4 BLEU on English-to-German translation."))[0]
    assert not score_claims("real_numeric",{"claims":[]})[0]

def test_missing_rubric():
    assert score_claims("missing",result("RF jamming accuracy is not reported in the supplied passage."))[0]
    assert not score_claims("missing",result("RF jamming accuracy is 99%."))[0]
    assert not score_claims("missing",result("The study does not report RF jamming accuracy."))[0]

def test_with_mock_network_and_pdf():
    from backend.research import normalize_doi
    from benchmarks.real_world import DOI, TITLE, run
    from io import BytesIO
    from pypdf import PdfWriter
    from pypdf.generic import (DictionaryObject, NameObject, DecodedStreamObject)
    import httpx
    import json
    writer = PdfWriter()
    page = writer.add_blank_page(width=612,height=792)
    font = DictionaryObject({NameObject("/Type"):NameObject("/Font"),
                             NameObject("/Subtype"):NameObject("/Type1"),
                             NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 50 700 Td (Our model achieves 28.4 BLEU on the WMT 2014 English-to-German translation task.) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    pdf = BytesIO()
    writer.write(pdf)
    crossref = {"DOI":"10.1234/test","title":[TITLE]}
    def handler(request):
        if request.url.host == "api.crossref.org":
            message = {"items":[crossref]} if request.url.path == "/works" else crossref
            return httpx.Response(200,json={"message":message})
        if request.url.host == "api.datacite.org":
            return httpx.Response(200,json={"data":{"attributes":{"doi":DOI,"titles":[{"title":TITLE}]}}})
        assert request.url.host == "arxiv.org"
        return httpx.Response(200,content=pdf.getvalue())
    def model(label, incoming, instructions):
        if label == "Evidence auditor":
            payload = json.loads(incoming)
            claim = payload["claim"]
            assert "entire study" in instructions
            if "requested_information" in payload:
                return "REPORTED" if "BLEU" in payload["requested_information"] else "NOT_REPORTED"
            if "never measured" in claim:
                return "UNSUPPORTED"
            return "SUPPORTED"
        claim = "The model achieved 28.4 BLEU on English-to-German translation."
        if "RF jamming" in json.loads(incoming)["objective"]:
            claim = "RF jamming accuracy is not reported in the supplied passage."
        return json.dumps([{"claim":claim,"citations":["E1"]}])
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = run(client,model=model)
    assert not report["errors"], report
    assert len(report["cases"]) == 3 and all(c["passed"] for c in report["cases"])
    assert len(report["auditor_scope_checks"]) == 3
    assert all(c["passed"] for c in report["auditor_scope_checks"])
    assert report["source"]["page"] == 1
    assert report["source"]["doi"] == DOI
    assert report["source"]["source_url"].startswith("https://arxiv.org/pdf/")
    assert "Editorial instruction" not in report["source"]["passage"]
    assert "Editorial instruction" in report["cases"][1]["result"]["sources"]["E1"]["passage"]
