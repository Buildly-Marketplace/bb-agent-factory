# Agent Factory Architecture

## Overview

This prototype is a local-first, single-service FastAPI application. Prime creates governed agent templates, stores reusable template files in `data/agent_templates/`, persists runtime state in SQLite, and exposes a server-rendered dashboard for approval and scheduling.

## Components

- `app/agents/factory.py`: Natural-language request intake, category classification, template proposal, permission validation, draft creation, and approval queue insertion.
- `app/agents/registry.py`: JSON template persistence and Markdown documentation generation.
- `app/agents/runner.py`: Manual and scheduled execution path with category-specific stub behaviors.
- `app/services/llm_router.py`: Local model selection rules and safe fallback metadata.
- `app/services/scheduler.py`: Schedule parsing and APScheduler integration.
- `app/services/tool_registry.py`: Controlled access to stubbed tools.
- `app/models/*`: SQLite-backed runtime records for agents, approvals, tasks, and audits.

## Safety Model

1. Every new agent enters as `draft`.
2. Approval records are created before activation.
3. Hosted LLM fallback remains disabled by default.
4. External messaging, file writes, and self-granted permission escalation are blocked in permission validation.
5. Development agents run static tools first when they are installed locally.
6. Every run writes an audit log entry.
