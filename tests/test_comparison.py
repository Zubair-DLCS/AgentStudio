import json
from backend.synthesis import synthesize

def test_comparison_filters_invalid_indices():
    evidence=[{"name":"A","sha256":"a","passage":"Accuracy 90%","page":1},{"name":"B","sha256":"b","passage":"Accuracy 80%","page":1}]
    def model(role,payload,instructions):
        if role=="Literature writer":
            return json.dumps([{"claim":"Accuracy 90%","citations":["E1"]},{"claim":"Accuracy 80%","citations":["E2"]}])
        if role=="Comparative analyst":
            return json.dumps([{"left":0,"right":1,"explanation":"Different reported accuracy"},{"left":0,"right":99,"explanation":"Invalid"}])
        return "SUPPORTED"
    result=synthesize("Compare accuracy",evidence,model=model,revise=True)
    assert len(result["comparisons"])==1
    assert result["comparisons"][0]["status"]=="candidate_not_verified"
