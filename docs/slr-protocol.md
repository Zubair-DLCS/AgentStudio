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

### Experimental field-paired discovery (protocol v2)

The original `agentstudio-slr-protocol-v1` is unchanged. Select
**Bibliographic + title search (experimental)** in the Systematic review
workspace to construct `agentstudio-slr-protocol-v2`. In v2, every query
has exactly three fields: `query`, `rows`, and `field` (either
`bibliographic` or `title`, mapped to the corresponding Crossref API
parameter). A repeated query is valid only across different fields.
The UI splits each entered query's row budget between the two fields
(ceiling to bibliographic, floor to title). The existing limits of
10 requests, 150 total rows, and 100 rows per request remain;
paired mode therefore permits at most five entered query strings.
Every recorded request retains its exact field, parameters and result count.
Explicit DOI seeds remain first; database records are then prioritized by
best observed within-query rank, breaking ties by query index. This prevents
the first entire lane from automatically consuming the full retrieval budget.
Duplicates retain all origins. Title inclusion/exclusion rules and evidence
verification remain unchanged. Title field search is not exact phrase matching,
and greater recall is not assumed.

The separate `Discovery strategy comparison` workflow compares both versions
on three additional published SYNERGY review datasets, with identical search
concepts, publication rules, and 75 nominal returned rows per arm.
It measures DOI-identifiable recovery, matched-label precision and unknown
coverage, rather than treating unknowns as negative. These are public labels
used only for evaluation, not exhaustive ground truth or a held-out readiness
test. The original discovery benchmark remains intact.

#### Label-coverage amendment (after run 50853729370)

The initial strict two-class experiment failed in both Greca arms before any
search because the pinned source has 76 distinct included DOI labels and no
excluded DOI labels (all 1,312 excluded CSV rows lack a DOI). The original
failure and four completed arm artifacts remain preserved in run 50853729370.
Do not replace Greca with a more favorable review. Keep the original strict
preflight by default. An explicit `--recovery-only` amendment for Greca alone
measures recovery on its fixed positive DOI subset, but precision is null and
unmatched results remain unknown. The exact query plans, budget, rules, source
blob and labels are unchanged. Subsequent runs are a separately identified
amendment; use the first completed Adamo/Wolters arms as their initial results,
not whichever repeat produces higher recovery. No pooled precision across
positive-only and two-class review data is justified.
