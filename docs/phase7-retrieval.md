# Post-release scientific validation repair (proposed)

The frozen 2026-12-23 comparison on Adamo, Donners and Kapuka
remains unchanged. Its [failed execution](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/51272999202)
is part of the evidence. Do not replace a zero-denominator cohort with a
success or tune queries on those labels. The updated harness writes a
structured failure artifact for unscoreable annotations and exits nonzero;
all three cohorts must still be scoreable and complete for a successful
execution. A new holdout requires an independently justified, pinned and
preregistered protocol selected before retrieval results are inspected.

Semantic Scholar requests now have bounded, slower pacing and retries,
respect Retry-After, and stop on cooldowns beyond the allowed budget.
The frozen matrix runs serially. A valid optional API key may be configured
privately by the owner; never publish keys. This does not imply an API
quota will be available. Provider failures retain their failed status.

## Exploratory field comparison
On the three already evaluated Phase 5 development reviews, compare
Crossref query.bibliographic against query.title, with exactly the same
topic-derived queries, date filters, screening rules and nominal 150-row
budget per arm. Exact DOI lookups are shared and preserve existing
screening and identity verification. Record actual rows, unmatched and
unknown DOI labels, verified and retained recovery, response hashes and
incomplete searches. Public labels are used only for scoring. No
threshold or claimed improvement applies until results exist, and any
improvement requires a separate held-out evaluation.

## Remaining independent work
Use privately retained licensed PDFs and the blank authoring intake;
have domain experts perform full-text eligibility review and author
exact-span claims. Obtain independent blinded labels or exact external
annotations, adjudicate conflicts, independently recheck hashes and
freeze the corpus. No generated reviewer identities or model labels are
substitutes. Preserve PDF licence and provenance gates.

## Prospective separate comparison (frozen before execution)
The new `phase7_holdout.py` cohort is separate from all earlier Phase 5–7
retrieval reviews. It includes three publicly available, scoreable published
study-selection datasets, with counts determined in the preflight only:

| Domain | Pinned review | Unambiguous included DOI | Excluded DOI |
|---|---|---:|---:|
| Information systems | Ali_2024 | 106 | 1924 |
| Medicine | Appenzeller-Herzog_2019 | 15 | 1446 |
| Environment | Viguie_2020 | 292 | 4951 |

The source commit, Git blob, SHA-256, counts, and topic-derived query plans
are fixed in the module. The two search fields use the same three 50-row
queries, date range, rules and exact registry verification. All six search
lanes and exact registry lookups must complete for each execution; unknowns
remain unknown. Report every cohort and arm, including negative findings,
with denominators, actual rows and missing metadata. This is a bounded
metadata-only comparison, not an exhaustive SLR, hidden label set, full-text
benchmark or replacement for the failed final acceptance gate. No data from
the new cohort will be used to tune these plans after execution.
