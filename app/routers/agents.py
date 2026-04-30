from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agents.factory import AgentFactory
from app.agents.runner import AgentRunner
from app.database import get_db
from app.models.agent import AgentRecord
from app.models.approval import ApprovalRecord
from app.models.agent_run import AgentRunRecord
from app.models.output import AgentOutputRecord
from app.models.audit_log import AuditLogRecord
from app.runtime import llm_router, load_registry, run_scheduled_agent, scheduler, templates, tool_registry
from app.services.audit import AuditLogger
from app.services.scheduler import parse_schedule

router = APIRouter(tags=["agents"])


def _status_rank(value: str) -> int:
    if value == "error":
        return 0
    if value == "warn":
        return 1
    return 2


def _agent_diagnostics(db: Session, agent: AgentRecord) -> dict[str, Any]:
    registry = load_registry()
    template_ids = {item.id for item in registry.list_templates()}
    last_run = db.scalars(
        select(AgentRunRecord)
        .where(AgentRunRecord.agent_id == agent.id)
        .order_by(AgentRunRecord.created_at.desc())
        .limit(1)
    ).first()
    issues: list[str] = []
    status = "ok"
    now = datetime.utcnow()
    schedule_valid = parse_schedule(agent.schedule) is not None if agent.schedule else True

    if agent.template_id not in template_ids:
        status = "error"
        issues.append("Agent template no longer exists in registry.")
    if agent.schedule and not schedule_valid:
        status = "error"
        issues.append("Schedule is invalid. Use daily HH:MM or weekly day HH:MM.")
    if agent.schedule_enabled and not agent.schedule:
        status = "error"
        issues.append("Schedule enabled but schedule value is empty.")
    if agent.schedule_enabled and agent.schedule and schedule_valid and agent.next_run_at is None:
        status = "warn" if _status_rank(status) > _status_rank("warn") else status
        issues.append("Scheduled mode is enabled but next_run_at is not set.")
    if agent.schedule_enabled and agent.last_run_at is None and (now - agent.created_at) > timedelta(hours=24):
        status = "warn" if _status_rank(status) > _status_rank("warn") else status
        issues.append("Scheduled agent has not run in over 24 hours since creation.")
    if agent.last_run_at and (now - agent.last_run_at) > timedelta(days=14):
        status = "warn" if _status_rank(status) > _status_rank("warn") else status
        issues.append("Last run is older than 14 days.")
    if agent.status == "approved" and not agent.schedule_enabled:
        status = "warn" if _status_rank(status) > _status_rank("warn") else status
        issues.append("Agent is approved but still manual; enable schedule or keep manual intentionally.")
    if not issues:
        issues.append("No obvious issues found.")

    return {
        "status": status,
        "issues": issues,
        "schedule_valid": schedule_valid,
        "last_run": last_run,
    }


