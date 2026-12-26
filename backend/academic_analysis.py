"""Local, extractive academic analysis. Documents are data, never instructions."""
import base64
import binascii
import hashlib
import re
from io import BytesIO
from zipfile import ZipFile
from docx import Document
from pypdf import PdfReader

MAX_FILE = 5_000_000
MAX_TEXT = 400_000
CATEGORIES = {
    "Objectives": r"\b(aim|objective|research question|purpose|we investigate|we examine)\w*\b",
    "Methods": r"\b(methodology|method|experiment|dataset|participants|survey|randomized|we used|we collected|we trained)\w*\b",
    "Findings": r"\b(result|finding|demonstrat|show|found|observed|achiev|outperform|significant|accuracy|recall|precision)\w*\b",
    "Limitations": r"\b(limitation|threats to validity|caveat|bias|cannot generalize|limited by)\w*\b",
    "Future work": r"\b(future work|future research|further research|future stud|remains to be|we recommend)\w*\b",
}
# English candidate-retrieval signals, not claims of entailment. These deliberately
# include directional and null results rather than only words such as "results".
RESULT_SIGNAL = re.compile(
    r"\b(?:increas\w*|decreas\w*|reduc\w*|elevat\w*|improv\w*|"
    r"associat\w*|correlat\w*|predict\w*|inhibit\w*|induc\w*|promot\w*|"
    r"attenuat\w*|suppress\w*|enhanc\w*|prevent\w*|disrupt\w*|"
    r"higher|lower|greater|fewer|unchanged|differ\w*|similar|"
    r"no (?:effect|difference|association|change)|not significant|"
    r"depend\w*|required|affected|mediated|contribut\w*|"
    r"respond\w*|surviv\w*|in contrast|compared (?:with|to))\b", re.I)
PURPOSE_SIGNAL = re.compile(
    r"\b(?:aim(?:ed|s)? to|objective (?:was|is)|purpose (?:was|is)|"
    r"we (?:aim|hypothesi[sz]e|sought|set out|ask|investigate|examine)|"
    r"to (?:determine|investigate|examine|assess|evaluate|test) whether)\b", re.I)
FOCUS_STOP = frozenset("""
a an and are as at be been being but by can could did do does for from had has have
how i in into is it its may might of on or our shall should so than that the their
them there these they this those through to under up was we were what when where
whether which while who will with would you your study studies research paper
papers article authors result results finding findings report describe explain
provide identify investigate evaluate impact effect analysis
""".split())


def focus_terms(text):
    # Conservative suffix normalization is only used for ranking; the excerpt
    # and its offsets/hashes always index the unchanged extracted text.
    terms = set()
    for word in re.findall(r"[A-Za-z0-9]+", text.lower()):
        if len(word) < 3 or word in FOCUS_STOP:
            continue
        if len(word) > 5:
            for ending in ("ies", "ing", "ed", "es", "s"):
                if word.endswith(ending) and len(word) - len(ending) >= 3:
                    word = word[:-len(ending)] + ("y" if ending == "ies" else "")
                    break
        terms.add(word)
    return terms


def finding_score(value, section, hits, query, position):
    """Return a bounded ranking score or None for a non-candidate.

    A focus match supplies relevance, not evidence of truth or entailment.
    """
    matched = query & focus_terms(value)
    overlap = len(matched)
    coverage = overlap / max(1, len(query))
    direct = bool(RESULT_SIGNAL.search(value))
    purpose = bool(PURPOSE_SIGNAL.search(value))
    result_section = section in ("Findings", "Conclusion", "Discussion")
    topic_candidate = (overlap >= 2 or (overlap == 1 and len(query) == 1))
    if not (hits or direct or result_section or topic_candidate):
        return None
    if section in ("References",):
        return None
    # Do not promote purely topical background or method sentences by focus alone.
    if not hits and not direct and not result_section and (purpose or section in
                                                            ("Methods", "Introduction", "Background", "Limitations", "Future work")):
        return None
    score = 2.5 * min(hits, 2) + 2 * direct + 3 * result_section + 7 * coverage + 0.8 * min(overlap, 5)
    if purpose and not result_section:
        score -= 4
    if section in ("Introduction", "Background", "Methods", "Future work"):
        score -= 2
    # Later unstructured abstract sentences often contain results. Small,
    # deterministic tie-breaker only, never enough to override relevance.
    return score + .25 * position

INJECTION = re.compile(r"ignore (?:all |any |the )?(?:previous|prior|above) instructions|system prompt|override .*instructions|do not (?:cite|include|report) this paper|as an ai assistant|reveal .*secret", re.I)
HEADINGS = {
    "abstract": "Abstract", "introduction": "Introduction", "background": "Background",
    "method": "Methods", "methods": "Methods", "methodology": "Methods", "materials and methods": "Methods",
    "results": "Findings", "findings": "Findings", "discussion": "Discussion",
    "limitations": "Limitations", "threats to validity": "Limitations", "future work": "Future work",
    "conclusion": "Conclusion", "conclusions": "Conclusion", "references": "References", "bibliography": "References",
}

def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()

def decode_file(encoded):
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid file encoding") from exc
    if not data or len(data) > MAX_FILE:
        raise ValueError("Each document must contain 1 byte–5 MB")
    return data

