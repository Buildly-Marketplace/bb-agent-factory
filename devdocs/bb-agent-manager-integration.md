# bb-agent-manager Integration

## Purpose
Describe how the Prime Agent Factory module aligns with bb-agent-manager workflows.

## Integration Model
- Prime creates and stores governed agent templates and instances.
- Agent runner executes templates and records structured outputs.
- Outputs become `ActionRecord` proposals.
- Approval queue gates execution.
- Action engine performs draft/mock execution handlers.
- Audit log captures all run/approval/execution events.

## Local LLM Routing
- Uses `LLMRouter` with Ollama local network endpoint.
- Hosted fallback remains disabled by default.
- Router status is visible on dashboard.

## Template Lifecycle
1. Save JSON template in `data/agent_templates`.
2. Registry validates and loads template.
3. AgentFactory creates draft agent and activation approval.
4. Approved agents can run manually/scheduled.

## Safety and Governance
- Human approval required before external-like actions.
- No automatic external sends/publish/commit/delete.
- Action execution blocked until approved.
- Every decision is audit logged.
