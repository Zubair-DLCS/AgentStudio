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
