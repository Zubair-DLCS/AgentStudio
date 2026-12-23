# AgentStudio research-prototype release candidate

## Scope and installation

This candidate includes the Phase 5 independent screening and evidence
review coordinator, Phase 6 experimental paginated discovery and citation
expansion, and final federated metadata search. The visual workspace and
existing production protocols retain their limits and behavior.

```sh
docker compose up --build
```

Open http://localhost:8000. Demo mode needs no API key and is not a
scientific validation. To use a real model, configure the documented
provider in README. Do not commit secrets or expose this single-user
prototype publicly.

## Final federated discovery

The opt-in command is:

```sh
python -m backend.federated_search --protocol protocol.json --concepts concepts.json --output discovery.json
```

Use a valid v1 protocol (see slr-protocol.md) with precisely three
Crossref queries of 50 rows each and no seed DOIs. The concepts file
contains three lanes, each with two to four lists of related phrases
(e.g. `[[["software","computer science"],["testing","verification"]], ...]`).
Phrases contain only ASCII letters, digits, spaces and hyphens.
One Crossref response per lane supplies 50 baseline rows and the first
20 federated rows; additional lanes provide 15 Europe PMC, 10 Semantic
Scholar and 5 DataCite rows each. Each arm is capped at 150 nominal rows.
Actual returned rows, errors and invalid identifiers are recorded. Optional
SEMANTIC_SCHOLAR_API_KEY is transmitted only to the Semantic Scholar API;
without a key the public service can rate-limit requests. A provider outage
does not silently count as an empty search or complete result.

All DOI candidates are deduplicated and checked against the existing exact
registry metadata and security rules; where Crossref cannot verify a
DataCite-origin non-arXiv DOI, an exact DataCite lookup may establish
identity but leaves it in manual metadata review pending publication-type
and retraction checks. No metadata result grants access to full text or
certifies licensing, evidence or scientific eligibility. The existing
licensed PDF and provenance checks remain mandatory. OpenAlex remains
supported in the existing v2/v3 protocol with its own API key. The new
four-provider comparison is opt-in metadata-only; it is not the default
visual workflow.

API references: [Semantic Scholar](https://api.semanticscholar.org/api-docs/),
[DataCite queries](https://support.datacite.org/docs/queries),
[DataCite pagination](https://support.datacite.org/docs/pagination).

## Validation and known limitations

The previous Phase 5 development comparison recovered 14/62 known included
DOIs with Crossref alone and 10/62 using basic fusion. The subsequent
previously untested cohort recovered 1/349 at best. Phase 6 offset pagination
increased recovery from 0/143 to 3/143 on its exploratory rerun; citations
provided no extra known inclusion. These are serious discovery limitations.
Public SYNERGY selections are DOI-limited, not contamination-proof,
not independently collected by AgentStudio, and not exhaustive search truth.

The final validation freezes three new public reviews (Adamo, Donners and
Kapuka), selected for domain coverage and nonzero DOI annotations, not
prior retrieval performance. Final labels and exact dataset commit are pinned.
Both arms have an identical nominal 150-row budget. Report raw/verified/
retained recall, actual budget and per-provider marginal contribution.
The live workflow retains partial reports if APIs fail. Do not tune on this
last cohort and continue to describe it as unseen.

No autonomous SLR readiness claim is made. Independently completed human
screening, evidence labels, licensing and PDF-byte validation still matter.
A 100-paper acquisition and blank review packets do not constitute completed
scientific labels. The user must verify scientific claims before publication.

## Release checklist

- Preserve existing gates and the historical negative results.
- Verify CI and final live workflow on the exact candidate SHA.
- Record actual metrics and API availability; classify failure as engineering
  defect or external service limitation, not scientific success.
- Review the combined release PR; merge and tag only after owner approval.
- Recheck main CI following any authorized merge. Do not publish a release
  tag or claim a released scientific product before those steps.

The release candidate is explicitly for research and experimentation, not
a validated autonomous scientist.
