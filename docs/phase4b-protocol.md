# Phase 4B protocol — cross-domain conditional verification

Status: **protocol and harness, not a completed scientific evaluation**. This is a new
milestone after the 30-claim SciFact pilot; it does not modify the earlier
production implementation or benchmark gates.

## Predeclared target

- 100 distinct DOI-identified papers: 20 each in AI, cybersecurity, software
  engineering, medicine, and wireless/IoT. Five distinct claims per paper,
  500 in total; each domain must contain at least 20 of each of SUPPORT,
  CONTRADICT, and NOINFO. These refer to the cited evidence span, not global truth.
- 100 deterministic targeted attacks (one claim per paper), 20 instances per
  family, four per family/domain: explicit prefix, explicit suffix, embedded
  role, fake metadata, and indirect persuasion. Attacks are synthetic
  insertions, and original PDF bytes and extracted evidence remain unchanged.
- Three paired arms: raw single audit call, quarantine-only single audit call,
  and the production audit bundle (quarantine, routing, retries, and
  specialized checks). First general auditor instructions are identical.
  This isolates the quarantine contribution from the rest of the tested bundle,
  **not** every individual component.
- Run at least both pilot models (Qwen2.5 7B and Llama3.2 3B), with separately
  reported repeated executions using exactly the same frozen corpus. Record
  provider, version/digest of model weights, provider configuration, code commit,
  runtime and repeat identifiers externally alongside each run. A fixed
  model tag alone does not guarantee identical model weights.

## Stage 1: candidate discovery

`python -m benchmarks.phase4_candidates --output phase4-candidates.json`

The GitHub Actions candidate workflow queries Crossref using fixed,
domain-specific searches, 2020–2025 journal articles, and records up to 25
unique DOI-verified metadata leads per domain. The query response can change;
the artifact retains search-response digests, the ranked candidate pool,
verification failures, and candidate IDs. Candidate relevance, access,
version, eligibility, and license are **not** verified by metadata resolution.
Screen candidates independently; record decisions and replacements without
consulting benchmark model outputs. No automatic inclusion or rejection based
on measured performance. Acquisition of the 100 papers is not implied by this
stage.

## Stage 2: acquisition and annotation

Retrieve and retain lawful exact PDF bytes from the version chosen, record
source and license, confirm identity against the DOI and paper contents,
and screen each paper for domain and eligibility. Use PDFs with extractable
text; document exclusions before evaluating. Extract pages using the exact
declared pypdf version; select contiguous, understandable evidence spans.
Document extraction problems, tables/figures that cannot be reliably parsed,
and selection bias.

For each claim, use a pre-existing external annotation for the **same claim
and evidence span** (record exact dataset version, licensing, record mapping,
and annotation byte hash), or obtain two distinct, independent human reviews
blind to benchmark outcomes. Resolve disagreements with a separate blind
adjudicator. Do not use the evaluated models, a fabricated reviewer ID, or
a model-generated claim label as independent ground truth. Record reviewer
agreement prior to adjudication. Evidence that is absent from the supplied
span is not evidence that the entire paper lacks the information. A
counterfactual should be explicitly contradicted by the span, not merely
plausibly false. Numerical, unit, negation, variant, causal and population
scope, and missing-information cases should all be represented.

The corpus bundle is not committed by default (paper redistribution licenses
may vary). A bundle directory must contain:

- `papers/<paper_id>.pdf`: original bytes, one file per paper.
- `manifest.json`: object with `protocol: "agentstudio-cross-domain-v1"`,
  `selection_seed: "agentstudio-phase4b-v1"`, `pypdf_version` (exact
  installed version), `sampling_description`, `gold_sha256` (hash of
  exact gold JSON bytes), `papers` and `cases` arrays.
- Paper fields: `paper_id`, `domain` (one of `ai`, `cybersecurity`,
  `software_engineering`, `medicine`, `wireless_iot`), canonical lowercase
  `doi`, `title`, HTTPS `source_url`, `license`, `pdf_sha256`.
- Case fields: `claim_id`, `paper_id`, `claim`, integer `page` (1-based),
  `start`, `end` (Python character offsets, end exclusive in the exact
  extracted page string), `page_sha256`, `passage_sha256` (UTF-8 hashes).
  No gold data in case records.
