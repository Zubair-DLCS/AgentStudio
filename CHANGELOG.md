# Changelog

## 0.1.0 — release candidate

- Visual DAG editor with configurable agents and starter templates.
- Demo, OpenAI, Groq and Ollama execution modes.
- SQLite workflow persistence and JSON export.
- Streamed agent status and outputs.
- Docker Compose local deployment and automated CI.

Known limitations: single-user local application; sequential execution; live model calls and browser interactions require verification. No public-hosting security guarantees.

## Literature Review Expert — beta additions (unreleased)

- Manuscript ingestion, scholarly discovery and supported open-access retrieval.
- Evidence-linked thematic synthesis, model auditing, revision and candidate disagreement detection.
- Word, BibTeX and JSON trace exports; simplified citation formats.
- Research integrity indicators and external processing acknowledgment.
- Synthetic reliability benchmarks and automated regression tests.

Release gates: passing CI on the release commit, independent assessment of live-model benchmark outputs, and clean-environment installation and end-to-end verification.

Known limitations: no OCR or exhaustive search coverage. Model auditing is fallible. Prompt injection resistance is not guaranteed. Frontend acknowledgment is not server-side access control. Not intended for unattended publication or public deployment without additional security controls.
