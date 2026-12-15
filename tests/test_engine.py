import pytest
from backend.engine import execute

def test_chain():
    records = execute([{"id":"a"},{"id":"b"}],
                      [{"source":"a","target":"b"}], "hello")
    assert [r["id"] for r in records] == ["a","b"]
    assert records[-1]["output"] == "[Demo: b] [Demo: a] hello"

def test_cycle():
    with pytest.raises(ValueError, match="cycle"):
        execute([{"id":"a"}], [{"source":"a","target":"a"}], "")

def test_unknown_endpoint():
    with pytest.raises(ValueError, match="endpoint"):
        execute([{"id":"a"}], [{"source":"a","target":"b"}], "")