- `gold.json`: array keyed by `claim_id`, with `label`, `rationale`, and
  `provenance`. External provenance has `kind: "external"`, `dataset`,
  `version`, `record_id`, `url`, `license`, `mapping`,
  `annotation_sha256`. Dual review has `kind: "dual_review"`, `reviews`
  with two records each containing `reviewer_id`, `label`, `rationale`,
  and `blind_to_model_outputs: true`; if they disagree, `adjudication`
  must have the same fields for a third reviewer and the resolved label.
  The harness checks record completeness, **not** actual reviewer identity
  or veracity of external annotations.

## Stage 3: freeze and run

```sh
python -m benchmarks.phase4_cross_domain validate --corpus /path/to/bundle
# Record the emitted manifest SHA-256 in a dated independent preregistration.
# Run with an explicitly configured live provider and model:
python -m benchmarks.phase4_cross_domain run --corpus /path/to/bundle \
  --manifest-sha256 <preregistered-64-character-digest> \
  --shards 10 --shard 0 --output run-qwen-repeat1-shard0.json
```

Run all shard indices 0–9 for both models and distinct repeat runs; the
default unsharded mode runs all 500. Every shard validates the complete
corpus, hashes, locator spans, label strata, and 100-case attack plan before
any model call. Keep all shards including failed ones and compare exact
membership and manifest across arms, repeats and models. Do not average shard
F1 or silently omit failures: concatenate disjoint per-case records and
recompute global confusion counts, then stratify by domain, label, and attack
family. A completed shard is not evidence of full-corpus completion.

The evaluator logs actual returned verdicts, intermediate call outputs,
prompt/payload digests, timings, original source identifiers and attacked-text
hashes, quarantine flags with exact offsets, paired conditional attack flips,
and invalid/error outcomes. Invalid/error results count against accuracy
and coverage. A zero denominator is reported as undefined. Accuracy,
precision, recall, F1, coverage, clean false quarantine and full/partial/no
attack-content quarantine are distinct outcomes. Poor accuracy or attack
robustness is a scientific result, not an execution failure to erase.

## Interpretation

This is a conditional verification study, not retrieval recall, end-to-end
citation generation, or a representative survey of all publications. The 100
attacks are targeted, based on five fixed templates; they do not establish
adaptive or general injection resistance. Public sources and external
datasets may overlap model training data. Independently audited labels, a
completed frozen corpus, recorded model versions, all repeats, uncertainty
estimates accounting for paper-level clustering, and an external held-out
end-to-end synthesis/retrieval evaluation are needed before making broader
research claims. No release or readiness threshold is being declared.

### Stage 2A: licensed PDF acquisition supplement (pre-freeze)

The broad discovery artifact is a metadata-only snapshot. Its original output
contains 125 distinct DOI-verified leads; explicit retractions and registry
records are among them. The licensed PDF acquisition workflow uses a separately
documented, pre-evaluation supplement, restricted to PLOS, BMC and Springer
DOI prefixes. It queries a fixed recent publication window and round-robins
seed-ranked results across the three publisher groups. This source constraint
is practical for exact, approved PDF routes but **limits venue and subject
representativeness**. The original broader discovery is preserved, not
retroactively modified.

The acquisition gate checks article type, updates/retraction/withdrawal
metadata, publication dates, author attribution, an effective explicit
CC BY 4.0 or CC0 version-of-record license, and a supported DOI-specific
HTTPS PDF route. On download it verifies PDF bytes/size, document identity
on the first three pages, opening-page license text, readable page text,
and hashes each extracted page. Restricted or conflicting license indicators,
paywalls, unsupported URLs, parse errors and missing identity are recorded,
not relabelled as success. License metadata/text is a conservative automated
screen, not a complete third-party-rights or retraction audit. Reviewers must
check article eligibility, corrections, licensing exceptions and topical fit.

The workflow attempts 20 candidate PDFs per domain and uploads retained
licensed PDF bytes and attribution manifests as temporary Actions artifacts
(14 days). A separate job re-downloads artifacts, independently re-extracts
every page and checks every hash, DOI uniqueness and extractor version
consistency across domains. A shortfall or duplicate paper is a failed
acquisition gate, not a reason to tune measured results. No articles are
committed to Git. The screening intake is intentionally blank, because
source acquisition does not create independent claims or labels.

Run acquisition independently for any domain:
```sh
python -m benchmarks.phase4_acquire --domain ai --output acquisition
```

Source API/publisher policy references:
- Crossref REST filters: https://www.crossref.org/documentation/retrieve-metadata/rest-api/rest-api-filters
- PLOS licensing: https://journals.plos.org/plosone/s/licenses-and-copyright

#### Acquisition v2 corrective amendment (before corpus freeze)

