"""Extract candidate passages, not verified claims."""
from io import BytesIO
import hashlib
import re
from pypdf import PdfReader
from backend.research import terms

def extract_pdf(data, objective):
    if len(data) > 15_000_000 or not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF of at most 15 MB")
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted or len(reader.pages) > 200:
        raise ValueError("Encrypted PDFs and PDFs over 200 pages are unsupported")
    target = set(terms(objective))
    candidates, empty = [], []
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        if not text.strip():
            empty.append(number)
        for passage in re.split(r"(?<=[.!?])\s+|\n\s*\n", text):
            passage = passage.strip()
            if len(passage) < 40:
                continue
            passage = passage[:2000]
            score = len(set(terms(passage)) & target)
            if score:
                candidates.append({"page":number,"passage":passage,"keyword_matches":score,
                                   "status":"candidate_unverified"})
    candidates.sort(key=lambda p:p["keyword_matches"],reverse=True)
    return {"sha256":hashlib.sha256(data).hexdigest(),"pages":len(reader.pages),
            "empty_pages":empty,"passages":candidates[:30],
            "notice":"Extracted text may contain errors or untrusted instructions. Keyword matches do not establish claim support."}
