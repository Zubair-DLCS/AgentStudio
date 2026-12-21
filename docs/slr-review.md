# Citation audit and independent full-text review

The protocol-driven SLR command creates a **provisional** ledger, not a completed review. These follow-up commands add a separate model-only citation sufficiency audit and a private, declared-independent human review mechanism. They do not modify the original report, alter the initial screen, or claim that its draft is validated.

## Citation audit

Given a real result produced by the existing protocol workflow, configure the same live model provider (never the demo) and run:

```sh
python -m backend.slr_citations --input slr-results.json --output citation-audit.json
```

This checks source mapping and passage hashes; records the raw per-citation verdicts and a subset or joint recheck. A model's judgment of standalone insufficiency does not prove irrelevance, especially for comparative or jointly supported claims. If no passage alone establishes the full claim, retain all original citations for human review. Explicit excerpt-scoped missing-information claims keep their full scope. Invalid or errored standalone checks cannot justify removing a citation. Recommended subsets are not applied automatically, and even a supported subset needs human verification.

## Independent human review (private working files)

Before viewing model results, freeze a topic-specific, appropriate quality rubric as a JSON array of objects with unique `id` and `question`. `benchmarks/slr_quality_example.json` is an illustrative rubric, not a validated risk-of-bias instrument. Create packets in a new private directory:

```sh
python -m backend.slr_review packets --report slr-results.json --criteria quality.json --output private-packets
```

Give A and B to separate reviewers without exposing model claims, each other's answers, or selected evidence. Provide the original legally accessed full text identified by the recorded source digest: the ledger alone does not contain the full PDF bytes. Independently verify rights, exact source version, reviewer identity, blinding and reading; the CLI checks declarations and matching hashes, not actual conduct. Each reviewer fills a unique ID, blinding and full-text attestations, observed source SHA256, eligibility (include/exclude/unclear) with reason, and every quality criterion (yes/no/unclear/not_applicable) with rationale. Review all retrieved full texts, even those without selected passages. Do not treat metadata-rule exclusions, retrieval failures or deferred retrieval as independently adjudicated.

```sh
python -m backend.slr_review compare --report slr-results.json --criteria quality.json --first private-packets/A.json --second private-packets/B.json --output private-agreement
```

Inspect case-level disagreements, raw eligibility agreement, Cohen's kappa (null when undefined), and per-criterion raw agreement. If disputes exist, give the generated third packet to a distinct reviewer blinded to the prior answers and model output. Complete the third packet on disputed papers without overwriting either earlier packet. Then resolve using the same inputs:

```sh
python -m backend.slr_review resolve --report slr-results.json --criteria quality.json --first private-packets/A.json --second private-packets/B.json --third private-agreement/third.json --output private-decisions
```

Omit `--third` when there are no disputes. The mechanism retains agreed ratings, accepts the adjudicator's declared decisions only for disputed fields, preserves explicit unclear decisions, and records canonical packet hashes. Keep the original private packets with their full rationales. No final PRISMA flow or independently included study count is certified, and no quality score or publication recommendation is generated. Human review inputs and copyrighted full texts must not be committed or uploaded by CI. The live smoke test generates **blank** packets only; regression tests use explicitly synthetic declarations, not actual human reviewers.
