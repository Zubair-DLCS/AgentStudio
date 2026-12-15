import pytest
from backend.providers import generate

def test_demo(monkeypatch):
    monkeypatch.setenv("AGENTSTUDIO_PROVIDER", "demo")
    assert generate("Planner", "task") == "[Demo: Planner] task"

def test_missing_key(monkeypatch):
    monkeypatch.setenv("AGENTSTUDIO_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        generate("Planner", "task")