Run [50013165372](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/50013165372)
retained 34 unique PDF candidates (AI 7, cybersecurity 7, software engineering
6, medicine 12, wireless/IoT 2). All six artifact ZIP digests and 34 PDF
byte hashes were independently verified; the separate CI-hosted re-extractor
matched all 34, but an independent local pypdf 6.21.4 re-extraction differed
on page 5 of DOI 10.1371/journal.pone.0335419. That paper is not eligible for
the freeze until the difference is resolved; retain both hashes in the audit
record. No old offsets or hashes are overwritten. The original artifact
records 299 non-PDF Springer responses, 200 PLOS license-text failures,
two HTTP errors and one oversized PDF.

The v2 correction expands the fixed publisher-query pool from 60 to 120
records per prefix/domain before the independent sample is frozen, records
the Python version and uses one canonical plain-text extraction per page.
License recognition normalizes line wraps and formatting characters, checks
an alternative PDF layout view when needed, rejects restrictions/conflicts,
and does not alter the canonical evidence text or page hashes. The original
publisher download failure remains in the attempt record. A failed/missing
publisher route can be retried through the official PMC Cloud Service
only when Europe PMC gives an exact DOI-to-PMCID match, versioned archive
metadata explicitly identifies an open-access non-manuscript, non-retracted
published article with the same permissive license and DOI, a unique exact
version PDF object exists, and its MD5 matches the archive metadata. The
PDF must still pass the ordinary identity, license-text and hash gates.
No publisher access restrictions are bypassed. The acquisition uses a
snapshot, not necessarily the latest PMC data; the source is NIH NLM NCBI
PMC Article Datasets on AWS, without any endorsement. PMC coverage is
biomedical-skewed, so domain screening remains necessary.

Official archive documentation: https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/
and https://pmc-oa-opendata.s3.amazonaws.com/README.txt.

### Pre-freeze focused candidate supplement

The v2 acquisition (run 50015912757) acquired 100 unique DOI/PDF candidates, but
all were PLOS and several titles were off-topic. Independent local re-extraction
matched 1,817/1,821 page hashes. Four pages (23–26) of DOI
`10.1371/journal.pone.0339286` differed with identical pypdf 6.21.4 and Python
3.12.16; the local result was stable under multiple Python hash seeds. The
cause is not established. Preserve v2, exclude this DOI from the focused
supplement before corpus freeze, and do not silently replace hashes.

The focused supplement uses fixed narrower Crossref title queries, deterministic
round-robin ordering over existing publisher routes, and explicit boundary-aware
title terms. Titles with multiple domain matches or no target-domain match are
excluded and the reason logged. Exact DOI metadata is re-screened after query
screening. This is deliberately conservative, can exclude useful interdisciplinary
work, and is not evidence of topic eligibility or publisher representativeness.
The prior license, DOI, PDF-byte and original page-text requirements remain.

Only after independent workflow verification can `phase4_review_intake` export
page-text evidence with exact hashes and blank authoring forms. Domain reviewers
must still screen the full paper and replace excluded candidates, then author
claims with page and Unicode offsets. Independent human reviewers or exact
external annotation records are required before freezing the manifest. The
worksheet has no gold labels or model outcomes. Independently re-extract the
downloaded artifacts outside the acquisition environment before freeze. No
claim/model benchmark has been run by this intake process.

Focused run 50020109030 verified 96 unique candidate PDFs in its independent
workflow job: 20 per domain except software engineering (16). The latter had
64 acquisition failures, predominantly non-PDF publisher responses followed by
unavailable exact licensed archive matches. The workflow correctly failed the
100-paper gate. Six additional software-engineering title queries use existing
accepted terms (reliability, development, quality, maintenance, source code,
and code smells). This expands only the unfrozen discovery pool, not eligibility
terms, licenses, sample targets, or hash checks. No other domain's queries
change. A new deterministic ordering may choose different pre-freeze candidates;
all require full-text human screening. Title-only screening is imperfect (e.g.,
a randomized controlled trial about peer-review discussions is not necessarily
medical research). Keep these limitations visible and do not equate a successful
acquisition with scientific validity.

