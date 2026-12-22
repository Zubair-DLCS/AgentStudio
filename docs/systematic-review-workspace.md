# Systematic review workspace

Start AgentStudio normally (`docker compose up --build`) and open **Systematic review** in the navigation. The original visual workflow editor and quick Literature Review Expert remain available.

## One researcher-facing workflow

1. Enter the research question, optional database queries and DOI seeds, and review scope. When no queries or seeds are supplied, the first 250 characters of the question become a search query. Suggest editable queries from the question using the configured model or a bounded lexical fallback, then inspect them before running. Version 1 preserves the original Crossref protocol. Version 2 records a database for each query: Crossref, Europe PMC, or OpenAlex (requires OPENALEX_API_KEY). The same global 10-query/150-row cap applies across all databases; per-database syntax differs, results are DOI-deduplicated and registry-checked, and the retrieval order interleaves search lanes by returned rank with explicit seeds first. Search suggestions are not validated or a demonstrated improvement in recall. The protocol preserves the exact search and limits. Set the year range, row budget, title rules, publication types and full-text/evidence budgets before starting.
2. Authorize the declared external processing and run once. With a configured OpenAI, Groq or Ollama provider, live mode retrieves supported open full text, produces structured claims, audits them and separately checks citation sufficiency. Demo mode offers real registry metadata-only discovery, not simulated scientific findings. The provider setting indicates configuration, not a successful connectivity probe.
3. Inspect the coverage, rule exclusions, retrieval failures, deferred records, accepted/rejected claims and original evidence. The report never treats an unlabelled paper as independently included, a truncated search as exhaustive, a model-supported claim as independently verified, or a citation recommendation as an applied change.
4. Export an inspectable Word draft, complete JSON run bundle (including all exact passages), canonical JSON ledger, or two blank independent reviewer packets. Download the canonical ledger separately: it is byte-bound to the packet source hash and compatible with `backend.slr_review`. The packet ZIP contains the illustrative criteria and instructions, not the model outputs. Deliver the exact original legally accessed full texts to independent reviewers privately; keep the ledger and model outputs out of their blind packet. Upload the two independently completed JSON packets to compare declared eligibility and quality decisions. Where reviewers disagree, download a blank third packet and upload its independently completed version to resolve the disputed fields. The decision file and agreement statistics can be downloaded separately; the original preliminary report is unchanged. Packets are not passed to the model, and human decisions are not persisted automatically. The current interface does not authenticate human reviewers or provide a final PRISMA flow or publication-ready review.

Full-text acquisition remains limited to the fixed arXiv and Europe PMC routes. Europe PMC results must explicitly declare open access and the downloaded article's own top-level DOI must match the requested item; a DOI in references does not establish identity. Other publisher or repository full texts are not fetched from arbitrary URLs.

The original NDJSON API remains available for CLI clients. The browser now uses the private durable session API: protocol execution continues after disconnect, progress and the validated final bundle are retained in the local SQLite database, and a refresh of the same tab reconnects without repeating searches or model calls. An opaque random session token is stored in browser session storage; the database stores only its hash. No listing or public sharing endpoint is provided. Finished sessions expire after seven days (cleanup on session access or creation); delete a completed session explicitly after downloading. Storage is capped at 50 sessions and 4 MB per bundle. Single-user local operation is intended. Process failure interrupts the run after a two-minute heartbeat lease; this is not checkpointed stage-by-stage execution or automatic retry. A new run requires explicit consent, and a closed tab may lose its recovery token. The existing app is a local single-user prototype, not hardened for a public multi-user deployment. Use only locally or with appropriate access controls. Model providers may charge for live calls.

## Live and independent evaluation

The new **Live systematic review workspace** workflow invokes the real HTTP API with a real configured model and a two-paper reference fixture, verifies the ledger SHA-256, Word content, and blank packet provenance, and uploads actual outputs. This is a narrow smoke test, not representative scientific validation. Browser CI uses explicit offline responses; API integration tests exercise the actual runner and export implementation with offline data/provider fixtures.

The separate **Published review discovery evaluation** compares current bounded metadata discovery and rule screening against pre-existing final-inclusion labels from the [SYNERGY dataset](https://github.com/asreview/synergy-dataset) (CC0, pinned commit `7efde4a37bed9e8d71f19421b90eae3485184c4d`, exact Git blob digest checked). Three independently labelled published reviews were selected in advance:

- Abgaz et al. (2023), [monolith-to-microservices decomposition](https://doi.org/10.1109/TSE.2023.3287297).
- Lewowski and Madeyski (2022), [reproducible code smell detection](https://doi.org/10.1016/j.infsof.2021.106783) (dataset key Lewowski_2021).
- Brons et al. (2024), [personalized mHealth interventions for physical activity](https://doi.org/10.2196/47774), a scoping review.

The original final-inclusion labels are never sent to search or used to select queries or alter the measured outputs. The predeclared three 25-row Crossref queries, time windows and conservative title rules are a new bounded baseline, not replicas of the original search/full-text eligibility criteria. No gold labels are used for generation. Score exact DOI matches only; separate known included recovery, precision among matched labels, match coverage and unlabelled returned records. Missing DOI labels are not false negatives for the DOI-resolvable denominator; do not extrapolate measured recovery to all original papers or precision to unknown discoveries. The source CSVs include records without DOI identifiers: 19 of 33 included rows for Abgaz, 5 of 46 for Lewowski, and 32 of 39 for Brons. Thus the only defensible known-included denominators are 14, 41 and 7, respectively. No outcome-based sample replacement, accuracy threshold, or auto-tuning.

This additional external check evaluates discovery and preliminary screening, not claim entailment on original full PDFs or the complete final synthesis. It does not remove the separate need for genuinely independent full-text gold in the five-domain experiment. It is possible to continue engineering a usable expert system while reporting that scientific limitation.

### Experimental ranked citation discovery (protocol v3)

The optional `agentstudio-slr-protocol-v3` protocol adds a `citation_budget`
(integer 0–50). Database rows plus citation candidates must total at most 150;
explicit DOI seeds retain their separate cap of 20. Set the budget to zero to
disable citation expansion. V1 and v2 remain unchanged. The browser exposes
this as an opt-in setting; a live model is not required.

One backward citation hop uses the registry-verified Crossref reference lists
of at most eight preliminarily eligible, lexically ranked discovery records.
It inspects at most 300 references per anchor, skips unusable DOIs and unsafe
reference titles, ranks by declared title-term and query-token overlap, and
interleaves anchors. An absent reference title is not an exclusion. Each
new DOI is independently resolved, and the same preliminary screening rules
apply. The ledger records the anchor DOI, metadata response SHA-256, and
zero-based reference index; actual selected counts and underfill are visible.
This is not exhaustive citation chasing or independent eligibility assessment.
Results depend on deposited reference coverage and may be biased toward highly
cited, older records. Title affinity prioritizes retrieval, not final inclusion.

The Equal-budget citation discovery experiment compares 75 Crossref database
rows with 50 Crossref rows (17/17/16) plus 25 citation candidates on the
same three pinned public SYNERGY sets, without DOI seeds. Labels are opened
after execution; target-review anchor use is reported as a contamination flag.
Unknown labels remain unknown. Actual row counts, known included recovery,
retention after title rules, and label match coverage are reported. This
reuses previously inspected datasets, so it is an exploratory comparison,
not independent held-out scientific validation. Do not claim improvement
until measured; neither arm is exhaustive.
