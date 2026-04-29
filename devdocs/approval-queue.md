# Approval Queue

## Purpose
Provide a human-controlled decision layer between agent-generated action proposals and any execution handler.

## Architecture
- Agent runs create structured outputs.
- Outputs produce Action records in `pending_approval`.
- Reviewers approve/reject actions through `/approvals` UI or `/api/approvals` endpoints.
- Approved actions can be executed through `ActionEngine`.

## Data Models
- `ActionRecord` stores proposal payload, status, timestamps.
- `ApprovalDecisionRecord` stores reviewer decision and optional edited payload.
- `AuditLogRecord` stores each approval/rejection/execution event.

## Example Flow
1. Agent run creates `create_email_draft` action.
2. Action appears in Pending Approvals.
3. Reviewer optionally edits payload and approves.
4. Reviewer executes action.
5. Audit log records creation, approval, execution.

## Safety Rules
- Actions requiring approval cannot execute before approval.
- Rejected actions cannot execute.
- Human decisions are logged with timestamps.

## Future Improvements
- Reviewer identity and RBAC.
- Diff view for payload edits.
- Batch approvals with guardrails.
