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
