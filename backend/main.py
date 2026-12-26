from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from backend.engine import execute, execute_events
from backend import storage

app = FastAPI(title="AgentStudio")

class Node(BaseModel):
    id: str
    label: str
    instructions: str = ''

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

@app.get("/workflows")
def list_workflows():
    return {"names": storage.names()}

@app.put("/workflows/{name}")
def save_workflow(name: str, workflow: dict):
    storage.save(name, workflow)
    return {"saved": name}

@app.get("/workflows/{name}")
def load_workflow(name: str):
    workflow = storage.load(name)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return workflow

from fastapi.responses import StreamingResponse
import json

@app.post("/execute/stream")
def stream_workflow(workflow: Workflow):
    def events():
        try:
            for event in execute_events([n.model_dump() for n in workflow.nodes],
                                        [e.model_dump() for e in workflow.edges], workflow.prompt):
                yield json.dumps(event) + "\n"
        except ValueError as exc:
            yield json.dumps({"status": "error", "message": str(exc)}) + "\n"
    return StreamingResponse(events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache"})

from pydantic import Field
from backend.research import discover

class ResearchRequest(BaseModel):
    manuscript: str = Field(default="", max_length=200000)
    objective: str = Field(min_length=3, max_length=1000)
    limit: int = Field(default=10, ge=1, le=25)

@app.post("/research/discover")
def research_discover(request: ResearchRequest):
    return StreamingResponse(
        (json.dumps(event) + "\n" for event in discover(request.manuscript, request.objective, request.limit)),
        media_type="application/x-ndjson", headers={"Cache-Control": "no-cache"})

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from backend.evidence import extract_pdf
from pypdf.errors import PdfReadError

@app.post("/research/evidence")
async def research_evidence(request: Request, objective: str):
    if not objective.strip() or len(objective) > 1000:
        raise HTTPException(400, "Provide a research objective of at most 1000 characters")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 15_000_000:
            raise HTTPException(413, "PDF exceeds 15 MB")
        data.extend(chunk)
    try:
        return await run_in_threadpool(extract_pdf, bytes(data), objective)
    except (ValueError, PdfReadError) as exc:
        raise HTTPException(400, "Invalid or unsupported PDF") from exc

from backend.synthesis import synthesize

class EvidenceInput(BaseModel):
    name: str = Field(max_length=300)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    page: int = Field(ge=1, le=200)
    locator: str | None = Field(default=None, max_length=200)
    source_url: str | None = Field(default=None, max_length=1000)
    doi: str | None = Field(default=None, max_length=300)
    authors: list[str] = Field(default_factory=list, max_length=100)
    year: int | None = None
    passage: str = Field(min_length=1, max_length=2000)

class SynthesisRequest(BaseModel):
    objective: str = Field(min_length=3, max_length=1000)
    evidence: list[EvidenceInput] = Field(min_length=1, max_length=40)

@app.post("/research/synthesize")
def research_synthesize(request: SynthesisRequest):
    try:
        return synthesize(request.objective, [e.model_dump() for e in request.evidence])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

from docx import Document
from io import BytesIO
from fastapi.responses import Response

class ReviewClaim(BaseModel):
    theme: str = Field(default='Findings', max_length=100)
    claim: str = Field(max_length=2000)
    citations: list[str] = Field(max_length=40)

class ReviewExport(BaseModel):
    claims: list[ReviewClaim] = Field(max_length=30)
    sources: dict[str, EvidenceInput] = Field(max_length=40)

@app.post("/research/export")
def export_review(review: ReviewExport, style: str = "evidence"):
    if style not in ("evidence","ieee","author-year"):
        raise HTTPException(400,"Unsupported citation style")
    refs={}
    keys={}
    for key, source in review.sources.items():
        identity=source.doi.lower().strip() if source.doi else source.sha256
        refs.setdefault(identity,source)
        keys[key]=identity
    order=['Background','Methods','Findings','Limitations','Research gaps']
    ordered_claims=sorted(review.claims,key=lambda c:order.index(c.theme) if c.theme in order else len(order))
    if any(not c.citations or any(i not in keys for i in c.citations) for c in ordered_claims):
        raise HTTPException(400,"Invalid evidence citation")
    cited=list(dict.fromkeys(keys[i] for c in ordered_claims for i in c.citations))
    refs={i:refs[i] for i in cited}
    numbers={identity:i+1 for i,identity in enumerate(refs)}
    def citation(ids):
        unique=list(dict.fromkeys(keys[i] for i in ids))
        if style=="ieee":
            return " ["+", ".join(str(numbers[i]) for i in unique)+"]"
        if style=="author-year":
            return " ("+"; ".join((refs[i].authors[0] if refs[i].authors else refs[i].name)+" "+str(refs[i].year or "n.d.") for i in unique)+")"
        return " ["+", ".join(ids)+"]"
    doc = Document()
    doc.add_heading("Literature Review — Draft", 0)
    doc.add_paragraph("Model-generated draft; human verification required. Evidence IDs are not verified bibliographic citations.")
    order=['Background','Methods','Findings','Limitations','Research gaps']
    previous=None
    for claim in ordered_claims:
        theme=claim.theme if claim.theme in order else 'Other findings'
        if theme!=previous:
            doc.add_heading(theme,level=1)
            previous=theme
        if not claim.citations or any(i not in review.sources for i in claim.citations):
            raise HTTPException(400, "Invalid evidence citation")
        doc.add_paragraph(claim.claim + citation(claim.citations))
    doc.add_heading("Source references", level=1)
    for identity, source in refs.items():
        prefix=f"[{numbers[identity]}] " if style=="ieee" else ""
        link=f" https://doi.org/{source.doi}" if source.doi else " [Source identity unverified]"
        doc.add_paragraph(prefix+f"{', '.join(source.authors) or 'Author unknown'} ({source.year or 'n.d.'}). {source.name}."+link)
    doc.add_heading("Evidence appendix", level=1)
    for key, source in review.sources.items():
        doc.add_heading(f"{key}: {source.name}, {source.locator or chr(112)+chr(46)+str(source.page)}", level=2)
        doc.add_paragraph(source.passage)
        if source.doi:
            doc.add_paragraph("DOI: " + source.doi)
        if source.source_url:
            doc.add_paragraph("Source URL (provenance, not identity verification): " + source.source_url)
        doc.add_paragraph("SHA-256: " + source.sha256)
    stream = BytesIO()
    doc.save(stream)
    return Response(stream.getvalue(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers={"Content-Disposition": "attachment; filename=Literature_Review.docx"})

from backend.autonomous import autonomous

@app.post("/research/autonomous")
def research_autonomous(request: ResearchRequest):
    return StreamingResponse((json.dumps(e)+"\n" for e in autonomous(request.manuscript,request.objective,request.limit)),media_type="application/x-ndjson",headers={"Cache-Control":"no-cache"})

@app.post("/research/manuscript")
async def read_manuscript(request: Request, format: str):
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>15_000_000:
            raise HTTPException(413,"Manuscript exceeds 15 MB")
        data.extend(chunk)
    def extract():
        if format=="pdf":
            from pypdf import PdfReader
            reader=PdfReader(BytesIO(data))
            if reader.is_encrypted or len(reader.pages)>200:
                raise ValueError("Unsupported PDF")
            return "\n".join(p.extract_text() or "" for p in reader.pages)
        if format=="docx":
            from zipfile import ZipFile
            with ZipFile(BytesIO(data)) as archive:
                if sum(i.file_size for i in archive.infolist())>50_000_000:
                    raise ValueError("Expanded document too large")
            doc=Document(BytesIO(data))
            return "\n".join(p.text for p in doc.paragraphs)
        raise ValueError("Unsupported format")
    try:
        text=await run_in_threadpool(extract)
        if not text.strip() or len(text)>200000:
            raise ValueError("Empty or oversized manuscript text")
        return {"text":text}
    except Exception as exc:
        raise HTTPException(400,"Invalid, empty or unsupported manuscript") from exc

from backend.slr_workspace import router as slr_workspace_router
app.include_router(slr_workspace_router)

from backend.academic_api import router as academic_router
app.include_router(academic_router)

# Production frontend; API routes above remain available.
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

class ApiPrefixMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.scope["path"].startswith("/api/"):
            request.scope["path"] = request.scope["path"][4:]
        return await call_next(request)

app.add_middleware(ApiPrefixMiddleware)
static_dir = Path(__file__).resolve().parent.parent / "static"
if static_dir.is_dir():
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
