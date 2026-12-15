from backend import storage

def test_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTSTUDIO_DB", str(tmp_path / "test.db"))
    assert storage.load("missing") is None
    storage.save("example", {"nodes": []})
    assert storage.names() == ["example"]
    assert storage.load("example") == {"nodes": []}
