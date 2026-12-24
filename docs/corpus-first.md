# Corpus-first review (experimental)

Use the corpus workspace instead of treating a handful of API search results as the review universe. Import complete, licensed bibliographic exports from the databases declared in a review protocol, or execute bounded, explicitly authorized provider searches. Provider collection is optional; no provider response grants full-text rights. The existing evidence, provenance and acceptance gates remain unchanged.

## API

- POST /research/corpus/import?fmt=csv&source=...&question=... with raw UTF-8 CSV bytes (title, abstract, optional doi), or fmt=ris.
- POST /research/corpus/collect with JSON sources (provider: Crossref, Europe PMC or OpenAlex; query; years: [start,end]; pages), question, allow_external: true.
- GET /research/corpus/{token}/next?limit=20 ranks the remaining documents; no automatic exclusions.
- POST /research/corpus/{token}/decision with record_id, integer label (0 or 1) and reason.
- GET /research/corpus/{token}/audit returns corpus hashes and reviewer decisions.
- POST /research/corpus/{token}/followup with selected positive DOI record_ids and an existing review protocol yields a validated seed protocol for the existing independent evidence acquisition pipeline.
- DELETE /research/corpus/{token} deletes the local workspace.

Keep the bearer-like token private. Use only in a trusted deployment; do not put tokens in shared logs. Use the existing review workflow for licensed PDFs and evidence verification. Imports are capped at 20,000 records and 30 MB, and first occurrence of an exact DOI is kept with duplicate row accounting. DOI-less records are not fuzzy deduplicated. Filtering, screening and source exhaustion are not proof of complete discovery. This is a server API, not a replacement of the existing visual workflow UI.

## External screening comparison

Frozen corpora from [ASReview's published evaluation](https://github.com/asreview/paper-asreview/tree/4281b4d6f842c0ba028015a81c0bbe7863bc1d69/Simulation/Data): Hall (8,911 records/104 positives), PTSD (5,782/38), Kwok virus (2,481/120). Each source byte hash, row count and positive count is checked. No benchmark labels enter the ranker outside two disclosed oracle-drawn prior decisions and sequential simulated labels. ASReview 1.6.6 is run as an actual baseline (NB/max/double/TF-IDF); both adaptive approaches receive identical starting decisions and batch size 20. BM25 and query-only ranking are additionally reported. Three fixed trials, seeds 17, 42 and 123, report recall at 10%, 20% and 50% screened, and work saved over random sampling at 95% recall (WSS@95). This is screening conditional on supplied candidate records, not a prospective independent test of global discovery. The corpus and queries are development choices, not a new held-out validation set. It does not replace the existing scientific acceptance gate.
