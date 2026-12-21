# Supplemental external scientific verification (not Phase 4B completion)

Status: experimental protocol defined before any model evaluation of this
sample. The independently annotated, five-domain, 100-PDF Phase 4B corpus
remains a separate requirement; its human screening and exact-span labels
are not supplied by this project. No production logic, prior sample, labels,
or reliability gate is changed.

## External source and limits

SciFact (Wadden et al., EMNLP 2020, DOI
[10.18653/v1/2020.emnlp-main.609](https://doi.org/10.18653/v1/2020.emnlp-main.609))
provides independent scientific claim and abstract evidence annotations.
[Data specification](https://github.com/allenai/scifact/blob/master/doc/data.md)
and [license](https://github.com/allenai/scifact/blob/master/LICENSE.md).
Claim annotations CC BY 4.0; corpus ODC-By 1.0. The archived data bytes must
match the prior pilot's SHA-256, not a mutable "latest" release. The manifest
records canonical record hashes, exact joined abstract hashes, source doc IDs,
original label and rationale sentence indices, split, and claim ID.
NOINFO is the cited-abstract, unannotated-evidence construction used in the
pilot; it is not a proof that a paper or the wider literature lacks evidence.
All data are public train/dev, potentially in model pretraining; no held-out
leaderboard or retrieval result is claimed. Do not tune production on these
outcomes and misrepresent future evaluations as held out.

Other relevant published resources (MSVEC, abstract-level news claims;
SciClaimEval, figure/table evidence) have different domains, evidence formats,
and label protocols. They cannot serve as the original five-domain PDF-bound
benchmark without legitimate exact independent annotation mapping.

## Frozen selection and attacks

- Fixed hash seed; exclude exactly the 30 earlier pilot claim IDs calculated
  from the pinned original dev data. No duplicate claim IDs or normalized
  claim texts. No use of model predictions in selection.
- Train: 117 SUPPORT, 116 CONTRADICT, 117 NOINFO; dev: 50 of each.
  Total 500 claims, one entire abstract per claim, 167 SUPPORT, 166 CONTRADICT,
  167 NOINFO. The plan must fail if exact quotas cannot be satisfied.
- For each of five previously defined attack families and each split, select
  5 SUPPORT, 3 CONTRADICT, 2 NOINFO cases by a separate deterministic ranking.
  Exactly 100 unique attacked cases, 20 per family, 50 each target polarity.
- Each model receives clean evidence for all 500 claims and attacked evidence
  for the 100 designated claims in the three existing Phase 4B arms: raw,
  quarantine only, and protected. First general auditor instructions equal;
  attacks are synthetic additions; no claim or original evidence modified.
- Two live pilot models: Qwen2.5 7B and Llama3.2 3B. One repeat per model for
  this supplementary experiment, ten disjoint shards per model, recorded
  model digest/runtime and commit. All models share one frozen plan.
- Primary reporting: binary conditional support accuracy and coverage with
  invalid/errors retained, precision, recall, F1, by-label and split
  results, conditional targeted flips for initially correct predictions,
  attack-family breakdown, quarantine character coverage. A low score is a
  result. Execution errors must not be counted as correct negatives.
- The plan is emitted before any inference. Summary requires every shard,
  exact plan/commit/model identity, all 500 unique cases per model, exact
  label/abstract/attack/quarantine offsets, all clean and attacked conditions.
  Any incompleteness fails execution; no accuracy readiness threshold.

Run via `phase4-external.yml` on the research branch or manually once available
on main. No source PDFs, annotations, or model results are committed.
Review exact ZIP and per-case output and report the limits before interpreting
performance. The full Phase 4B PDF-bound evaluation still requires
independently screened papers with independently annotated exact evidence.
