from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from backend.engine import execute

app = FastAPI(title="AgentStudio")

class Node(BaseModel):
    id: str
    label: str

class Edge(BaseModel):
    source: str
    target: str

class Workflow(BaseModel):
    nodes: list[Node]
    edges: list[Edge]
    prompt: str

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/execute")
def run(workflow: Workflow):
    try:
        return {"records": execute([n.model_dump() for n in workflow.nodes],
                                   [e.model_dump() for e in workflow.edges],
                                   workflow.prompt)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
