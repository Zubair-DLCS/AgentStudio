"""Additive API for the local research assistant."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from backend.academic_analysis import analyze_collection, decode_file
from backend.academic_discovery import search

router = APIRouter(prefix="/academic", tags=["Academic Pro"])

class Upload(BaseModel):
    name: str = Field(min_length=1,max_length=255)
    content: str = Field(min_length=1,max_length=6_666_668)

class Analyze(BaseModel):
    files: list[Upload] = Field(min_length=1,max_length=5)
    objective: str = Field(default="",max_length=1000)

class Discover(BaseModel):
    topic: str = Field(min_length=3,max_length=500)
    limit: int = Field(default=10,ge=1,le=25)
    semantic: bool = False
    allow_external: bool = False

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
    return await run_in_threadpool(analyze_collection,files,payload.objective)

@router.post("/discover")
def discover(request: Discover):
    if not request.allow_external:
        raise HTTPException(400,"Explicit permission to send the topic to academic providers is required")
    if not request.topic.strip() or len(request.topic.strip()) < 3:
        raise HTTPException(400,"Enter a research topic")
    return search(request.topic,request.limit,request.semantic)
