# Systematic review workspace

Start AgentStudio normally (`docker compose up --build`) and open **Systematic review** in the navigation. The original visual workflow editor and quick Literature Review Expert remain available.

## One researcher-facing workflow

1. Enter the research question, optional database queries and DOI seeds, and review scope. When no queries or seeds are supplied, the first 250 characters of the question become a single Crossref query. The protocol preserves the exact search and limits. Set the year range, row budget, title rules, publication types and full-text/evidence budgets before starting.
2. Authorize the declared external processing and run once. With a configured OpenAI, Groq or Ollama provider, live mode retrieves supported open full text, produces structured claims, audits them and separately checks citation sufficiency. Demo mode offers real registry metadata-only discovery, not simulated scientific findings. The provider setting indicates configuration, not a successful connectivity probe.
3. Inspect the coverage, rule exclusions, retrieval failures, deferred records, accepted/rejected claims and original evidence. The report never treats an unlabelled paper as independently included, a truncated search as exhaustive, a model-supported claim as independently verified, or a citation recommendation as an applied change.
4. Export an inspectable Word draft, complete JSON run bundle (including all exact passages), canonical JSON ledger, or two blank independent reviewer packets. Download the canonical ledger separately: it is byte-bound to the packet source hash and compatible with `backend.slr_review`. The packet ZIP contains the illustrative criteria and instructions, not the model outputs. Deliver the exact original legally accessed full texts to independent reviewers privately; keep the ledger and model outputs out of their blind packet. The current interface does not authenticate human reviewers or provide a final PRISMA flow or publication-ready review.

The API streams progress over NDJSON. One protocol run per server process is allowed; closing the browser does not cancel a running bounded worker. A run bundle is held in the current browser tab until downloaded. No server-side persistent review database or public sharing is introduced. The existing app is a local single-user prototype, not hardened for a public multi-user deployment. Use only locally or with appropriate access controls. Model providers may charge for live calls.

## Live and independent evaluation

The new **Live systematic review workspace** workflow invokes the real HTTP API with a real configured model and a two-paper reference fixture, verifies the ledger SHA-256, Word content, and blank packet provenance, and uploads actual outputs. This is a narrow smoke test, not representative scientific validation. Browser CI uses explicit offline responses; API integration tests exercise the actual runner and export implementation with offline data/provider fixtures.

The separate **Published review discovery evaluation** compares current bounded metadata discovery and rule screening against pre-existing final-inclusion labels from the [SYNERGY dataset](https://github.com/asreview/synergy-dataset) (CC0, pinned commit `7efde4a37bed9e8d71f19421b90eae3485184c4d`, exact Git blob digest checked). Three independently labelled published reviews were selected in advance:

- Abgaz et al. (2023), [monolith-to-microservices decomposition](https://doi.org/10.1109/TSE.2023.3287297).
- Lewowski and Madeyski (2022), [reproducible code smell detection](https://doi.org/10.1016/j.infsof.2021.106783) (dataset key Lewowski_2021).
- Brons et al. (2024), [personalized mHealth interventions for physical activity](https://doi.org/10.2196/47774), a scoping review.

The original final-inclusion labels are never sent to search or used to select queries or alter the measured outputs. The predeclared three 25-row Crossref queries, time windows and conservative title rules are a new bounded baseline, not replicas of the original search/full-text eligibility criteria. No gold labels are used for generation. Score exact DOI matches only; separate known included recovery, precision among matched labels, match coverage and unlabelled returned records. Missing DOI labels are not false negatives for the DOI-resolvable denominator; do not extrapolate measured recovery to all original papers or precision to unknown discoveries. The source CSVs include records without DOI identifiers: 19 of 33 included rows for Abgaz, 5 of 46 for Lewowski, and 32 of 39 for Brons. Thus the only defensible known-included denominators are 14, 41 and 7, respectively. No outcome-based sample replacement, accuracy threshold, or auto-tuning.

This additional external check evaluates discovery and preliminary screening, not claim entailment on original full PDFs or the complete final synthesis. It does not remove the separate need for genuinely independent full-text gold in the five-domain experiment. It is possible to continue engineering a usable expert system while reporting that scientific limitation.
