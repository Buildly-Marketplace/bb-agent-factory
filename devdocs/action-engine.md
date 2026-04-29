# Action Engine

## Purpose
Dispatch approved action proposals to constrained handlers while preventing unsafe direct execution.

## Architecture
- `ApprovalService` owns action lifecycle.
- `ActionEngine` executes only supported action types.
- Handlers are draft/mock-safe by default for local prototype.

## Supported Action Types
- `create_email_draft` (draft-only)
- `create_github_issue` (draft-only)
- `save_content_draft` (writes local markdown draft)
- `save_lead` (local persistence placeholder)
- `write_file_proposal` (proposal-only)

## Example Flow
1. Action status is `approved`.
2. `POST /approvals/{id}/execute` calls `ActionEngine.execute`.
3. Action transitions to `executed` with result payload.
4. Failure transitions to `failed` and stores error.

## Safety Rules
- No automatic email sending.
- No automatic content publishing.
- No automatic code commits/deletes.
- Unsupported action types are rejected.

## Future Improvements
- Pluggable handler registry.
- External connector adapters.
- Replay-safe idempotency keys.
