"""Additive API for the local research assistant."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from backend.academic_analysis import analyze_collection, decode_file
from backend.academic_discovery import search
from backend.academic_synthesis import add_synthesis

router = APIRouter(prefix="/academic", tags=["Academic Pro"])

class Upload(BaseModel):
    name: str = Field(min_length=1,max_length=255)
    content: str = Field(min_length=1,max_length=6_666_668)

class Analyze(BaseModel):
    files: list[Upload] = Field(min_length=1,max_length=5)
    objective: str = Field(default="",max_length=1000)
    ocr: bool = False
    generate_synthesis: bool = False
    allow_model_evidence: bool = False

class Discover(BaseModel):
    topic: str = Field(min_length=3,max_length=500)
    limit: int = Field(default=10,ge=1,le=25)
    semantic: bool = False
    allow_external: bool = False
    year_from: int | None = Field(default=None,ge=1800,le=2100)
    year_to: int | None = Field(default=None,ge=1800,le=2100)

@router.post("/analyze")
async def analyze(request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>34_000_000:
            raise HTTPException(413,"Upload exceeds total limit")
        raw.extend(chunk)
    try:
        payload=Analyze.model_validate_json(raw)
        files=[(f.name,decode_file(f.content)) for f in payload.files]
    except (ValidationError,ValueError):
        raise HTTPException(400,"Supply up to five valid PDF, DOCX or TXT documents of at most 5 MB each")
    if payload.generate_synthesis and not payload.allow_model_evidence:
        raise HTTPException(400,"Explicit consent to send selected passages and objective to the configured model is required")
    report = await run_in_threadpool(analyze_collection,files,payload.objective,payload.ocr)
    if payload.generate_synthesis:
        report["synthesis"] = await run_in_threadpool(add_synthesis,report,payload.objective)
        report["notice"] = "Candidate author excerpts; not independently validated. Selected passages and objective may have been sent to the configured model with your consent. See synthesis status."
    return report

@router.post("/discover")
async def discover(http_request: Request):
    raw = bytearray()
    async for chunk in http_request.stream():
        if len(raw)+len(chunk)>16_384:
            raise HTTPException(413,"Search request exceeds limit")
        raw.extend(chunk)
    try:
        request=Discover.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(400,"Invalid search parameters")
    if not request.allow_external:
        raise HTTPException(400,"Explicit permission to send the topic to academic providers is required")
    if not request.topic.strip() or len(request.topic.strip()) < 3:
        raise HTTPException(400,"Enter a research topic")
    if request.year_from and request.year_to and request.year_from > request.year_to:
        raise HTTPException(400,"Start year must not exceed end year")
    return await run_in_threadpool(search,request.topic,request.limit,request.semantic,year_from=request.year_from,year_to=request.year_to)
