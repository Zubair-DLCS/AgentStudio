# Academic Pro (experimental)

The Academic Pro tab adds two local research-assistant modes to the existing visual workflow and systematic-review applications. No existing scientific validation thresholds, licensing restrictions or independent-review gates change. It is not a systematic review certification.

## Literature Analyser

Upload one to five user-authorized PDF, DOCX or UTF-8 TXT files (5 MB each, 200 PDF pages maximum). By default, document text is processed locally and never sent to a remote model or treated as executable instructions. No documents are persisted by these endpoints. Optional OCR uses a temporary local directory cleaned up automatically. PDF locations are extracted page numbers; DOCX locations are paragraph or table-row numbers; TXT uses line numbers. Reports include exact candidate excerpts, document and passage SHA-256, offsets in the extracted unit, and section labels. The optional analysis focus influences selection. Duplicate file bytes are deduplicated. Empty or unreadable sources stay visible. Optional English OCR processes at most five empty PDF pages per file using local Poppler and Tesseract. OCR excerpts are explicitly labeled, may contain errors, and are excluded from model drafting. The Docker image includes these tools; local installations may install them separately. Headings and sentence spans preserve PDF line wraps within a page. Independent scientific evaluation is not implemented. Extracted statements are candidate author claims, not validated facts. Simple suspicious-instruction matching is not a comprehensive prompt-injection detector. With explicit consent, optional drafting uses up to 15 selected source excerpts and the analysis focus via the configured existing provider (Ollama, OpenAI or Groq). The existing model-based claim audit rejects invalid evidence IDs and unsupported verdicts, retains the original extractive report on failure and does not claim independent verification. Filenames are not sent to the model. Extractive analysis remains the default; only use authorized content and do not submit confidential material to external providers without appropriate permission.

## Literature Explorer

Enter a topic and explicitly authorize transmitting that topic to Crossref and Europe PMC (plus OpenAlex only when an API key is configured). No uploaded document text is included. Each of up to two lanes retrieves at most 25 records from each configured source. DOI-bearing candidates are deduplicated, ranked lexically, and optionally reranked using local embeddings and reciprocal rank fusion. Exact DOI verification reuses existing registry/identity logic; title disagreement, registry update flags and lookup errors are visible and excluded. Provider abstracts may be incomplete and are not verified full-text evidence. DOI-less records and results beyond the bounded query are not included. No subscription databases are implied, and this does not establish comprehensive coverage.

## Optional Hugging Face CPU semantic ranking

The default Docker build deliberately has no Torch or model weights. To test the semantic path locally, install the optional dependencies and cache the public English BGE-small model at a recorded immutable revision before starting the backend:

```bash
python -m pip install -r requirements.txt
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-academic-semantic.txt
python -c "from huggingface_hub import model_info; print(model_info('BAAI/bge-small-en-v1.5').sha)"
```

Set the printed 40-character SHA as `AGENTSTUDIO_HF_REVISION` in your shell, then explicitly cache it:

```bash
python -c "import os; from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-small-en-v1.5', revision=os.environ['AGENTSTUDIO_HF_REVISION'], allow_patterns=['*.json','*.txt','*.safetensors'])"
```

On PowerShell use `$env:AGENTSTUDIO_HF_REVISION = 'the-sha-you-obtained'`. The application uses locally cached weights only, disables remote model code and requires safetensors. Select the semantic checkbox in Literature Explorer. If the model is unavailable, the output explicitly records lexical fallback. The English model is not validated for multilingual scholarly ranking. The public model card is at https://huggingface.co/BAAI/bge-small-en-v1.5. No Hugging Face token is necessary for this public model; never store tokens in source.

## Run and test

Use the existing Docker Compose instructions for the lexical/extractive defaults, or install backend and frontend dependencies, build the frontend and copy its dist to static before starting Uvicorn locally. The existing localhost-only binding should remain in place; this prototype does not provide production multi-user authentication, isolation, quotas or abuse controls. Do not expose it publicly.

`python -m pytest -q` exercises original and new backend tests. The existing browser suite includes the two new tabs, a real multi-file upload, and a mocked external search/consent/failure flow. The separate Academic Pro live smoke workflow resolves a public model revision, runs actual local embeddings and bounded live metadata discovery, and records the revision, candidate IDs, verification hashes and execution completeness. Its success is a technical smoke result only, not a proof of relevance, recall, claim fidelity or release readiness.