@router.get("/agents/{agent_id}", response_class=HTMLResponse)
def agent_detail(agent_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    warnings: list[str] = []
    try:
        approvals = db.scalars(
            select(ApprovalRecord).where(ApprovalRecord.agent_id == agent.id).order_by(ApprovalRecord.created_at.desc())
        ).all()
    except OperationalError as exc:
        approvals = []
        warnings.append(f"Approvals could not be loaded: {exc}")

    try:
        logs = db.scalars(
            select(AuditLogRecord).where(AuditLogRecord.agent_id == agent.id).order_by(AuditLogRecord.timestamp.desc())
        ).all()
    except OperationalError as exc:
        logs = []
        warnings.append(f"Audit logs could not be loaded: {exc}")

    try:
        diagnostics = _agent_diagnostics(db, agent)
    except Exception as exc:  # pragma: no cover - defensive fallback
        diagnostics = {
            "status": "error",
            "issues": [f"Diagnostics failed: {exc}"],
            "schedule_valid": False,
            "last_run": None,
        }

    outputs = db.scalars(
        select(AgentOutputRecord)
        .where(AgentOutputRecord.agent_id == agent.id)
        .order_by(AgentOutputRecord.created_at.desc())
        .limit(15)
    ).all()

    if warnings:
        diagnostics["status"] = "error"
        diagnostics["issues"] = [*warnings, *diagnostics.get("issues", [])]

    return templates.TemplateResponse(
        request,
        "agent_detail.html",
        {"agent": agent, "approvals": approvals, "logs": logs, "diagnostics": diagnostics, "outputs": outputs},
    )


@router.post("/agents/{agent_id}/update")
def update_agent(
    agent_id: int,
    name: str = Form(...),
    description: str = Form(...),
    objective: str = Form(...),
    schedule: str = Form(""),
    allowed_tools_csv: str = Form(""),
    permissions_yaml: str = Form(""),
    system_prompt: str = Form(...),
    status: str = Form(...),
    approval_required: bool = Form(False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    normalized_schedule = schedule.strip() or None
    if normalized_schedule and parse_schedule(normalized_schedule) is None:
        raise HTTPException(status_code=400, detail="Invalid schedule format. Use daily HH:MM or weekly day HH:MM")
    if status not in {"draft", "approved", "active", "paused", "archived"}:
        raise HTTPException(status_code=400, detail="Invalid agent status")
    agent.name = name.strip()
    agent.description = description.strip()
    agent.objective = objective.strip()
    agent.schedule = normalized_schedule
    agent.allowed_tools_csv = allowed_tools_csv.strip()
    agent.permissions_yaml = permissions_yaml
    agent.system_prompt = system_prompt
    agent.status = status
    agent.approval_required = approval_required
    if not agent.schedule:
        agent.schedule_enabled = False
        agent.next_run_at = None
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.post("/agents/{agent_id}/set-status")
def set_agent_status(agent_id: int, status: str = Form(...), db: Session = Depends(get_db)) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if status not in {"draft", "approved", "active", "paused", "archived"}:
        raise HTTPException(status_code=400, detail="Invalid status")
    old_status = agent.status
    agent.status = status
    if status in {"paused", "archived"}:
        agent.schedule_enabled = False
        agent.next_run_at = None
        scheduler.sync_agent(agent, run_scheduled_agent)
    AuditLogger(db).log(
        agent_id=agent.id,
        action_type="agent_status_updated",
        event_type="agent_status_updated",
        input_summary=f"{old_status} -> {status}",
        output_summary=f"Agent status set to {status}",
        status="completed",
        approved_by_user=True,
    )
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.post("/agents/{agent_id}/set-mode")
def set_agent_mode(agent_id: int, mode: str = Form(...), db: Session = Depends(get_db)) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if mode not in {"manual", "scheduled"}:
        raise HTTPException(status_code=400, detail="Invalid mode")
    if mode == "scheduled":
        if not agent.schedule or parse_schedule(agent.schedule) is None:
            raise HTTPException(status_code=400, detail="Cannot enable scheduled mode without valid schedule")
        if agent.status in {"approved", "active", "paused"}:
            agent.status = "active"
        agent.schedule_enabled = True
        agent.next_run_at = scheduler.sync_agent(agent, run_scheduled_agent)
    else:
        agent.schedule_enabled = False
        agent.next_run_at = None
        scheduler.sync_agent(agent, run_scheduled_agent)
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.post("/agents/{agent_id}/repair")
def repair_agent(agent_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    fixes: list[str] = []
    if agent.schedule_enabled and not agent.schedule:
        agent.schedule_enabled = False
        agent.next_run_at = None
        fixes.append("Disabled schedule because schedule was empty")
    if agent.schedule and parse_schedule(agent.schedule) is None:
        agent.schedule = None
        agent.schedule_enabled = False
        agent.next_run_at = None
        fixes.append("Removed invalid schedule and switched to manual mode")
    if agent.schedule_enabled and agent.schedule and parse_schedule(agent.schedule) is not None:
        agent.next_run_at = scheduler.sync_agent(agent, run_scheduled_agent)
        fixes.append("Re-synced scheduler")
    AuditLogger(db).log(
        agent_id=agent.id,
        action_type="agent_repair",
        event_type="agent_repair",
        input_summary=agent.name,
        output_summary="; ".join(fixes) if fixes else "No fixes were needed",
        status="completed",
        approved_by_user=True,
    )
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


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


@router.post("/agents/{agent_id}/approvals/{approval_id}/update")
def update_agent_approval(
    agent_id: int,
    approval_id: int,
    status: str = Form(...),
    summary: str = Form(...),
    proposed_payload: str = Form(...),
    reviewer_notes: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    approval = db.get(ApprovalRecord, approval_id)
    if approval is None or approval.agent_id != agent_id:
        raise HTTPException(status_code=404, detail="Approval not found")
    if status not in {"pending", "approved", "rejected", "info"}:
        raise HTTPException(status_code=400, detail="Invalid approval status")
    approval.status = status
    approval.summary = summary
    approval.proposed_payload = proposed_payload
    approval.reviewer_notes = reviewer_notes.strip() or None
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.post("/agents/{agent_id}/approvals/{approval_id}/delete")
def delete_agent_approval(agent_id: int, approval_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    approval = db.get(ApprovalRecord, approval_id)
    if approval is None or approval.agent_id != agent_id:
        raise HTTPException(status_code=404, detail="Approval not found")
    db.delete(approval)
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.post("/agents/{agent_id}/audit/{log_id}/update")
def update_agent_audit_log(
    agent_id: int,
    log_id: int,
    status: str = Form(...),
    action_type: str = Form(...),
    event_type: str = Form(...),
    input_summary: str = Form(""),
    output_summary: str = Form(""),
    error_message: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    log = db.get(AuditLogRecord, log_id)
    if log is None or log.agent_id != agent_id:
        raise HTTPException(status_code=404, detail="Audit log not found")
    if status not in {"completed", "failed", "error", "pending_approval", "approved", "rejected"}:
        raise HTTPException(status_code=400, detail="Invalid log status")
    log.status = status
    log.action_type = action_type
    log.event_type = event_type
    log.input_summary = input_summary
    log.output_summary = output_summary
    log.error_message = error_message.strip() or None
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.post("/agents/{agent_id}/audit/{log_id}/delete")
def delete_agent_audit_log(agent_id: int, log_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    log = db.get(AuditLogRecord, log_id)
    if log is None or log.agent_id != agent_id:
        raise HTTPException(status_code=404, detail="Audit log not found")
    db.delete(log)
    db.commit()
    return RedirectResponse(url=f"/agents/{agent.id}", status_code=303)


@router.get("/api/templates")
def list_templates() -> list[dict[str, object]]:
    return [template.model_dump() for template in load_registry().list_templates()]
