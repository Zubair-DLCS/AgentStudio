"""Researcher-facing protocol workspace. All outputs remain provisional."""
from io import BytesIO
import json
import os
from queue import Queue
from threading import Lock, Thread
from zipfile import ZipFile, ZIP_DEFLATED

import httpx
from docx import Document
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from backend import slr
from backend.providers import generate
from backend.slr_citations import recommendations, check_source_map
from backend.slr_review import blank, criteria_checked, packet_cases

router = APIRouter(prefix="/research/protocol", tags=["systematic review"])
WORKSPACE_VERSION = "agentstudio-review-workspace-v1"
MAX_REPORT_BYTES = 4_000_000
RUN_LOCK = Lock()
DEFAULT_CRITERIA = [
    {"id":"method_description","question":"Is the study method described in sufficient detail to understand the findings?"},
    {"id":"evaluation","question":"Are the evaluated data, conditions and outcome measures clearly specified?"},
    {"id":"limitations","question":"Are relevant limitations and threats to validity explicitly discussed?"},
]


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol: dict = Field(max_length=12)
    metadata_only: StrictBool
    allow_external: StrictBool


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bundle: dict = Field(max_length=8)


def provider_status():
    provider = os.getenv("AGENTSTUDIO_PROVIDER", "demo").strip().lower()
    return {"provider":provider, "live_draft_available":provider in {"openai","ollama","groq"},
            "protocol_version":slr.VERSION, "supported_protocol_versions":[slr.VERSION,slr.VERSION_V2], "workspace_version":WORKSPACE_VERSION}


@router.get("/config")
def config():
    return provider_status()


def execute(protocol, metadata_only, notify, *, runner=slr.run, model=None, client_factory=httpx.Client):
    """The same validated CLI engine, called via API with a supplementary citation audit."""
    with client_factory(timeout=30, follow_redirects=False,
                        headers={"User-Agent":"AgentStudioResearch/0.3"}) as client:
        report = runner(protocol, slr.PacedClient(client), metadata_only=metadata_only, notify=notify)
    audit = None
    if report.get("draft_review"):
        notify("citation_audit", "Checking citation sufficiency separately; original claims will remain unchanged")
        try:
            audit = recommendations(report, model or generate)
        except Exception as exc:
            audit = {"execution_complete":False, "error_type":type(exc).__name__, "claims":[],
                     "notice":"Citation audit failed; original report retained."}
    return {"workspace":WORKSPACE_VERSION, "report":report,
            "report_sha256":slr.sha(slr.canonical(report)), "citation_audit":audit,
            "citation_audit_sha256":slr.sha(slr.canonical(audit)),
            "mode":"metadata_only" if metadata_only else "live_model",
            "provider":provider_status()["provider"]}


@router.post("/run")
def start(request: StartRequest):
    if not request.allow_external:
        raise HTTPException(400, "External scholarly search and configured model processing require consent")
    try:
        slr.validate_protocol(request.protocol)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(400, str(exc) if isinstance(exc,ValueError) else "Invalid protocol") from exc
    if not request.metadata_only and not provider_status()["live_draft_available"]:
        raise HTTPException(400, "Configure a compatible live model for synthesis, or choose metadata-only discovery")
    if not RUN_LOCK.acquire(blocking=False):
        raise HTTPException(409, "A protocol run is already in progress")
    # At most 170 candidate records and ten searches; bounded queue memory.
    queue = Queue()
    def emit(stage, message):
        queue.put({"stage":stage,"message":message})
    def worker():
        try:
            bundle = execute(request.protocol, request.metadata_only, emit)
            queue.put({"stage":"result","bundle":bundle})
        except Exception as exc:
            # Do not disclose provider credentials or arbitrary exception text.
            queue.put({"stage":"error","message":"Protocol execution failed ("+type(exc).__name__+")"})
        finally:
            RUN_LOCK.release()
            queue.put(None)
    try:
        Thread(target=worker, daemon=True).start()
    except Exception:
        RUN_LOCK.release()
        raise
    def stream():
        # A disconnected browser does not cancel the bounded worker.
        while True:
            item = queue.get()
            if item is None:
                break
            yield json.dumps(item, ensure_ascii=False) + "\n"
    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"Cache-Control":"no-cache"})


