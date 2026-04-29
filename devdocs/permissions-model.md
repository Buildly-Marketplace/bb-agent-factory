# Permissions Model

## Defaults By Category

- `primary_objective`: coordination only, no external actions.
- `business_task`: web research and draft emails, but never send automatically.
- `personal_task`: no calendar or messaging access by default.
- `development_task`: read files and draft tickets, but never write files or commit code.

## Enforcement Rules

1. Templates must stay in `draft` until approved.
2. `can_send_external_messages`, `can_write_files`, and unsafe code execution are rejected during validation.
3. Agents cannot elevate permissions beyond approved category defaults.
4. Schedules stay user-visible and toggleable from the UI.
