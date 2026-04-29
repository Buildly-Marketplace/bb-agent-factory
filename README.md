# Buildly Prime Agent Factory Prototype

Local-first prototype for creating, approving, scheduling, and running governed sub-agents through a primary agent called Prime.

## Stack

- FastAPI
- SQLite
- SQLAlchemy
- Jinja2 server-rendered UI
- APScheduler
- Docker Compose
- Ollama-compatible local LLM router stub

## Quick Start

1. Copy `.env.example` to `.env` if you want to override defaults.
2. Run `./ops/startup.sh start`.
3. Open `http://localhost:8000`.

## Docker

- Start the containerized app: `./ops/compose.sh start`
- Stop: `./ops/compose.sh stop`
- Logs: `./ops/compose.sh logs`

The Docker image also uses `./ops/startup.sh serve` as its container entrypoint, so local and container boot paths stay consistent.

## Tests

Run `pytest` from the project root.
