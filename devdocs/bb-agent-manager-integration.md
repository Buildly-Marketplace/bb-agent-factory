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

## Deep Dive and Handoff Flow
1. User opens an initial run/output report.
2. User requests **Deep Dive Analysis** for repository/code inspection.
3. Prime queues `run_deep_repo_analysis` as an approval-gated action.
4. On approval+execution, Prime runs longer static inspections and LLM synthesis, then stores a `deep_repo_audit` output report.
5. User requests **bb-agent-manager Handoff** from run/output reports.
6. Prime queues `handoff_bb_agent_manager` as an approval-gated action.
7. On approval+execution, Prime writes handoff packet files in `data/agent_outputs/handoffs` containing repo targets, proposed problems, and proposed fixes for bb-agent-manager workflows.

## Repository Path Input
- Development runs should provide a repository path (for example `.` or an absolute path).
- Repo audit issue drafts now derive repository identity from the analyzed path or git remote, not a hardcoded placeholder repo.

## Cloud-Native Multi-Repo Mode
- Prime supports `run_cloud_multi_repo_analysis` for comma-separated repository paths.
- This mode builds cross-repo maps for:
	- shared libraries/import patterns
	- model/view hotspots
	- cross-repo dependency connections
- Output type: `cloud_multi_repo_audit` with structured findings and proposed fixes.

## Handoff Packet Contract
- `handoff_target`: `bb-agent-manager`
- `handoff_type`: `development_repo_followup`
- `repo_targets`: list of repository paths to open
- `report_summary`: compact summary from current run/output
- `report_payload`: detailed findings and fixes
- `request.instructions`: explicit steps for bb-agent-manager to display problems and fixes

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
