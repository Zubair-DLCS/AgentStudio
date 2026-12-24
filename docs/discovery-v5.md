# Discovery v5 — prospective redesign (experimental, not release-ready)

## Rationale
The previous fixed 150-row metadata searches have repeatedly missed most
published-review included studies. Provider rate limits also made federation
incomplete. Search execution success was not evidence of high recall.
This new path removes the tight coupling between search rows and exact
registry calls; it is deliberately opt-in, not a silent change to v1–v4.

## Workflow
1. Researcher provides two or three topic concept blocks (one to four synonyms
   per block), a domain, and the existing eligibility criteria. The plan is
   validated and hashed before retrieval. No model interprets external text.
2. Compile deterministic title/bibliographic variants for Crossref, native
   DBLP queries for computing, and AND/OR title/abstract queries for Europe PMC
   in medicine, environment and general domains. Europe PMC is not a complete
   environmental index; coverage limitations are reported. No API keys are
   assumed. Semantic Scholar is not required in this separate strategy.
3. Interleave up to eight lanes and three 50-row pages (at most 1,200 nominal
   search rows), stop on actual exhaustion or error, and retain provider,
   search parameters, rank, response hash, and duplicate provenance. Crossref
   offsets and DBLP offsets are bounded; Europe PMC uses its returned cursor.
   A repeated page or missing required cursor is a failure.
4. Deduplicate by normalized DOI and prioritize by concept coverage and
   reciprocal-rank fusion, one best rank per registry. Raw candidates are
   never marked eligible by ranking. Verify up to 60 unique DOIs independently
   using the existing exact metadata, identity, retraction, and title gates.
5. From up to three verified topical primary papers (not review-like titles,
   nor explicitly blocked graph DOIs), collect up to 25 DOI-bearing backward
   references per seed from exact Crossref metadata. Check source identity;
   add provenance and verify up to 20 new candidates. Unverified records and
   missing metadata stay in the ledger. Forward traversal and non-DOI title
   matching are not implemented in this version.
6. Return the candidate ledger even on partial failures. A verified candidate
   may be selected for a normal, seed-only v1 follow-up protocol (max 20);
   that pipeline independently rechecks exact metadata, PDF licensing,
   evidence, and provenance. No candidate is automatically a human-included
   study. No PDF or model call occurs in v5 discovery.

Use `python -m backend.discovery_v5 --plan plan.json --output result.json`
or the metadata-only streaming API `POST /research/protocol/discovery-v5`
with `{"plan": plan, "allow_external": true}`. The plan schema is defined
in `backend/discovery_v5.py`; the frozen benchmark plans are examples.
`POST /research/protocol/discovery-v5/followup` accepts a returned report
and explicit list of selected DOIs and returns the existing seed protocol.
The discovery endpoint shares the workspace run lock, streams the ledger,
and does not yet have a dedicated browser interface or durable v5 session
storage. Existing review sessions and their database remain unchanged.

