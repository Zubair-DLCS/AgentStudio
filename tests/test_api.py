from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_execution(monkeypatch):
    monkeypatch.setenv("AGENTSTUDIO_PROVIDER", "demo")
    payload = {"nodes": [{"id": "a", "label": "Planner"}], "edges": [], "prompt": "hello"}
    response = client.post("/api/execute", json=payload)
    assert response.status_code == 200
    assert response.json()["records"][0]["output"] == "[Demo: Planner] hello"

def test_invalid_graph():
    response = client.post("/execute", json={"nodes": [{"id": "a", "label": "A"}], "edges": [{"source": "a", "target": "a"}], "prompt": "hello"})
    assert response.status_code == 400

def test_persistence(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTSTUDIO_DB", str(tmp_path / "api.db"))
    payload = {"nodes": [], "edges": [], "prompt": "hello"}
    assert client.put("/api/workflows/example", json=payload).status_code == 200
    assert client.get("/api/workflows/example").json() == payload
    assert client.get("/api/workflows").json() == {"names": ["example"]}
    assert client.get("/api/workflows/missing").status_code == 404


def test_stream(monkeypatch):
    import json
    monkeypatch.setenv("AGENTSTUDIO_PROVIDER", "demo")
    response = client.post("/api/execute/stream", json={"nodes": [{"id": "a", "label": "A"}], "edges": [], "prompt": "hello"})
    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines()]
    assert [event["status"] for event in events] == ["running", "completed"]
    assert events[-1]["output"] == "[Demo: A] hello"
