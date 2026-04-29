from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.action import ActionDecision
from app.services.approval_service import ApprovalService

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
def list_approvals(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    actions = ApprovalService(db).list_actions()
    return [
        {
            "id": action.id,
            "source_agent_id": action.source_agent_id,
            "source_run_id": action.source_run_id,
            "action_type": action.action_type,
            "title": action.title,
            "summary": action.summary,
            "status": action.status,
            "requires_approval": action.requires_approval,
            "created_at": action.created_at.isoformat(),
            "approved_at": action.approved_at.isoformat() if action.approved_at else None,
            "executed_at": action.executed_at.isoformat() if action.executed_at else None,
            "error_message": action.error_message,
        }
        for action in actions
    ]


@router.get("/{action_id}")
def get_approval(action_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    action = ApprovalService(db).get_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return {
        "id": action.id,
        "status": action.status,
        "title": action.title,
        "summary": action.summary,
        "payload_json": action.payload_json,
        "error_message": action.error_message,
    }


@router.post("/{action_id}/approve")
def approve_approval(action_id: int, payload: ActionDecision, db: Session = Depends(get_db)) -> dict[str, object]:
    action = ApprovalService(db).approve_action(action_id, payload.edited_payload, payload.reason)
    return {"id": action.id, "status": action.status}


@router.post("/{action_id}/reject")
def reject_approval(action_id: int, payload: ActionDecision, db: Session = Depends(get_db)) -> dict[str, object]:
    action = ApprovalService(db).reject_action(action_id, payload.reason)
    return {"id": action.id, "status": action.status}


@router.post("/{action_id}/execute")
def execute_approval(action_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    action = ApprovalService(db).execute_action(action_id)
    return {"id": action.id, "status": action.status, "error_message": action.error_message}
