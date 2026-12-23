# Phase 6: bounded deep discovery and citation expansion

This experimental metadata-only path does not alter the production SLR
protocol, PDF licensing, extraction, human-review or scientific gates.
Three Crossref lanes start with 50 rows each; a second bounded offset page increases
the nominal search budget from 150 to 300 (hard maximum three pages).
Every DOI undergoes the existing exact metadata lookup and title/security
screen. The first two independently registry-verified rule-retained search
candidates matching both frozen topic concept groups, interleaved by search rank, seed one-hop OpenCitations backward
and forward searches. Each direction selects at most ten distinct target
DOIs sorted lexically; this is a reproducible sampling rule, not relevance
ranking. The source edge must identify the exact seed. All extra candidates
undergo the same metadata check. Missing or unsuccessful searches are
recorded as failures, never silently discarded. Query response hashes and offsets are retained. No full text or model judgment is generated.

External benchmark labels are pinned to the SYNERGY commit and scored after
retrieval. New reviews were selected for topic diversity and nonzero DOI
annotation availability, not retrieval performance. The frozen three
nested stages are first pages, all pages, and all pages plus citations.
These have differing budgets: an observed increment is not proof of
superiority at equal cost. Report raw, independently registry-verified
and retained recovery; unknown labels are not presumed irrelevant.
Published labels are imperfect and the public cohort is not guaranteed
contamination-free. No label DOI or review DOI is used as a seed.

The first run 51266986948 used cursor pagination and broad title-rule seeds; all three jobs passed yet found zero of 143 known inclusions. The corrective iteration preserves that record, uses a conventional first-page request and bounded offset pagination, and requires two topic concepts for citation seeds. It is exploratory on the now-seen cohort. No gold DOI informs either change.

Reference: https://api.crossref.org/swagger-ui/index.html (bounded offset pagination)
and https://api.opencitations.net/index/v2 (citation direction / DOI PIDs).
OpenCitations service availability and citation coverage are not guaranteed.
