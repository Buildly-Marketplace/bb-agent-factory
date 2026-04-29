from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.factory import AgentFactory
from app.agents.runner import AgentRunner
from app.database import get_db
from app.models.agent import AgentRecord
from app.models.approval import ApprovalRecord
from app.models.audit_log import AuditLogRecord
from app.runtime import llm_router, load_registry, run_scheduled_agent, scheduler, templates, tool_registry
from app.services.audit import AuditLogger

router = APIRouter(tags=["agents"])


@router.get("/agents/{agent_id}", response_class=HTMLResponse)
def agent_detail(agent_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    approvals = db.scalars(select(ApprovalRecord).where(ApprovalRecord.agent_id == agent.id).order_by(ApprovalRecord.created_at.desc())).all()
    logs = db.scalars(select(AuditLogRecord).where(AuditLogRecord.agent_id == agent.id).order_by(AuditLogRecord.timestamp.desc())).all()
    return templates.TemplateResponse(
        request,
        "agent_detail.html",
        {"agent": agent, "approvals": approvals, "logs": logs},
    )


@router.post("/agents/create")
def create_agent(request_text: str = Form(...), db: Session = Depends(get_db)) -> RedirectResponse:
    record = AgentFactory(db, load_registry()).create_from_request(request_text)
    return RedirectResponse(url=f"/agents/{record.id}", status_code=303)


@router.post("/agent-approvals/{approval_id}/approve")
def approve_agent(approval_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    approval = db.get(ApprovalRecord, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    agent = db.get(AgentRecord, approval.agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    approval.status = "approved"
    agent.status = "approved"
    AuditLogger(db).log(
        agent_id=agent.id,
        action_type="agent_approved",
        input_summary=approval.summary,
        output_summary=f"Agent {agent.name} approved",
        tools_used="human",
        status="completed",
        approved_by_user=True,
    )
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.post("/agent-approvals/{approval_id}/reject")
def reject_agent(approval_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    approval = db.get(ApprovalRecord, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    agent = db.get(AgentRecord, approval.agent_id)
    approval.status = "rejected"
    if agent is not None:
        agent.status = "archived"
    db.commit()
    return RedirectResponse(url="/approvals", status_code=303)


@router.post("/agents/{agent_id}/run")
def run_agent(agent_id: int, target_path: str = Form("."), db: Session = Depends(get_db)) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    runner = AgentRunner(db, tool_registry, llm_router)
    result = runner.run_once(agent, target_path=target_path)
    agent.last_run_at = agent.updated_at
    db.commit()
    log = ApprovalRecord(
        agent_id=agent.id,
        approval_type="run_output",
        status="info",
        summary="Manual run output",
        proposed_payload=json.dumps(result, indent=2),
    )
    db.add(log)
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.post("/agents/{agent_id}/toggle-schedule")
def toggle_schedule(agent_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    agent.schedule_enabled = not agent.schedule_enabled
    next_run = scheduler.sync_agent(agent, run_scheduled_agent)
    agent.next_run_at = next_run
    agent.status = "active" if agent.schedule_enabled and agent.status in {"approved", "paused", "active"} else agent.status
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.get("/api/templates")
def list_templates() -> list[dict[str, object]]:
    return [template.model_dump() for template in load_registry().list_templates()]
