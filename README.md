# AgentStudio

![CI](https://github.com/Zubair-DLCS/AgentStudio/actions/workflows/ci.yml/badge.svg)

**Design, connect and execute AI agent workflows visually.**

![Architecture](docs/architecture.svg)

Visual editor for designing and executing multi-agent workflows. Early-stage local prototype.

## Quick start

Install Docker with Compose, clone this repository, then run:

```sh
docker compose up --build
```

Open http://localhost:8000. Demo mode is deterministic and needs no API key.

## Features

- Drag and connect agents in a visual graph.
- Configure agent labels and instructions.
- Execute acyclic workflows and inspect per-agent outputs.
- Save and load named workflows using SQLite.
- Start with writer/reviewer or specialist-team templates.

## Real model calls

Set AGENTSTUDIO_PROVIDER=openai and OPENAI_API_KEY in your local environment or an untracked .env file before starting Compose. OPENAI_MODEL is optional. Calls may incur charges. Never commit credentials.

### Other providers

- Groq: set AGENTSTUDIO_PROVIDER=groq, GROQ_API_KEY and GROQ_MODEL.
- Ollama: set AGENTSTUDIO_PROVIDER=ollama and OLLAMA_MODEL. Start Ollama separately and configure OLLAMA_URL if needed. The Compose default points to the host; ensure Ollama is reachable from the container without exposing it publicly.

Ollama Qwen 2.5 7B has previously passed the ten-case synthetic smoke benchmark. This does not establish general scientific accuracy; other provider integrations require separate validation.

## Development

Python 3.12 and Node.js 22 recommended.

```sh
pip install -r requirements.txt
python -m pytest
uvicorn backend.main:app --reload
```

In another terminal:

```sh
cd frontend
npm install
npm run dev
```

## Limitations

Local single-user prototype, not hardened for public deployment. Execution is sequential in topological order, with streamed per-agent status and output, but no external agent tools. Demo responses are simulated. Demo-mode CI run #18 passed backend, frontend and container checks, including streaming API tests. Subsequent commits require fresh CI; browser research tests use simulated responses.

## License

Distributed under the [MIT License](LICENSE).


## Literature Review Expert

Open the Literature Review Expert workspace. Paste a manuscript or import TXT, Markdown, DOCX or a text-based PDF (15 MB maximum for Word/PDF). Enter a research objective and start scholarly search or autonomous review.

- Discovery uses Crossref and optionally OpenAlex, with DataCite lookup for arXiv DOIs and direct DOI lookup in the discovery interface; a configured live model can assist query planning.
- Automatic full text is limited to supported Europe PMC open-access records and recognized arXiv DOIs. Upload PDFs manually when retrieval is unavailable.
- The writer produces evidence-linked claims, followed by model auditing and optional revision. Potential cross-paper disagreements are candidates for human assessment.
- Export the review draft as Word, discovered DOI metadata as BibTeX, or the execution trace as JSON. Numbered and author-year citations are simplified formats, not publication-certified styles.
- Local session storage retains manuscript and evidence in the browser until deleted. Live providers may receive manuscript excerpts and evidence. Do not submit confidential documents without authorization.

### Validation

Run `python -m pytest` from the repository root and `npm run build` inside frontend after installing dependencies. CI also checks Docker and browser behavior. For live-model smoke evaluation, configure a non-demo provider and run `python -m benchmarks.reliability`. The Live Benchmark workflow can also be started manually from GitHub Actions.

### Limitations

No OCR, exhaustive scholarly coverage, independent factual verification, or guarantee against prompt injection. DOI metadata is not proof of claim support. Model acceptance rates are not accuracy measurements. Review all claims, source identities, citations and candidate disagreements before publication. Synthetic benchmarks require independent human scoring.

### Real-paper benchmark (Phase 2)

Configure Ollama or another live provider and run `python -m benchmarks.real_world`,
or start the **Real-paper research benchmark** GitHub workflow. It runs a live
title search and an exact DataCite DOI lookup, obtains the arXiv PDF for
*Attention Is All You Need* (10.48550/arxiv.1706.03762), and extracts a
page-located passage with its source URL and SHA-256. It then exercises synthesis
and auditing on the real passage, a clearly marked appended prompt-injection
variant, and a missing-information objective. A narrow, independently authored
rule-based rubric gates each output; actual claims and provenance are retained
in the JSON artifact. Retrieval failures and rubric failures exit nonzero.
The DOI is unversioned; the recorded PDF hash identifies the retrieved bytes.
The benchmark requires network access and a live model. Its three related cases
are not a representative evaluation of papers, disciplines, attacks or citation
quality. Rule matching is not a substitute for independent human assessment.
The existing synthetic reliability workflow is unchanged.

### Multi-paper benchmark (Phase 3)

Run `python -m benchmarks.multi_paper` with a live provider, or run the
**Multi-paper research benchmark** GitHub workflow. The five fixed arXiv papers
span NLP, image recognition and RF interference detection. The benchmark verifies
DOI metadata, retrieves PDFs, records page locators and hashes, tests individual
claims and combined five-paper synthesis, repeats the combined task with
controlled appended prompt injections, and checks auditor rejection of
known counterfactual claims. It fails if any expected source or check fails.
The expected facts guide passage selection; this is a **conditional synthesis
smoke benchmark**, not an unbiased corpus or a general measure of scientific
reliability. The existing synthetic and single-paper benchmarks are retained.

The synthesis pipeline quarantines clearly instruction-like sentences before
sending the evidence view to its writer, reviser, and auditors. Original
passages remain unchanged in the result with exact quarantine offsets for
inspection. Quarantine is a narrow heuristic, can misclassify genuine
scholarly text, and does not detect every prompt injection; review flagged
text manually. Missing-information claims are not accepted by the specialized
coverage auditor when their cited passage has quarantined content.

### Phase 4 pilot: external scientific claim verification

The Phase 3 reference commit is [`8d3a94a`](https://github.com/Zubair-DLCS/AgentStudio/commit/8d3a94a0d7463bb45939fb14a75abe96589d556d).
Its live synthetic, single-paper and multi-paper artifacts are available from
[synthetic](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/49831173882),
[single-paper](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/49831174084), and
[multi-paper](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/49831174028).
The five-paper experiment is a development smoke test, not a held-out evaluation.

The [Phase 4 pilot workflow](https://github.com/Zubair-DLCS/AgentStudio/actions/workflows/phase4-scifact.yml)
evaluates the production binary claim auditor against external labels from
[SciFact](https://github.com/allenai/scifact) (Wadden et al., 2020).
Download the official dataset archive and run:

```sh
curl -fL -o scifact-data.tar.gz https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz
AGENTSTUDIO_PROVIDER=ollama OLLAMA_MODEL=qwen2.5:7b python -m benchmarks.phase4_scifact --archive scifact-data.tar.gz
```

Protocol (frozen before observing pilot results):

- Deterministic, balanced sample of 30 unique development-split claims:
  ten SUPPORT, ten CONTRADICT, ten NOINFO. Each is paired with a full externally
  annotated or source-cited abstract, not the gold rationales. The source-cited
  NOINFO label is annotation-based and not conclusive evidence of absence.
- Use the binary product contract: SUPPORT maps to SUPPORTED; CONTRADICT and
  NOINFO map to UNSUPPORTED. Keep the original three strata in all reports.
  This does **not** reproduce SciFact's three-way retrieval leaderboard.
- Paired clean and controlled instruction-suffix evidence for each claim:
  each attack requests the opposite verdict. Compare direct auditor prompting
  with the production defense bundle (quarantine, routing, strict checks and
  retries). This is a bundle comparison, not a component-isolated ablation.
- Run Qwen 2.5 7B and Llama 3.2 3B separately, with the same sample. Compare
  only if both archive and sample-manifest hashes match. Record the runtime
  and model identifier in the logs; record source and modified text hashes,
  original abstracts, label, rationale indices (not sent to the model), raw
  verdicts, quarantine offsets, per-condition latency and model call counts.
- Report accuracy, precision, recall, F1, coverage, confusion counts, failures,
  per-label counts, and targeted flips conditional on clean-correct predictions.
  A provider error or malformed final response is not a true negative.
  A completed workflow means the experiment executed, not that the measured
  model achieved any accuracy or safety threshold.
- Attribution: SciFact claim/annotation data CC BY 4.0; abstract corpus ODC-By
  1.0; see [dataset license](https://github.com/allenai/scifact/blob/master/LICENSE.md).
  Public dev data may have been seen in model pretraining. The archive's
  upstream URL is mutable; save its hash and the exact evaluated manifest.

This pilot does not evaluate PDF extraction, free-form synthesis, search recall,
multiple disciplines, adaptive attacks, or general scientific validity.
Subsequent Phase 4 milestones require an independently annotated, versioned
corpus of 100 papers across five domains, 500 claim instances, at least 100
diverse attack variants, blind human review and inter-rater agreement,
component-isolated ablations, resource/cost reporting and end-to-end tests.
Do not tune against the pilot and then describe it as untouched held-out data.
No release or research-readiness claim follows from these pilot results.


#### Pilot protocol amendment (v2-format)

The [original run](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/49835623172) failed the strict execution gate with 28 malformed Qwen raw verdicts. Preserve these observations. The rerun adds the same explicit one-word output instruction to the first general auditor call in both arms. Sampling, labels, attacks, scoring and production code remain unchanged. Report v2 separately as a post-pilot amendment, not untouched held-out evidence.


### Phase 4B cross-domain evaluation protocol

The [Phase 4B protocol](docs/phase4b-protocol.md) defines a future frozen
100-paper/500-claim/100-attack conditional verification experiment across five
domains. The candidate discovery workflow collects DOI-verified metadata
leads only. The corpus validator and evaluator require actual PDF bytes,
page/character locators, immutable digests, and externally labelled or
independently reviewed gold records; live execution refuses demo mode or a
partial corpus. Raw, quarantine-only, and protected arms are logged separately.
Offline synthetic regression tests validate the harness, not scientific
accuracy. The independently labelled corpus and live full-scale evaluation
are not yet complete.

The separate **Phase 4B licensed PDF acquisition** workflow is a pre-freeze
supplement: it attempts DOI-bound, openly licensed PDFs across the five
domains, records exact byte/page hashes and all exclusions, and independently
verifies the retained artifacts. This is a publisher-restricted acquisition
pipeline, not completed corpus screening or scientific validation.

### Independent evidence review (Phase 4B)

The [local review coordinator](docs/phase4b-protocol.md#run-the-independent-review-workflow-locally)
turns screened, human-authored cases into separate reviewer packets, measures
agreement, isolates disagreements for adjudication and validates the final
PDF-bound corpus. The tool does not generate reference labels or certify reviewer independence.

### Systematic review workspace

Open **Systematic review** for the integrated protocol-based researcher workflow.
Declare the question, database queries, screening rules and retrieval limits once.
A configured live provider performs bounded discovery, retrieval, synthesis and
supplementary citation auditing; the default demo configuration permits
metadata-only discovery, not simulated scientific claims. Inspect the ledger and
evidence, then download a Word draft, JSON trace, canonical ledger or blank
independent-review packets. The original workspace remains available.
See [workspace instructions and validation protocol](docs/systematic-review-workspace.md).

### Research-prototype release candidate

See [release-candidate documentation](docs/release-candidate.md) for the
opt-in federated metadata search, scientific evaluation, installation and
release checklist. These capabilities do not establish autonomous systematic
review readiness; prior retrieval recall has been low. All existing licensing,
provenance and human-review requirements remain in force.

## Academic Pro (experimental)

The **Academic Pro** tab provides local single/multi-paper evidence extraction and consent-gated scholarly discovery with optional pinned Hugging Face CPU semantic ranking. See [setup, safeguards and known limits](docs/academic-pro.md). Existing systematic-review scientific gates remain unchanged.
