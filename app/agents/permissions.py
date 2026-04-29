from __future__ import annotations

from app.agents.templates import AgentCategory, AgentTemplate, DEFAULT_CATEGORY_PERMISSIONS


DISALLOWED_ESCALATIONS = {
    "can_send_external_messages",
    "can_write_files",
    "can_execute_code",
}


class PermissionValidationError(ValueError):
    pass


def default_permissions_for_category(category: str) -> dict[str, bool]:
    return dict(DEFAULT_CATEGORY_PERMISSIONS[AgentCategory(category)])


def validate_template_permissions(template: AgentTemplate) -> dict[str, bool]:
    defaults = default_permissions_for_category(template.category)
    merged = {**defaults, **template.permissions}

    if template.status != "draft" and template.approval_required:
        raise PermissionValidationError("Templates requiring approval must enter the system as draft.")

    if template.can_send_external_messages:
        raise PermissionValidationError("Agents cannot send external messages until explicitly approved by a human.")

    if template.can_write_files:
        raise PermissionValidationError("Agents cannot write files by default in this prototype.")

    if template.can_execute_code and template.category != AgentCategory.DEVELOPMENT_TASK:
        raise PermissionValidationError("Only development task agents may request code execution.")

    for flag in DISALLOWED_ESCALATIONS:
        if merged.get(flag, False):
            raise PermissionValidationError(f"Unsafe permission requested: {flag}")

    return merged