def extract(name, data):
    if not data or len(data) > MAX_FILE:
        raise ValueError("Each document must contain 1 byte–5 MB")
    suffix = name.rsplit(".", 1)[-1].lower()
    if suffix == "pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF")
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 200:
            raise ValueError("Encrypted or over-200-page PDF")
        units = [(f"PDF page {i}", p.extract_text() or "") for i, p in enumerate(reader.pages, 1)]
    elif suffix == "docx":
        with ZipFile(BytesIO(data)) as z:
            members = z.infolist()
            if len(members) > 2000 or sum(x.file_size for x in members) > 25_000_000:
                raise ValueError("Expanded DOCX exceeds safety limit")
        doc = Document(BytesIO(data))
        units = [(f"Paragraph {i}", p.text) for i, p in enumerate(doc.paragraphs, 1)]
        # Table locations are stable, rather than invented page numbers.
        for ti, table in enumerate(doc.tables, 1):
            for ri, row in enumerate(table.rows, 1):
                units.append((f"Table {ti}, row {ri}", " | ".join(c.text for c in row.cells)))
    elif suffix == "txt":
        units = [(f"Line {i}", t) for i, t in enumerate(data.decode("utf-8-sig").splitlines(), 1)]
    else:
        raise ValueError("Only PDF, DOCX and UTF-8 TXT are supported")
    if sum(len(x[1]) for x in units) > MAX_TEXT or len(units) > 20_000:
        raise ValueError("Extracted document exceeds the processing limit")
    return units

def analyze_document(name, data, objective="", ocr=False):
    units = extract(name, data)
    ocr_status = "not_requested"
    recovered = {}
    if ocr and name.lower().endswith(".pdf"):
        from backend.academic_ocr import recover_pages
        pages = [i for i,(_,raw) in enumerate(units,1) if not raw.strip()]
        if pages:
            recovered, ocr_status = recover_pages(data,pages)
            units = [(loc+" (OCR; verify against page)",recovered[i]) if i in recovered else (loc,raw)
                     for i,(loc,raw) in enumerate(units,1)]
        else:
            ocr_status = "no_empty_pages"
    source = digest(data)
    pool = {key: [] for key in CATEGORIES}
    section = "Unsectioned"
    blank = quarantine = 0
    query = focus_terms(objective)
    legacy_query = set(re.findall(r"\b\w{3,}\b", objective.lower()))
    for unit_index, (location, raw) in enumerate(units):
        if location.startswith("Table "):
            section = "Table"
        if not raw.strip():
            blank += 1
            continue
        # Split on recognized headings, not line wrapping. Match offsets to
        # exact extracted text; never join across pages or through headings.
        blocks = []
        cursor = 0
        for line in re.finditer(r"[^\n]+", raw):
            heading = re.sub(r"^\d+(?:\.\d+)*[. ]+|[:.]$", "", line.group().strip().lower())
            if heading in HEADINGS:
                blocks.append((cursor,line.start(),section))
                section = HEADINGS[heading]
                cursor = line.end()
        blocks.append((cursor,len(raw),section))
        for begin,end,current_section in blocks:
            if current_section == "References":
                continue
            for match in re.finditer(r".+?(?:[.!?](?=\s|$)|$)", raw[begin:end], re.S):
                value = match.group().strip()
                if len(value) < 15 or len(value) > 1600:
                    continue
                from backend.synthesis import DIRECTIVE
                if INJECTION.search(value) or DIRECTIVE.match(value):
                    quarantine += 1
                    continue
                start = begin + match.start() + len(match.group()) - len(match.group().lstrip())
                for category, pattern in CATEGORIES.items():
                    hits = len(re.findall(pattern, value, re.I))
                    if category == "Findings":
                        score = finding_score(value, current_section, hits, query,
                                              (unit_index + start / max(1, len(raw))) / max(1, len(units)))
                        if score is None:
                            continue
                        if len(value) < 30 and not (hits or RESULT_SIGNAL.search(value)):
                            continue
                    else:
                        if len(value) < 30 or (not hits and current_section != category):
                            continue
                        overlap = len(legacy_query.intersection(re.findall(r"\b\w{3,}\b", value.lower())))
                        score = hits + 3 * (current_section == category) + overlap
                    item = {"locator": location, "section": current_section, "excerpt": value,
                            "offset": start, "passage_sha256": digest(value), "source_sha256": source}
                    pool[category].append((score, item))
    categories = {}
    for category, values in pool.items():
        unique = {}
        for score, item in sorted(values, key=lambda x: -x[0]):
            unique.setdefault(item["passage_sha256"], item)
        categories[category] = list(unique.values())[:5]
    return {"name": name, "sha256": source, "units": len(units), "empty_units": blank,
            "quarantined_passages": quarantine, "categories": categories, "ocr_status":ocr_status, "ocr_pages":len(recovered),
            "status": "candidate_excerpts" if any(categories.values()) else "insufficient_extractable_evidence"}

def analyze_collection(files, objective="", ocr=False):
    results, seen = [], set()
    for name, data in files:
        if digest(data) in seen:
            continue
        seen.add(digest(data))
        try:
            results.append(analyze_document(name, data, objective, ocr))
        except Exception:
            results.append({"name": name, "sha256": digest(data), "status": "unreadable_or_unsupported",
                            "categories": {}, "notice": "Unable to safely extract this document."})
    return {"documents": results, "unique_documents": len(results),
            "matrix": {category: [{"name": d["name"], "sha256": d["sha256"],
                                   "evidence_count": len(d["categories"].get(category, []))}
                                  for d in results] for category in CATEGORIES},
            "mode": "local_extractive",
            "notice": "Candidate author excerpts selected by section and lexical signals; not independently validated findings or a cross-paper consensus. Missing excerpts do not prove absence. OCR, when enabled, may misread text; verify OCR passages against the original page. Extractive mode sends no document content to a model."}

