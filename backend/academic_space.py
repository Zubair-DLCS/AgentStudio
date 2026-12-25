"""Isolated, password-protected, single-user Academic Pro preview.

No existing workflow/review endpoints or persistence mounted. HTTPS must be
provided by the private hosting platform. Never use this as multi-tenant auth.
"""
import base64
import binascii
import hmac
import os
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from backend.academic_api import router

app = FastAPI(title="AgentStudio Academic Pro", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router, prefix="/api")

@app.middleware("http")
async def protect(request: Request, call_next):
    password = os.getenv("ACADEMIC_PREVIEW_PASSWORD", "")
    if len(password) < 24:
        response = JSONResponse({"detail":"Private preview not configured"},status_code=503)
    else:
        auth = request.headers.get("Authorization","")
        supplied = b""
        try:
            if auth.startswith("Basic "):
                supplied = base64.b64decode(auth[6:],validate=True)
        except (ValueError,binascii.Error):
            pass
        if not hmac.compare_digest(supplied, ("researcher:"+password).encode()):
            response = JSONResponse({"detail":"Authentication required"},status_code=401,
                                    headers={"WWW-Authenticate":'Basic realm="Academic Pro"'})
        elif request.method not in ("GET","HEAD","POST"):
            response = JSONResponse({"detail":"Method not allowed"},status_code=405)
        elif request.method=="POST" and (
            request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json"
            or request.headers.get("sec-fetch-site") in ("cross-site","same-site")
        ):
            response = JSONResponse({"detail":"Same-origin JSON requests required"},status_code=403)
        else:
            response = await call_next(request)
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Frame-Options"]="DENY"
    return response

@app.get("/api/health")
def health():
    return {"status":"ok","scope":"private_single_user_preview"}

static_dir = Path(__file__).resolve().parent.parent / "static"
if static_dir.is_dir():
    app.mount("/",StaticFiles(directory=static_dir,html=True),name="frontend")
