# AgentStudio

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

Local single-user prototype, not hardened for public deployment. Execution is sequential in topological order, with no external agent tools or live streaming yet. Demo responses are simulated. Real provider calls and container builds require verification.
