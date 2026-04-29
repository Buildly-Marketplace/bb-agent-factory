# Agent Template Schema

The prototype uses the `AgentTemplate` Pydantic model in `app/agents/templates.py`.

Key fields:

- `id`, `name`, `description`
- `category`
- `objective`
- `system_prompt`
- `allowed_tools`
- `memory_scope`
- `schedule`
- `approval_required`
- `can_create_agents`, `can_modify_templates`
- `can_send_external_messages`, `can_write_files`, `can_execute_code`
- `max_runtime_seconds`, `max_llm_tokens_per_run`
- `test_cases`
- `status`
- `permissions`

Templates are stored as JSON in `data/agent_templates/` and mirrored as Markdown docs in `devdocs/generated-agent-templates/`.
