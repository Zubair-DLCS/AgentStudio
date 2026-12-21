# Protocol-driven preliminary literature review

Status: new additive CLI (does not replace existing API or workflows). It is a
bounded, auditable research draft, **not a completed or scientifically validated
systematic literature review**. Crossref is the only database queried in this
version; explicit DOI seeds are accounted separately. Existing fixed-host
arXiv / Europe PMC retrieval is reused. Retrieval snapshots are hashed;
citations bind to source-byte hash, locator, and exact extracted passage hash.
Full source identity/version and license due diligence, quality assessment and
independent full-text inclusion remain required; the original PDFs/XML are not
persisted by the CLI. Extracted passages are excerpts, not whole-paper evidence.

## Use

Create a JSON file with the explicit protocol **before** running:
```json
{
  "protocol": "agentstudio-slr-protocol-v1",
  "research_question": "Which models detect radio frequency jamming using spectrograms?",
  "queries": [{"query": "RF jamming detection spectrogram deep learning", "rows": 25}],
  "seed_dois": [],
  "year_range": [2020, 2026],
  "eligible_types": ["journal-article", "proceedings-article", "preprint"],
  "include_title_any": ["jamming", "interference"],
  "exclude_title_any": [],
  "max_retrieval": 10,
  "max_passages_per_paper": 5,
  "max_evidence_passages": 20
}
```

```bash
python -m backend.slr --protocol protocol.json --output metadata.json --metadata-only
# With configured live provider:
python -m backend.slr --protocol protocol.json --output draft.json
```

Protocol bytes are canonically hashed; queries, response hashes, row limits,
total returned and truncation, identifiers, data-source origins, exact registry
checks, and all terminal record states remain in the report. Title criteria
are user-declared phrase matches, not validated semantic screening. Metadata
with possible retraction/update or explicit instruction-like title is held for
review. Unsupported identifiers, failed metadata and retrieval, and retrieval
budget exclusions are distinguished. Explicit seed leads are tried first;
other leads follow first occurrence. The run does not claim exhaustive search.

Untrusted evidence is preserved exactly, instruction-like sentences and offsets
are recorded, and the existing synthesis/audit layer receives bounded passages.
The source map is rechecked; no evidence means abstention. Accepted claims are
marked model-supported, never human-verified. A model error fails draft
execution rather than being silently presented as a valid negative finding.
The PRISMA-style accounting is a draft count ledger, not a publication-ready
PRISMA flow. No final independently included studies are fabricated.

The live two-paper smoke test has fixed reference facts already used in the
multi-paper benchmark. It reports actual matched claims and unmatched accepted
claims; the workflow execution gate is retrieval/reference passage presence
and ledger integrity, not a general scientific accuracy threshold. Do not tune
production against this tiny purposive case or erase poor measured performance.

Next steps: structured full-text reviewer decisions and study-quality criteria,
additional database adapters with explicit query logs, acquisition/source
version verification, human-reviewed inclusion and evidence traceability,
external SLR benchmark against real independent screening and synthesis gold.
