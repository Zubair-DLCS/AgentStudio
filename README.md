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

These integrations have not been verified against live models.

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

Local single-user prototype, not hardened for public deployment. Execution is sequential in topological order, with streamed per-agent status and output, but no external agent tools. Demo responses are simulated. Demo-mode CI run #18 passed backend, frontend and container checks, including streaming API tests. Live model calls and browser interactions remain unverified. Subsequent commits require fresh CI.

## License

Distributed under the [MIT License](LICENSE).