def checked_bundle(bundle):
    """Integrity/shape checks only. An export is not independent authentication."""
    slr.require(len(slr.canonical(bundle).encode()) <= MAX_REPORT_BYTES, "Oversized review report")
    slr.require(bundle.get("workspace")==WORKSPACE_VERSION and
                bundle.get("mode") in ("metadata_only","live_model"), "Invalid workspace version/mode")
    report=bundle["report"]
    slr.validate_protocol(report["protocol"])
    slr.require(slr.sha(slr.canonical(report))==bundle["report_sha256"],"Report hash mismatch")
    slr.require(slr.sha(slr.canonical(report["protocol"]))==report["protocol_sha256"],"Protocol hash mismatch")
    slr.require(slr.counts(report)==report["prisma"],"Record ledger mismatch")
    records={r["doi"]:r for r in report["records"]}
    slr.require(len(records)==len(report["records"])<=170 and len(report["evidence"])<=300,
                "Record/evidence budget exceeded")
    for r in records.values():
        slr.require(r["full_text_eligibility"] is None and r["quality_assessment"] is None,
                    "Unexpected independent decisions in preliminary report")
    for e in report["evidence"]:
        slr.require(slr.sha(e["passage"])==e["passage_sha256"] and
                    records[e["doi"]]["retrieval"]["source_sha256"]==e["sha256"],"Evidence integrity mismatch")
    draft=report["draft_review"]
    if draft is not None:
        check_source_map(report)
        slr.require(all(e in report["evidence"] for e in report["draft_evidence"]), "Unknown selected evidence")
    audit=bundle.get("citation_audit")
    slr.require(slr.sha(slr.canonical(audit))==bundle["citation_audit_sha256"],"Citation audit hash mismatch")
    if audit is not None:
        slr.require(draft is not None,"Citation audit without draft")
        for row in audit["claims"]:
            idx=row["claim_index"]
            slr.require(type(idx) is int and 0<=idx<len(draft["claims"]),"Invalid claim index")
            c=draft["claims"][idx]
            slr.require(c["claim"]==row["claim"] and row["original_citations"]==c["citations"] and
                        set(row["recommended_citations"])<=set(c["citations"]),"Citation audit mapping mismatch")
    return report,audit


def validated(bundle):
    try:
        return checked_bundle(bundle)
    except (ValueError,TypeError,KeyError,AttributeError,IndexError) as exc:
        raise HTTPException(400,str(exc) if isinstance(exc,ValueError) else "Malformed review bundle") from exc


