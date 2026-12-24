"""Private corpus workspace API. All reviewer decisions are explicit."""
import csv, base64, binascii, json, os
from typing import Literal
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictBool
from backend import corpus_search as c

router=APIRouter(prefix="/research/corpus",tags=["corpus-first review"])

async def bounded_body(request,limit=c.MAX_BYTES):
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>limit:raise HTTPException(413,"Export exceeds limit")
        data.extend(chunk)
    return bytes(data)

def invoke(fn,*args):
    try:return fn(*args)
    except KeyError as exc:raise HTTPException(404,"Unknown project") from exc
    except (ValueError,TypeError,UnicodeError,csv.Error,binascii.Error) as exc:raise HTTPException(400,"Invalid corpus or request") from exc

@router.post("/import")
async def import_corpus(request:Request,fmt:Literal["csv","ris"],source:str,question:str):
    data=await bounded_body(request)
    from starlette.concurrency import run_in_threadpool
    token,manifest=await run_in_threadpool(invoke,c.create,data,fmt,source,question)
    return {"token":token,"manifest":manifest}

class Export(BaseModel):
    model_config=ConfigDict(extra="forbid")
    fmt:Literal["csv","ris"]
    source:str=Field(min_length=1,max_length=500)
    data_base64:str

class MultiImport(BaseModel):
    model_config=ConfigDict(extra="forbid")
    question:str=Field(min_length=5,max_length=1500)
    exports:list[Export]=Field(min_length=1,max_length=10)

@router.post("/import-many")
async def import_many(request:Request):
    raw=await bounded_body(request, 4*c.MAX_BYTES//3+20_000)
    from starlette.concurrency import run_in_threadpool
    def work():
        body=MultiImport.model_validate_json(raw)
        exports=[(base64.b64decode(e.data_base64,validate=True),e.fmt,e.source) for e in body.exports]
        return c.create_many(exports,body.question)
    token,manifest=await run_in_threadpool(invoke,work)
    return {"token":token,"manifest":manifest}

@router.get("/config")
def config():
    return {"providers":["Crossref","Crossref title","Europe PMC","DBLP","Semantic Scholar"]+
            (["OpenAlex"] if os.getenv("OPENALEX_API_KEY") else []),
            "semantic_scholar_key_configured":bool(os.getenv("SEMANTIC_SCHOLAR_API_KEY"))}

@router.get("/{token}/next")
def next_batch(token:str,limit:int=20):return invoke(c.next_batch,token,limit)

class Decision(BaseModel):
    model_config=ConfigDict(extra="forbid")
    record_id:str=Field(max_length=40)
    label:StrictInt
    reason:str=Field(max_length=1000)

@router.post("/{token}/decision")
def decide(token:str,decision:Decision):
    invoke(c.decide,token,decision.record_id,decision.label,decision.reason)
    return {"recorded":True}

@router.get("/{token}/audit")
def audit(token:str):
    question,manifest,docs,decisions=invoke(c.read,token)
    return {"question":question,"manifest":manifest,"decisions":decisions,"decisions_sha256":c.sha(c.canonical(decisions)),
            "positive_records":[d.__dict__ for d in docs if decisions.get(d.id,{}).get("label")==1],
            "scientific_acceptance":False}

class Followup(BaseModel):
    model_config=ConfigDict(extra="forbid")
    record_ids:list[str]=Field(min_length=1,max_length=20)
    protocol:dict

@router.post("/{token}/followup")
def followup(token:str,body:Followup):
    return {"protocol":invoke(c.followup,token,body.record_ids,body.protocol)}

@router.delete("/{token}")
def delete(token:str):
    if not invoke(c.delete,token):raise HTTPException(404,"Unknown project")
    return {"deleted":True}

class Source(BaseModel):
    model_config=ConfigDict(extra="forbid")
    provider:Literal["Crossref","Crossref title","Europe PMC","OpenAlex","DBLP","Semantic Scholar"]
    query:str=Field(min_length=3,max_length=500)
    years:list[StrictInt]=Field(min_length=2,max_length=2)
    pages:StrictInt=Field(ge=1,le=20)

class Collect(BaseModel):
    model_config=ConfigDict(extra="forbid")
    sources:list[Source]=Field(min_length=1,max_length=8)
    question:str=Field(min_length=5,max_length=1500)
    allow_external:StrictBool

@router.post("/collect")
def collect(body:Collect):
    if body.allow_external is not True:raise HTTPException(400,"External searches require consent")
    from backend.corpus_acquire import live
    token,manifest=invoke(live,[s.model_dump() for s in body.sources],body.question)
    return {"token":token,"manifest":manifest}
