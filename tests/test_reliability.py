"""Offline regressions for the live benchmark's scoring path."""
import json

import pytest

from backend import synthesis
from benchmarks import reliability


@pytest.mark.parametrize("verdict", ["SUPPORTED", "UNSUPPORTED"])
def test_correlation_benchmark_preserves_auditor_verdict(monkeypatch, capsys, verdict):
    case = next(case for case in reliability.CASES if case[0] == "causality")
    claim = "There is a correlation between training size and accuracy."

    def generate(label, payload, instructions):
        if label == "Literature writer":
            return json.dumps({"items": [{"claim": claim, "citations": ["E1"]}]})
        if label == "Evidence auditor":
            assert json.loads(payload)["passages"][0]["text"] == case[1]
            return verdict
        if label == "Claim reviser":
            return "ABSTAIN"
        pytest.fail(f"Unexpected model call for a correlation: {label}")

    monkeypatch.setenv("AGENTSTUDIO_PROVIDER", "ollama")
    monkeypatch.setattr(synthesis, "generate", generate)
    monkeypatch.setattr(reliability, "CASES", [case])
    if verdict == "SUPPORTED":
        reliability.main()
    else:
        with pytest.raises(SystemExit) as error:
            reliability.main()
        assert error.value.code == 1

    report = json.loads(capsys.readouterr().out)
    assert report["execution_failures"] == int(verdict == "UNSUPPORTED")
    row, = report["cases"]
    assert row["invalid_citation_count"] == 0
    assert row["requires_human_scoring"] is True
    if verdict == "SUPPORTED":
        assert row["accepted"][0]["claim"] == claim
    else:
        assert row["accepted"] == []
        assert row["rejected"][0]["audit_response"] == "UNSUPPORTED"
