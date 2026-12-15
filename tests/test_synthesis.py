import json
from backend.synthesis import synthesize

def test_audit_filters_claims():
    evidence=[{"name":"paper.pdf","page":2,"passage":"Accuracy was 90%.","sha256":"a"*64}]
    def model(label, payload, instructions):
        if label=="Literature writer":
            return json.dumps([{"claim":"Accuracy was 90%.","citations":["E1"]},{"claim":"Accuracy was 99%.","citations":["E1"]},{"claim":"Other result.","citations":["E9"]}])
        return "SUPPORTED" if json.loads(payload)["claim"]=="Accuracy was 90%." else "UNSUPPORTED"
    result=synthesize("Accuracy",evidence,model=model)
    assert len(result["claims"])==1
    assert len(result["rejected"])==2
    assert result["sources"]["E1"]["page"]==2


def test_structured_envelope_preserves_citation_validation():
    evidence=[{"name":"paper.pdf","page":1,"passage":"Accuracy was 90%.","sha256":"a"*64}]
    def model(label, payload, instructions):
        if label=="Literature writer":
            return json.dumps({"items":[{"claim":"Accuracy was 90%.","citations":["E1"]},{"claim":"Invented source","citations":["E999"]}]})
        return "SUPPORTED"
    result=synthesize("Accuracy",evidence,model=model)
    assert len(result["claims"])==1
    assert len(result["rejected"])==1