def document(bundle):
    report,audit=validated(bundle)
    doc=Document()
    # Word XML does not encode certain control characters. Preserve all exact
    # source strings in the JSON ledger; visibly replace only in Word.
    def visible(value):
        return "".join(ch if ord(ch) in (9,10,13) or 32<=ord(ch)<=0xd7ff
                       or 0xe000<=ord(ch)<=0xfffd or 0x10000<=ord(ch)<=0x10ffff
                       else "\ufffd" for ch in str(value))
    def heading(value,level=1):doc.add_heading(visible(value),level)
    def write(value):doc.add_paragraph(visible(value))
    heading("Systematic Literature Review — Preliminary Draft",0)
    write(slr.NOTICE)
    write("The exact JSON ledger is authoritative for text and digests; Word may replace unsupported XML control characters.")
    heading("Research question",1);write(report["protocol"]["research_question"])
    write("Protocol SHA-256: "+report["protocol_sha256"])
    write("Canonical report SHA-256: "+bundle["report_sha256"])
    write("Execution: "+("completed" if report["execution_complete"] else "incomplete")+
                      " · Draft status: "+report["draft_status"])
    heading("Search protocol",1)
    for k,v in report["protocol"].items():
        if k!="research_question":write(k+": "+json.dumps(v,ensure_ascii=False))
    heading("Search and screening ledger",1)
    for s in report["searches"]:
        key = "query.title" if "query.title" in s["params"] else "query.bibliographic"
        write(f"{s['database']} · {key}: {s['params'][key]} · "
                          f"{s['status']} · {s['returned']} returned of {s['reported_total']} reported · "
                          f"truncated: {s['truncated']}")
    for k,v in report["prisma"].items():
        if isinstance(v,dict):
            for a,b in v.items():write(f"{a.replace('_',' ')}: {b}")
        else:write(f"{k.replace('_',' ')}: {v}")
    for r in report["records"]:
        write(f"{r['doi']} · {r.get('metadata',{}).get('title','Metadata unavailable')} · "
                          f"{r['status']} · {r.get('reason','')}")
    draft=report["draft_review"]
    heading("Evidence-grounded draft",1)
    if not draft or not draft["claims"]:
        write("No supported draft claims were generated. Do not infer findings from this absence.")
    if draft:
        for c in draft["claims"]:
            write(f"{c.get('theme','Findings')}: {c['claim']} [{', '.join(c['citations'])}]")
        heading("Rejected claims",1)
        for c in draft.get("rejected",[]):write(f"{c.get('claim','')} — {c.get('reason','')}")
        if audit:
            heading("Supplementary citation audit",1)
            write("Model recommendations only; original citations above are unchanged.")
            if not audit["execution_complete"]:write("Supplementary audit incomplete; original citations retained.")
            for r in audit["claims"]:
                write(f"{r['claim']} · {r['status']} · suggested: {', '.join(r['recommended_citations'])}")
        heading("Cited evidence and provenance",1)
        for i,e in draft["sources"].items():
            heading(f"{i}: {e['name']}",2)
            write(f"DOI: {e['doi']} · {e['locator']}\nSource: {e['source_url']}\n"
                              f"Source SHA-256: {e['sha256']}\nPassage SHA-256: {e['passage_sha256']}")
            write(e["passage"])
    heading("Limitations and independent review",1)
    write("The search is bounded, retrieval is route-limited, and screening is rule-based. "
                      "No independent study inclusion or appraisal is certified. Inspect rejected claims, "
                      "citation evidence and excluded/deferred records in the JSON bundle before relying on this draft.")
    buf=BytesIO();doc.save(buf);return buf.getvalue()


@router.post("/export")
def export(request:ReportRequest):
    return Response(document(request.bundle),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition":"attachment; filename=Systematic_Review_Draft.docx"})


@router.post("/packets")
def packets(request:ReportRequest):
    report,_=validated(request.bundle)
    try:
        template=blank(packet_cases(report),criteria_checked(DEFAULT_CRITERIA),report["protocol"],
                       request.bundle["report_sha256"])
    except (ValueError,TypeError,KeyError) as exc:
        raise HTTPException(400,"No verified retrieved cases available for blank review packets") from exc
    # No model claims or labels; the report hash is canonical JSON, not a byte-file digest.
    template["source_report_hash_method"]="sha256-canonical-json"
    template["criteria_note"]="Illustrative rubric only; use a preregistered domain-specific appraisal instrument."
    raw=json.dumps(template,ensure_ascii=False,indent=2)
    buf=BytesIO()
    with ZipFile(buf,"w",compression=ZIP_DEFLATED) as z:
        z.writestr("A.json",raw);z.writestr("B.json",raw)
        z.writestr("criteria.json",json.dumps(DEFAULT_CRITERIA,ensure_ascii=False,indent=2))
        z.writestr("README.txt","Blank forms only. Reviewers need privately supplied exact-source full texts. "
                   "The source_report_sha256 matches the separately exported canonical ledger, not the wrapper file. Keep that ledger private from blinded reviewers.")
    return Response(buf.getvalue(),media_type="application/zip",headers={"Content-Disposition":"attachment; filename=Independent_Review_Packets.zip"})


@router.post("/ledger")
def ledger(request: ReportRequest):
    report,_=validated(request.bundle)
    return Response(slr.canonical(report).encode(),media_type="application/json",
                    headers={"Content-Disposition":"attachment; filename=Canonical_Review_Ledger.json"})
