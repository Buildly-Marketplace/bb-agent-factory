from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AgentCategory(StrEnum):
    PRIMARY_OBJECTIVE = "primary_objective"
    BUSINESS_TASK = "business_task"
    PERSONAL_TASK = "personal_task"
    DEVELOPMENT_TASK = "development_task"


AgentStatus = Literal["draft", "approved", "active", "paused", "archived"]


DEFAULT_CATEGORY_PERMISSIONS = {
    AgentCategory.PRIMARY_OBJECTIVE: {
        "can_read_web": True,
        "can_write_email_drafts": False,
        "can_send_email": False,
        "can_create_tickets": False,
        "can_read_files": False,
        "can_write_files": False,
        "can_commit_code": False,
        "requires_human_approval": True,
    },
    AgentCategory.BUSINESS_TASK: {
        "can_read_web": True,
        "can_write_email_drafts": True,
        "can_send_email": False,
        "requires_human_approval": True,
    },
    AgentCategory.PERSONAL_TASK: {
        "can_read_calendar": False,
        "can_write_calendar": False,
        "can_send_messages": False,
        "requires_human_approval": True,
    },
    AgentCategory.DEVELOPMENT_TASK: {
        "can_read_files": True,
        "can_write_files": False,
        "can_create_tickets": True,
        "can_commit_code": False,
        "requires_human_approval": True,
    },
}


class AgentTemplate(BaseModel):
    id: str
    name: str
    description: str
    category: Literal[
        "primary_objective",
        "business_task",
        "personal_task",
        "development_task",
    ]
    objective: str
    system_prompt: str
    allowed_tools: list[str] = Field(default_factory=list)
    memory_scope: str = "local_markdown"
    schedule: str | None = None
    approval_required: bool = True
    can_create_agents: bool = False
    can_modify_templates: bool = False
    can_send_external_messages: bool = False
    can_write_files: bool = False
    can_execute_code: bool = False
    max_runtime_seconds: int = 300
    max_llm_tokens_per_run: int = 8000
    test_cases: list[str] = Field(default_factory=list)
    status: AgentStatus = "draft"
    permissions: dict[str, bool] = Field(default_factory=dict)
    template_version: int = 1

    @field_validator("allowed_tools")
    @classmethod
    def ensure_unique_tools(cls, value: list[str]) -> list[str]:
        return sorted(set(value))
