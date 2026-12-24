# Corpus-first literature review (experimental)

The primary literature-review path is the **Literature Review Expert** workspace. Complete, authorized bibliographic exports from databases declared in a review protocol are recommended (CSV or RIS). Multiple exports are accepted, each original byte digest and row range is recorded, missing title/abstract fields are filled from exact-DOI duplicates with source-row attribution, and DOI-less records are retained separately. Conflicting nonempty fields are not overwritten. No labels imported with exports are used as feedback.

Optional live acquisition supports separately editable Crossref bibliographic/title, DBLP (computing), Europe PMC (biomedical), Semantic Scholar, public OpenAIRE and bounded keyless OpenAlex searches (optionally keyed for cursor pagination). DBLP uses its dedicated published API endpoint and client identifier; results outside the declared year are counted. Native pagination, cursor checks, HTTP response hashes, source budgets, provider errors and exhaustion are explicit. No query response guarantees comprehensive coverage; missing DOI or abstract remains visible.

## UI and API

- POST /research/corpus/import or /import-many accepts up to 10 CSV/RIS exports (30 MB combined, 20,000 rows).
- POST /research/corpus/collect executes declared provider queries with explicit consent.
- GET /research/corpus/{token}/next ranks candidates (none automatically excluded), POST /decision records reviewer labels and reasons; GET /audit provides hashes and positive records.
- Select up to 20 positively reviewed DOI records and continue to evidence verification. The protocol backend revalidates the selection against the saved corpus and records the corpus, manifest and decisions hashes in the report. No unreviewed searches can be added to a linked evidence run.
- Evidence-only mode requires no LLM, performs independent exact DOI metadata checks, and permits only supported sources with an explicit CC BY 4.0 or CC0 1.0 license (arXiv/DataCite rights or Europe PMC XML article license). No unsupported PDF or claim is fabricated. Existing full-text eligibility/quality, model-supported claims and human review safeguards remain unchanged.
- Delete the saved corpus when finished. Keep the bearer-like token private. Local trusted deployment only.

The original experimental search and systematic-review routes remain available for compatibility; the corpus workspace is recommended as the first step rather than treating a small provider result list as the review universe.

## Validation

The [published ASReview evaluation](https://github.com/asreview/paper-asreview/tree/4281b4d6f842c0ba028015a81c0bbe7863bc1d69/Simulation/Data) compares adaptive screening on Hall (8,911/104), PTSD (5,782/38), and Kwok virus (2,481/120): same source hashes, two oracle-drawn priors and three seeds, same batch size, actual ASReview 1.6.6 and BM25. This measures conditional screening, not global discovery.

The corpus end-to-end workflow reuses pinned historical public labels for business process (Ali), Wilson disease (Appenzeller-Herzog) and climate adaptation/energy (Viguie). It acquires candidates using fixed scope-derived queries without label IDs, ranks before opening label mappings, and records full-pool known DOI recall plus top 100/500 recall. Unknown candidates are not negatives. It simulates historical reviewer feedback for known records in the top 100, then attempts evidence on up to five positives without a model. Failed provider execution, below 95% known-positive acquisition (additional conservative development target), or no licensed evidence fails the workflow. Even a green result does **not** certify scientific readiness, independent full-text screening or complete global literature coverage; prior scientific gates remain in force.

OpenAlex and OpenAIRE public routes follow their [documented pagination](https://help.openalex.org/api/paging/) and [Graph API parameters](https://graph.openaire.eu/docs/apis/graph-api/research-products/). Keyless quotas and provider failures remain explicit. The expanded public-index plan was chosen after observing the Crossref-only environmental failure; subsequent results are development results, not independent holdout evidence.
