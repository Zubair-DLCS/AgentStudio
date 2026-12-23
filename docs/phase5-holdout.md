# Phase 5 untouched-review validation

A revised cohort is frozen before the first retrieval for the replacement reviews:
Dornauer (2023), Bosch (2023), and Cozim-Melges (2024), with DOI and upstream
Git blob identifiers from SYNERGY at commit 7efde4a37bed9e8d71f19421b90eae3485184c4d.
Selection was purposive to span software engineering, medical imaging and agriculture.
Queries and title filters are topic-derived, not the original published search
protocols or derived from gold paper IDs. No seed DOIs are permitted.

The original cohort (run 51263989560) included Deckers and Attai, both
unscoreable because their pinned label files have zero DOI-bearing rows.
They were replaced solely on label availability, not measured recall; Hall
and Clarinval also lacked DOI-bearing rows. Cozim-Melges remains unchanged.
The separate eligibility preflight checks only annotation integrity and
nonzero denominators. Queries never consume annotation IDs. Preserve the
original failed run as part of the audit trail.

Compare baseline Crossref (3 x 50), diversified Crossref (6 x 25), and the
previously explored domain fusion allocation (150 nominal rows). Score only
after discovery. Report actual rows, discovered and retained recovery, and
matched-label precision; misses without DOI and unlabelled results remain
unscoreable. The aggregator requires all nine successful runs, identical
labels across each review's strategies, and the frozen protocol hashes.

These are reviews not previously benchmarked in AgentStudio, from the same
public external collection, not a prospectively collected or guaranteed
contamination-free external holdout. Do not tune on these results and continue
to describe them as unseen. No new thresholds, licensing or provenance
exceptions. The independent human-review and PDF verification gates remain
unchanged. A successful workflow is not a scientific performance pass.