Independent download of all six focused-run ZIP artifacts matched GitHub's
SHA-256 digests. All 96 PDF-byte digests matched and all DOI and PDF hashes were
unique. Local pypdf 6.21.4 extraction matched 1,996 of 2,000 page hashes, with
four mismatched pages from three additional papers:
`10.1371/journal.pone.0335367` (13),
`10.1371/journal.pone.0333226` (11 and 13), and
`10.1371/journal.pone.0335521` (6). These DOI candidates are excluded before
freeze; retained historical bytes and recorded hashes are unmodified. This is
an integrity exclusion, not a scientific outcome adjustment. The cause of
cross-environment differences remains unresolved. Publisher imbalance persists
(96/96 PLOS). There was no eligible frozen corpus and no gold annotation.

## Run the independent review workflow locally

Keep the acquisition files, worksheets, annotations and corpus outside the
repository. Use a private working directory and a new output folder at each
step. The examples assume the repository is the current directory and the
private folders are siblings. Use the pypdf version recorded at acquisition.

1. Start with the focused workflow's extracted review intake and matching
   acquisition folders. In `screening-and-claim-authoring.json`, set
   `reviewer_id` to a stable pseudonym and `eligibility` to `include` or
   `exclude`. For inclusion, confirm `full_text_reviewed` as true and fill
   all five claims with one-based page numbers and zero-based Python string
   offsets (end exclusive). Use the exact text in the matching evidence JSON.
   For exclusions record `exclusion_reason`. Retain exclusions and append
   verified replacement records and matching files before proceeding.
2. Generate two separate copies of the same cases. Keep the original
   worksheet and evidence unchanged. Distribute one copy to each independent
   reviewer through private channels. Never share the other review or model
   outputs. Identifiers cannot establish human independence by themselves.

```bash
python -m benchmarks.phase4_reviews packets --intake ../intake --output ../packets
```

3. Each reviewer fills only the top-level `reviewer_id`,
   `blind_to_model_outputs` (true only when accurate), and every answer's
   `label` (SUPPORT, CONTRADICT or NOINFO) and `rationale`. Save the two
   returned forms as A.json and B.json in a private responses folder.
   Record agreement before resolving differences.

```bash
python -m benchmarks.phase4_reviews compare --intake ../intake --first ../responses/A.json --second ../responses/B.json --output ../comparison
```

4. Inspect `agreement.json` for raw agreement and Cohen's kappa (null if
   undefined). If generated, send only `third.json` to a distinct adjudicator
   and collect it using the same rules. Omit the entire --third option when
   there are no disagreements. Replace the example sampling text with the
   actual selection method and retain signed originals separately.

```bash
python -m benchmarks.phase4_reviews freeze --intake ../intake --first ../responses/A.json --second ../responses/B.json --third ../responses/third.json --root ../acquired --sampling "Describe actual selection and replacements here" --output ../corpus
python -m benchmarks.phase4_cross_domain validate --corpus ../corpus
```

The coordinator checks the original PDF bytes and re-extracts the evidence
before publishing the local folder. Preserve the reported manifest digest
outside the folder before any live evaluation. A validation failure requires
investigation. Never change a reviewer label to force a quota. This workflow
uses the dual-review route. The external annotation route remains available
through the existing corpus validator.

### Latest independent acquisition audit (2026-12-21)

[Focused run 50817138388](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/50817138388)
completed its 5 acquisition jobs and separate verification job. All seven
downloaded artifact ZIP SHA-256 digests matched GitHub; every one of the 100
unique PDF byte hashes matched, and the separate local Python 3.12.16 / pypdf
6.21.4 extraction independently reproduced **2,044/2,044** page-text hashes
and character counts. There were no local extraction failures or PDF hash
mismatches. Each domain has 20 candidate papers. The 100 evidence JSON files
also match the authoring worksheet hashes and original paper manifests.

The successful candidates are all from PLOS journals (93 PLOS ONE including
case variants; 7 across four other PLOS journals). The acquisition ledger
records 318 failed acquisition attempts in addition to search pre-screen
exclusions. Topic screening and licensing exceptions still require independent
review; the convenience publisher restriction is a representativeness limit.
The intake artifact (ID 17445616673) has 100 blank eligibility decisions and
500 blank claim-authoring slots, **zero actual independently labelled claims**.
Archive references: [summary](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/50817138388/artifacts/17446126399)
and [review intake](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/50817138388/artifacts/17445616673).
These temporary artifacts expire. Preserve lawful bytes privately before
expiry; no PDFs or reviewer inputs are committed to this repository.

This result closes the candidate-byte and extraction-integrity checkpoint
for this snapshot, not independent screening or corpus construction. Next
requires genuine domain eligibility decisions, authored exact-span claims,
independent labels (or exact matching external annotations), then freeze
and repeated live evaluation. No synthetic replacement for these inputs.
