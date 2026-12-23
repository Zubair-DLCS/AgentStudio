from unittest.mock import patch
import pytest

from backend.slr import sha, validate_protocol
from benchmarks.phase7_holdout import COHORT, checked_labels, evaluate
from benchmarks.published_review_discovery import REVIEWS, git_blob, protocol
from benchmarks.phase5_holdout import COHORT as PHASE5
from benchmarks.phase6_discovery import COHORT as PHASE6
from benchmarks.final_scientific_validation import COHORT as FINAL

def test_new_cohorts_disjoint_and_equal_unseeded_budget():
    assert not set(COHORT).intersection(set(REVIEWS) | set(PHASE5) | set(PHASE6) | set(FINAL))
    assert sum(s["counts"][0] for s in COHORT.values()) == 413
    for spec in COHORT.values():
        plan = validate_protocol(protocol(spec, "expanded"))
        assert len(plan["queries"]) == 3
        assert all(q["rows"] == 50 for q in plan["queries"])
        assert plan["seed_dois"] == []
        assert len(spec["sha256"]) == 64

def test_label_integrity_and_denominator():
    data = b"doi,label_included\n10.1234/yes,1\n10.1234/no,0\n"
    spec = dict(sha256=sha(data), blob=git_blob(data), counts=[1,1])
    assert checked_labels(data, spec)[1] == {"10.1234/yes":1, "10.1234/no":0}
    with pytest.raises(Exception, match="SHA256"):
        checked_labels(data+b"\n", spec)
    with pytest.raises(Exception, match="denominator"):
        checked_labels(data, spec | {"counts":[2,1]})

def test_unavailable_metadata_never_complete_and_labels_not_search_inputs():
    data = b"doi,label_included\n10.1234/yes,1\n10.1234/no,0\n"
    spec = COHORT["Ali_2024"] | dict(sha256=sha(data), blob=git_blob(data), counts=[1,1])
    report = {"execution_complete":True,
              "searches":[{"arm":a,"returned":50,"status":"completed"} for a in ("bibliographic","title")],
              "records":[{"doi":"10.1234/yes","status":"metadata_unavailable",
                          "origins":[{"arm":"title"}]}]}
    client = object()
    with patch.dict(COHORT, {"Ali_2024":spec}), patch(
            "benchmarks.phase7_holdout.discover", return_value=report) as d:
        result = evaluate("Ali_2024", data, client)
        assert d.call_args.args[:2] == (protocol(spec, "expanded"),client)
    assert not result["execution_complete"]
    assert result["metadata_unavailable"] == 1
    assert result["metrics"]["title"]["discovered"] == 1
    assert result["metrics"]["title"]["retained"] == 0
