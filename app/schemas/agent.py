from __future__ import annotations

from pydantic import BaseModel


class AgentRunSummary(BaseModel):
    agent_id: str
    run_id: str
    outputs_created: int
    actions_created: int
    requires_approval: bool
    status: str