Registry documentation: [Crossref REST API query and pagination](https://community.crossref.org/t/ticket-of-the-month-march-2022-getting-started-with-rest-api-queries/2587),
[Europe PMC REST](https://europepmc.org/RestfulWebService),
[DBLP search API](https://dblp.org/faq/How+to+use+the+dblp+search+API.html).

## Scientific protocol (frozen before new live runs)
Public SYNERGY annotations from the pinned upstream commit are checked against
both Git blob and SHA-256 and their preflight DOI counts:

| Cohort | Domain | Unambiguous included DOI | Excluded DOI |
|---|---|---:|---:|
| Sanchez-Acedo 2023 | Computing / immersive journalism | 41 | 353 |
| Wolters 2018 | Medicine | 14 | 3367 |
| Low 2023 | Agriculture / environment | 80 | 1112 |

Other screened cohorts were unscoreable: no unambiguous positive DOI labels
for Chakraborty, Clarinval, Zakeri-Nasrabadi 2023a, or Verdugo-Castro; Alunno
had only 4 included DOIs and was not selected. Cohort choice was based on
domain and scoreability, not live search results. Public review topics,
not gold DOI identities/titles, define query plans. The target source
review DOI is explicitly blocked from graph expansion to prevent using
its own bibliography. Public annotations are not secret and may be incomplete.

Report baseline three 50-row bibliographic queries, v5 first three
50-row lanes (same nominal budget; actual rows reported), all v5 search
pages, graph-augmented pool, verified and retained recall separately.
Do not attribute larger-budget improvement solely to algorithm quality.
Unknown labels are not exclusions; non-DOI and conflicting labels remain
outside the denominator. Re-run reproducibility means identical frozen
protocol and source hashes, not identical changing live-provider rankings.
No previous acceptance gate is replaced. The 500 independent human
full-text evidence labels remain outstanding.

## V5.1 failure investigation and follow-up (23 December 2026)
The original v5 results are preserved at commit
`9bd3d47375dd09cc5ab1738ba5c9d5a20f97d785`. In that live run,
the 150-row baseline found 1/135, expanded search found 4/135,
and backward citations provided zero additional positives. One computing
job was incomplete: both DBLP queries raised JSON decoding errors and one
exact metadata lookup was unavailable. The other two jobs completed.
Successful job execution was not sufficient scientific recall.

### Benchmark provenance and scope
The upstream pinned composition scripts link to the original public
screening data: [Sanchez-Acedo Zenodo](https://zenodo.org/records/7973865),
[Wolters included RIS](https://osf.io/hy8qe/),
and [Low supplementary data](https://zenodo.org/records/10468688).
The label files have 61, 19 and 80 included *rows*, respectively.
The scoreable DOI sets are 41, 14 and 80 after removing missing and
conflicting identifiers. They are not exhaustive original search
universes; the source review search engines, dates, and original decisions
cannot be inferred from this normalized ID-only dataset. No denominator
is silently altered because a provider cannot recover a DOI.

The separate `benchmarks.discovery_index_audit` script enumerates all
135 unambiguous DOI positives against exact Crossref registration, dates,
types, title and deposited abstract concept coverage, and a deterministic
sample of up to 12 title-based lookup probes per cohort. The computing
sample is also probed in DBLP. Those exact known-title searches are
explicitly oracle diagnostics rather than genuine discovery. The artifacts
are never imported into the production engine, and failure to recover a
known title in the first ten rows is not proof of index absence.
Original source files are linked, not independently adjudicated again.

### Repairs
- DBLP announced its new automated API host on 16 December 2026.
  Migrate to [the documented v1 publications route](https://blog.dblp.org/2026/12/16/introducing-our-new-dedicated-home-for-automated-api-access-to-dblp/)
  and identify the application consistently. Keep one-second request
  spacing, strict JSON shape and bounded retry; never bypass the old
  website's firewall or count HTML as results.
- Each live page records status, content type and a content hash so
  malformed responses are distinguishable from HTTP throttling.
- Topic-only and alternate concept lanes reduce the requirement that
  outcome words occur in every title. A separate rank-based diversity
  queue uses half the initial verification capacity to cover search lanes
  rather than concentrating on two-block title matches.
- Preserve the 150-row paired budget, 1,200-row ceiling, exact metadata
  and citation limits, hash plan and compiled lanes, and retain
  missing metadata failures. No labels or known titles enter retrieval.

The re-run uses the same three public cohorts. This is an exploratory
development re-evaluation, not another independent holdout. An untouched
prospective study remains necessary before any readiness claim.

### Source-method correction (separate v5.2 development comparison)
The original Sanchez-Acedo article, Section 2.2.1 and Tables 2–5,
documents bilingual title searching in November 2022 across Scopus,
Web of Science, and Google Scholar and explains why very broad VR/AR
terms were rejected. The original Low article, Section 2.1, describes
broader system-design searches and admits review articles as well as
primary articles. These differences explain why a naive title-keyword
benchmark is not an exact reproduction of either review. Neither
source's proprietary index is available to AgentStudio.

A separately versioned source-method experiment uses a bounded
English/Spanish concept subset, a year-level approximation to the
computing date window, and a broader agricultural concept scheme with
the original review-title eligibility allowance. No source review DOI
is used for graph expansion. Unicode letters/digits, spaces and hyphens
are accepted by the concept validator; provider syntax and control
characters remain rejected. The original v5 and v5.1 run results and
fixed denominators are preserved. The additional comparison is development
evidence, not an independent holdout or an exact reproduction.

### V5.3 registry alias handling

Crossref's permanent DOI alias responses (301/308) are resolved through a
bounded chain of registry-only requests. Each hop records the requested DOI,
target DOI, HTTP status and response/location hashes. The final returned DOI
must equal the requested canonical target. Off-registry redirects, conflicting
target identifiers, cycles, excessive hops and malformed records fail closed.

Resolved aliases are explicitly marked `metadata_alias_review_required`, not
verified or retained papers; they cannot seed citation traversal or follow-up
PDF acquisition. The standard exact DOI and licensing gates are unchanged.
Index audit counts distinguish exact registrations, resolved aliases and
unavailable records. The original benchmark's exact-DOI scores and frozen
denominators are unchanged. Conflicting labels are excluded by the existing
loader and reported separately (five computing DOI conflicts in the pinned
dataset). Neither successful alias resolution nor CI success demonstrates
scientific retrieval acceptance.

## V6 coverage-first development arm

The V5.3 workflow completed all three standard jobs, retrieving 5/135
known DOI positives (one retained), while the source-aligned environmental
experiment returned 5/80 (three verified, two retained). This is not
scientific acceptance. The computing index audit returned HTTP 404 for two
included DOI labels. Independent bibliographic evidence:

- 10.1109/vr46266.2020.00-73: DOI printed in the
  [CWI institutional repository paper](https://ir.cwi.nl/pub/30094/30094.pdf).
- 10.34190/gbl.20.076: DOI recorded by
  [Aarhus University](https://pure.au.dk/portal/en/publications/creating-a-more-immersive-and-vr-like-360-degree-video-experience/)
  and [University of Southern Denmark](https://portal.findresearcher.sdu.dk/en/publications/creating-a-more-immersive-and-vr-like360-degree-video-experience-/).

These items are not corrected, removed, seeded or relabelled. The records
show bibliographic existence, not eligibility for the source review.
The registry audit now probes the exact DataCite record and agency endpoint
on a Crossref 404, explicitly distinguishing registry coverage, alternate
index confirmation and errors. The original Crossref audit gate stays
unchanged. No diagnostic record is passed into discovery.

V6 is an opt-in alternative to V5.3, available through
`POST /research/protocol/discovery-v6` (same schema, consent and shared run lock)
or `python -m backend.discovery_v6 --plan plan.json --output result.json`.
It uses at most 12 two-page lanes of 50 rows. Independent topic and outcome
variants complement paired query lanes. Crossref and Europe PMC request
available abstracts; bag-of-words concept coverage (not semantic inference)
and reciprocal rank fusion prioritize verification. Only derived coverage
features are stored, not search-hit abstract text. Existing exact registry,
screening, alias quarantine, graph budget and downstream licensing gates
remain enforced. No labels are supplied to the engine. A configured
`OPENALEX_API_KEY` or `SEMANTIC_SCHOLAR_API_KEY` replaces deeper lanes, without
increasing the row budget. Missing credentials are recorded as not configured;
provider failures remain explicit. No API key is serialized into the ledger.
The source-aligned computing/environment plans and standard medical plan
are re-evaluated on the same pinned development labels, not a fresh holdout.
The original 500 independent full-text labels and prior release acceptance
criteria are unchanged. Workflows succeeding is not evidence that those
criteria pass.