For academic-grade scientific validation, use independently annotated cross-domain and multilingual paper-analysis and retrieval datasets with frozen queries and holdouts. Measure evidence coverage, citation fidelity, extraction error, retrieval precision/recall and failure rates; conduct independent adjudication. The existing systemic scientific gate must remain separate and unchanged.

The dedicated Academic Pro audited synthesis workflow uses synthetic two-document fixtures with a known numerical answer and a hostile document instruction. It records the runtime model digest and reports numerical fidelity to cited excerpts. It is a technical smoke, not a claim of independent scientific validity.

## Reference exports and date filters

Literature Explorer optionally restricts publication years at provider search and exact registry verification. Missing or out-of-range registry years are excluded and recorded. OpenAlex inverted-index abstracts, where supplied, are reconstructed locally with bounds. Retraction-like registry titles are excluded for manual review. RIS and BibTeX export verified returned DOI metadata, without guessing unavailable venues or author-name components; review author parsing and complete citation details against the publisher before submission. JSON remains the provenance-preserving export.

## External-labelled pilot

The Academic Pro external SciFact pilot uses the official research dataset archive with its recorded SHA-256, a pinned BGE model revision, 30 deterministically selected evidence-bearing dev claims, and the complete 5,183-abstract candidate corpus. It compares the actual lexical and hybrid rank functions at k=10 and computes evidence-sentence line coverage with the original annotations. It does not publish abstracts or claim text in the artifact. Dev labels are not used at ranking time. This is an abstract-only, closed-corpus evaluation, not live-library recall, PDF extraction accuracy, independently adjudicated summary quality, or a new release gate.

## Private Hugging Face Spaces preview (not public or multi-user)

The separate `Dockerfile.academic-space` and `backend.academic_space` entry point expose ONLY Academic Pro, with no workflow storage or review API. They build the local pinned public BGE model into the image, run as UID 1000, require a private password, disable access logs, and return no-store responses. This is a single-user preview, not a production multi-user service. Use only a private Space and HTTPS; do not share the password. Keep the default demo synthesis provider unless appropriate provider access and privacy review are completed.

Create a **private Docker Space** in your own account. In a separate deployment checkout copy the Academic Pro branch contents, use `Dockerfile.academic-space` as `Dockerfile`, and set the Space README front matter:

```yaml
---
title: AgentStudio Academic Pro
sdk: docker
app_port: 7860
---
```

Set a random password of at least 24 characters in Space Settings → Secrets as `ACADEMIC_PREVIEW_PASSWORD` (username `researcher`). Never commit it to Git or send it in chat. Visit the HTTPS direct Space URL. The preview fails closed when no valid password is configured. Frame embedding is disabled; if the hosting proxy strips Authorization, do not bypass the check. Original repository deployment is unchanged. Use an appropriate CPU tier and verify limits, authentication, and actual model availability before sharing. Multi-user accounts, per-user quotas, isolated persistence, and independent security review are separate production requirements. No Space has been created by this branch.


### Evidence extraction recall improvement

The findings selector now uses directional/null-result language and focused
term coverage, including candidates without explicit "results" keywords. It
still returns at most five exact excerpts per category. Objective relevance is
not entailment; the same byte-derived provenance, offsets, quarantine, OCR
exclusion and synthesis audit remain mandatory. English heuristic ranking may
select background claims mistaken for findings; independently inspect excerpts.
The paired SciFact extraction audit compares the frozen pre-change implementation
on the original 30-claim pilot and a fixed 40-claim subset disjoint in claim and
evidence document IDs. The selection and ranking do not use gold rationales;
gold indices are used only when calculating metrics. Recall, fixed-budget
precision@5, precision among selected lines, and actual candidate counts are
reported; the comparison is not evidence of PDF-level or clinical validity.

The paired audit normalizes embedded line breaks within each annotated
sentence before creating TXT inputs; the earlier pilot assumed each annotated
sentence occupied exactly one line. This corrects a label-to-line mapping
defect for both baseline and candidate. The corpus and selection remain fixed.
