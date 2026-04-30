from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


ActionType = Literal[
    "send_email",
    "create_email_draft",
    "create_github_issue",
    "publish_content",
    "save_content_draft",
    "save_lead",
    "create_task",
    "write_file_proposal",
    "git_commit",
    "git_push",
    "run_deep_repo_analysis",
    "run_cloud_multi_repo_analysis",
    "handoff_bb_agent_manager",
]


ActionStatus = Literal[
    "pending_approval",
    "approved",
    "rejected",
    "executed",
    "failed",
    "cancelled",
]


class ActionCreate(BaseModel):
    source_agent_id: str
    source_run_id: str
    action_type: ActionType
    title: str
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = True


class ActionRead(ActionCreate):
    id: int
    status: ActionStatus
    created_at: datetime
    approved_at: datetime | None = None
    executed_at: datetime | None = None
    error_message: str | None = None


class ActionDecision(BaseModel):
    decision: Literal["approve", "reject"]
    edited_payload: dict[str, Any] | None = None
    reason: str | None = None
