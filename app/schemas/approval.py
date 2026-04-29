from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ApprovalQueueItem(BaseModel):
    action_id: int
    status: str
    title: str
    summary: str
    created_at: datetime
