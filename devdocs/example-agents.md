# Example Agents

## Purpose
Provide production-shaped prototypes that emit structured outputs and approval-ready actions.

## AI Search Category Dominance Agent
- Module: `app/agents/examples/ai_search_dominance.py`
- Emits `AISearchGapOutput` and `ContentPieceOutput`.
- Proposes `save_content_draft` actions.

## Lead Research Agent
- Module: `app/agents/examples/lead_research.py`
- Emits `LeadOutput` and `EmailDraftOutput`.
- Proposes `save_lead` and `create_email_draft` actions.

## Repo Audit Agent
- Module: `app/agents/examples/repo_audit.py`
- Runs static-tool context + LLM summary.
- Emits `RepoAuditOutput` and issue drafts.
- Proposes `create_github_issue` actions.

## Safety Rules
- Agents generate proposals; they do not perform external side effects directly.
- Human approval required before execution handlers run.

## Future Improvements
- Template-level output/action policies.
- Agent-specific prompt packs.
- More domain-specific mock execution handlers.
