# Phase 5: multi-registry retrieval and independent review

## Discovery
Protocol v3 is opt-in (CLI/API callers providing the v3 protocol); v1/v2 retain
their original behavior. Rank fusion takes the best rank in each database, so
duplicate results from a single database cannot inflate cross-database agreement.
Explicit seeds still rank first. Exact DOI verification, retraction and security
checks, eligibility rules, and all search/retrieval caps are unchanged.

The Phase 5 workflow compares Crossref-only with Crossref + Europe PMC at the
same nominal 150-row budget per review. Crossref/Europe PMC allocations are
120/30 in software engineering and 75/75 in biomedical health. OpenAlex remains
supported by protocol v2/v3 when an API key is configured, but is not part of
this no-credential comparison. Each strategy reports actual rows, discovered and
retained known-inclusion recall, matched-label precision, exclusive database
contributions, and retained recall at 20. This is a previously evaluated
development set, not a new holdout. Label files are pinned and read only after
retrieval; unknown DOIs are not treated as negatives. Completion is not proof
of recovery improvement. The domain_fusion follow-up uses topic-derived, fielded
Europe PMC queries and diversified Crossref queries, after the initial negative
comparison. It is exploratory, not an independent holdout. No new cutoff substitutes for existing scientific gates.

## Independent screening and evidence judgments
From a saved SLR execution report, generate two blank local packets:
```sh
python -m backend.phase5_review packets --mode screening --report report.json --output screen
python -m backend.phase5_review packets --mode evidence --report report.json --output evidence
```
Screening covers all records with exact registry metadata, including records
excluded by automated rules; missing metadata is reported separately. It is
title screening only. Evidence review presents the exact cited text and source
locators, not the model audit verdict. Use the existing full-text eligibility
and quality process in `backend.slr_review` and the licensed, PDF-byte-verified
100-paper/500-claim process in `benchmarks.phase4_reviews` for stronger validation.

Give each packet to a different reviewer privately. Reviewer IDs, blinding,
case hashes, judgment and rationale are required. Compare using:
```sh
python -m backend.phase5_review compare --mode screening --report report.json --first A.json --second B.json --output compared
```
If disagreements exist, a third reviewer receives only disputed cases. Resolve
with the same inputs and `--third completed-third.json` when required:
```sh
python -m backend.phase5_review resolve --mode screening --report report.json --first A.json --second B.json --third completed-third.json --output resolved
```
Omit the third argument when there are no disagreements. Repeat in evidence mode.
These outputs preserve each review, adjudication, hashes, observed agreement
and Cohen's kappa. They do not authenticate humans, validate source bytes by
themselves, certify licensing, or assert scientific readiness. Do not commit
private reviewer data. Nothing in this phase lowers Phase 4 scientific gates.
