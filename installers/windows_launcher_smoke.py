"""Exercise the actual Windows localhost service; no credentials in output."""
import base64
import hashlib
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = os.environ["AGENTSTUDIO_CI_URL"]
PASSWORD = os.environ["ACADEMIC_PREVIEW_PASSWORD"]
AUTH = "Basic " + base64.b64encode(f"researcher:{PASSWORD}".encode()).decode()

def request(path, data=None, *, auth=True):
    headers = {"Authorization": AUTH} if auth else {}
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    req = urllib.request.Request(URL + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

def generated_pdf():
    sentence = "The experiment found recall improved from 70 to 90 percent."
    stream = f"BT /F1 12 Tf 72 720 Td ({sentence}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream"]
    pdf=b"%PDF-1.4\n"; offsets=[0]
    for i,obj in enumerate(objs,1):
        offsets.append(len(pdf)); pdf+=f"{i} 0 obj\n".encode()+obj+b"\nendobj\n"
    pos=len(pdf); pdf+=f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    for offset in offsets[1:]: pdf+=f"{offset:010d} 00000 n \n".encode()
    return pdf+f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{pos}\n%%EOF\n".encode()

def main():
    assert request("/", auth=False)[0] == 401
    assert request("/api/health")[0] == 200
    assert request("/api/workflows")[0] == 404
    assert request("/api/academic/discover", {"topic":"scientific evidence"})[0] == 400
    print("Authentication, isolation, localhost health and discovery consent passed.")
    pdf=generated_pdf()
    txt=b"Results\nThe findings showed improved recall from 70 to 90 percent."
    def upload(name,data): return {"name":name,"content":base64.b64encode(data).decode()}
    status, body=request("/api/academic/analyze",{"files":[upload("paper.pdf",pdf),upload("paper.txt",txt)],"objective":"recall improvement"})
    assert status == 200, status
    report=json.loads(body)
    assert report["unique_documents"] == 2
    for doc,raw in zip(report["documents"],[pdf,txt]):
        assert doc["sha256"] == hashlib.sha256(raw).hexdigest()
        assert doc["status"] == "candidate_excerpts"
        assert any("recall" in e["excerpt"] for e in doc["categories"]["Findings"])
    print("Two-document PDF/TXT analysis and source SHA-256 passed.")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        context=browser.new_context(http_credentials={"username":"researcher","password":PASSWORD})
        page=context.new_page()
        page.goto(URL,wait_until="domcontentloaded")
        page.get_by_label("Upload papers").wait_for(timeout=30000)
        page.get_by_label("Upload papers").set_input_files({"name":"study.txt","mimeType":"text/plain","buffer":txt})
        page.get_by_role("button",name="Analyse documents").click()
        page.get_by_text("The findings showed improved recall from 70 to 90 percent.",exact=False).first.wait_for(timeout=30000)
        page.get_by_role("tab",name="Literature Explorer").click()
        page.get_by_role("tab",name="Literature Explorer").wait_for()
        browser.close()
    print("Windows Chromium browser UI and actual upload/analysis passed.")
    print("OCR install verified:",os.environ["AGENTSTUDIO_CI_OCR_READY"])
    print("CPU model install verified:",os.environ["AGENTSTUDIO_CI_SEMANTIC_READY"])
    # Fail this validation if an optional installation fails on the clean Windows runner.
    assert os.environ["AGENTSTUDIO_CI_OCR_READY"] == "True", "OCR dependency installation failed"
    assert os.environ["AGENTSTUDIO_CI_SEMANTIC_READY"] == "True", "Local CPU semantic model installation failed"
if __name__=="__main__":
    main()
