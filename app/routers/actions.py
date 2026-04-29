from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.action import ActionRecord

router = APIRouter(prefix="/api/actions", tags=["actions"])


@router.get("")
def list_actions(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    items = db.scalars(select(ActionRecord).order_by(ActionRecord.created_at.desc())).all()
    return [
        {
            "id": item.id,
            "type": item.action_type,
            "title": item.title,
            "status": item.status,
            "source_agent_id": item.source_agent_id,
            "source_run_id": item.source_run_id,
        }
        for item in items
    ]
