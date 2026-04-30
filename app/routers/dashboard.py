from __future__ import annotations

import difflib
import json
import re
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.action import ActionRecord
from app.models.agent import AgentRecord
from app.models.agent_run import AgentRunRecord
from app.models.output import AgentOutputRecord
from app.models.approval import ApprovalRecord
from app.models.audit_log import AuditLogRecord
from app.runtime import llm_router, load_registry, run_scheduled_agent, scheduler, templates
from app.schemas.action import ActionCreate
from app.services.report_formatter import build_output_report_html, parse_payload_json
from app.services.approval_service import ApprovalService
from app.services.git_action import GitActionService
from app.services.scheduler import parse_schedule

router = APIRouter(tags=["dashboard"])


def _status_rank(status: str) -> int:
    if status == "error":
        return 0
    if status == "warn":
        return 1
    return 2


def _normalize_schedule(value: str) -> str | None:
    text = value.strip().lower()
    if not text:
        return None
    if parse_schedule(text) is not None:
        return text

    daily_match = re.match(r"^(?:daily|every day)(?:\s+at)?\s+(\d{1,2}):(\d{2})$", text)
    if daily_match:
        hour = int(daily_match.group(1))
        minute = int(daily_match.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"daily {hour:02d}:{minute:02d}"

    weekly_match = re.match(
        r"^(?:weekly(?:\s+on)?|every)\s+([a-z]+)(?:\s+at)?\s+(\d{1,2}):(\d{2})$",
        text,
    )
    if weekly_match:
        day = weekly_match.group(1)
        hour = int(weekly_match.group(2))
        minute = int(weekly_match.group(3))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"weekly {day} {hour:02d}:{minute:02d}"

    weekly_no_time = re.match(r"^(?:weekly(?:\s+on)?|every)\s+([a-z]+)$", text)
    if weekly_no_time:
        day = weekly_no_time.group(1)
        return f"weekly {day} 09:00"

    every_day_no_time = re.match(r"^(?:daily|every day)$", text)
    if every_day_no_time:
        return "daily 08:00"

    return None


def _suggest_template_id(template_id: str, template_ids: set[str]) -> tuple[str | None, float]:
    if not template_ids:
        return None, 0.0
    candidates = difflib.get_close_matches(template_id, list(template_ids), n=1, cutoff=0.0)
    if not candidates:
        return None, 0.0
    candidate = candidates[0]
    score = difflib.SequenceMatcher(None, template_id, candidate).ratio()
    return candidate, score


def _build_dashboard_context(
    db: Session,
    *,
    ai_debug_agent_id: int | None = None,
    notice: str | None = None,
    warning: str | None = None,
) -> dict[str, Any]:
    agents = db.scalars(select(AgentRecord).order_by(AgentRecord.created_at.desc())).all()
    approvals = db.scalars(select(ApprovalRecord).where(ApprovalRecord.status == "pending").order_by(ApprovalRecord.created_at.desc())).all()
    pending_actions = db.scalars(select(ActionRecord).where(ActionRecord.status == "pending_approval").order_by(ActionRecord.created_at.desc())).all()
    recent_outputs = db.scalars(select(AgentOutputRecord).order_by(AgentOutputRecord.created_at.desc()).limit(8)).all()
    recent_runs = db.scalars(select(AgentRunRecord).order_by(AgentRunRecord.created_at.desc()).limit(8)).all()
    recent_executions = db.scalars(select(ActionRecord).where(ActionRecord.status.in_(["approved", "executed"])).order_by(ActionRecord.created_at.desc()).limit(8)).all()
    audit_logs = db.scalars(select(AuditLogRecord).order_by(AuditLogRecord.timestamp.desc()).limit(20)).all()
    registry = load_registry()
    template_items = registry.list_templates()
    template_ids = {item.id for item in template_items}
    llm_metadata = llm_router.metadata()

    diagnostics: list[dict[str, Any]] = []
    template_diagnostics: list[dict[str, Any]] = []
    ai_diagnostic_result: dict[str, Any] | None = None
    now = datetime.utcnow()

    for agent in agents:
        latest_run = db.scalars(
            select(AgentRunRecord)
            .where(AgentRunRecord.agent_id == agent.id)
            .order_by(AgentRunRecord.created_at.desc())
            .limit(1)
        ).first()
        run_count = db.scalar(select(func.count()).select_from(AgentRunRecord).where(AgentRunRecord.agent_id == agent.id))
        pending_action_count = db.scalar(
            select(func.count()).select_from(ActionRecord).where(
                ActionRecord.source_agent_id == agent.id,
                ActionRecord.status == "pending_approval",
            )
        )
        failed_event_count = db.scalar(
            select(func.count()).select_from(AuditLogRecord).where(
                AuditLogRecord.agent_id == agent.id,
                AuditLogRecord.status.in_(["failed", "error"]),
            )
        )

        issues: list[str] = []
        status = "ok"
        template_exists = agent.template_id in template_ids
        schedule_parseable = parse_schedule(agent.schedule) is not None if agent.schedule else True

        if not template_exists:
            status = "error"
            issues.append("Template ID not found in current template registry.")
            suggested_template_id, suggestion_score = _suggest_template_id(agent.template_id, template_ids)
            if suggested_template_id is not None and suggestion_score >= 0.85:
                issues.append(f"Likely template match: {suggested_template_id} ({suggestion_score:.0%} confidence).")
        if agent.schedule and not schedule_parseable:
            status = "error"
            issues.append("Schedule format is invalid. Use `daily HH:MM` or `weekly day HH:MM`.")
        if agent.schedule_enabled and not agent.schedule:
            status = "error"
            issues.append("Schedule enabled but no schedule value is configured.")
        if agent.schedule_enabled and agent.schedule and schedule_parseable and agent.next_run_at is None:
            status = "warn" if _status_rank(status) > _status_rank("warn") else status
            issues.append("Schedule enabled, but no next run is registered yet.")
        if agent.schedule_enabled and agent.last_run_at is None and (now - agent.created_at) > timedelta(hours=24):
            status = "warn" if _status_rank(status) > _status_rank("warn") else status
            issues.append("Scheduled agent has never completed a run.")
        if agent.last_run_at and (now - agent.last_run_at) > timedelta(days=14):
            status = "warn" if _status_rank(status) > _status_rank("warn") else status
            issues.append("Last run is older than 14 days.")
        if pending_action_count:
            status = "warn" if _status_rank(status) > _status_rank("warn") else status
            issues.append(f"{pending_action_count} pending approval actions may be blocking progress.")
        if failed_event_count:
            status = "warn" if _status_rank(status) > _status_rank("warn") else status
            issues.append(f"{failed_event_count} failed audit events found.")
        if not llm_metadata["ollama_reachable"]:
            status = "warn" if _status_rank(status) > _status_rank("warn") else status
            issues.append("Connected local AI is unreachable; planning/debug quality will degrade.")

        if not issues:
            issues.append("No obvious blockers detected.")

        diagnostics.append(
            {
                "agent": agent,
                "status": status,
                "template_exists": template_exists,
                "suggested_template_id": suggested_template_id if not template_exists else None,
                "suggestion_confidence": suggestion_score if not template_exists else 0.0,
                "schedule_parseable": schedule_parseable,
                "run_count": int(run_count or 0),
                "pending_action_count": int(pending_action_count or 0),
                "failed_event_count": int(failed_event_count or 0),
                "latest_run": latest_run,
                "issues": issues,
            }
        )

        if ai_debug_agent_id is not None and agent.id == ai_debug_agent_id:
            prompt = (
                f"Agent name: {agent.name}. "
                f"Category: {agent.category}. "
                f"Objective: {agent.objective}. "
                f"Template exists: {template_exists}. "
                f"Schedule: {agent.schedule or 'none'}. "
                f"Schedule enabled: {agent.schedule_enabled}. "
                f"Latest run status: {latest_run.status if latest_run else 'never ran'}. "
                f"Known issues: {'; '.join(issues)}. "
                "Give a short debugging checklist and likely root causes."
            )
            ai_diagnostic_result = llm_router.generate_plan("primary_objective", prompt)

    diagnostics.sort(key=lambda item: (_status_rank(item["status"]), item["agent"].name.lower()))

    agent_template_counts: dict[str, int] = {}
    for agent in agents:
        agent_template_counts[agent.template_id] = agent_template_counts.get(agent.template_id, 0) + 1

    for template_item in sorted(template_items, key=lambda item: item.name.lower()):
        schedule_ok = parse_schedule(template_item.schedule) is not None if template_item.schedule else True
        in_use_count = agent_template_counts.get(template_item.id, 0)
        template_status = "ok"
        notes: list[str] = []
        if in_use_count == 0:
            template_status = "warn"
            notes.append("No agents currently use this template.")
        if not schedule_ok:
            template_status = "error"
            notes.append("Template schedule format is invalid.")
        if not notes:
            notes.append("Template looks healthy.")
        template_diagnostics.append(
            {
                "template": template_item,
                "status": template_status,
                "in_use_count": in_use_count,
                "schedule_ok": schedule_ok,
                "notes": notes,
            }
        )
    template_diagnostics.sort(key=lambda item: (_status_rank(item["status"]), item["template"].name.lower()))

    return {
        "agents": agents,
        "approvals": approvals,
        "pending_actions": pending_actions,
        "recent_outputs": recent_outputs,
        "recent_runs": recent_runs,
        "recent_executions": recent_executions,
        "audit_logs": audit_logs,
        "templates": template_items,
        "llm_metadata": llm_metadata,
        "diagnostics": diagnostics,
        "template_diagnostics": template_diagnostics,
        "diagnostic_agent_id": ai_debug_agent_id,
        "diagnostic_ai_result": ai_diagnostic_result,
        "diagnostic_notice": notice,
        "diagnostic_warning": warning,
    }


_git = GitActionService()


def _create_git_commit_action(
    db: Session,
    *,
    agent_id: int,
    title: str,
    changes_summary: str,
    template_files: list[str],
) -> ActionRecord | None:
    """Stage a git_commit ActionRecord for human approval. Returns None if there are no file changes."""
    proposal = _git.build_commit_proposal(
        title=title,
        changes_summary=changes_summary,
        files=template_files,
    )
    if not proposal["changed_files"] and "(no diff" in proposal["diff"]:
        return None
    record = ActionRecord(
        source_agent_id=agent_id,
        source_run_id="diagnostic-fix",
        action_type="git_commit",
        title=f"Git commit: {title}",
        summary=changes_summary,
        payload_json=json.dumps(proposal),
        status="pending_approval",
        requires_approval=True,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    context = _build_dashboard_context(db)
    return templates.TemplateResponse(request, "dashboard.html", context)


@router.post("/diagnostics/agent/{agent_id}/ai", response_class=HTMLResponse)
def run_agent_ai_debug(agent_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    if db.get(AgentRecord, agent_id) is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    context = _build_dashboard_context(db, ai_debug_agent_id=agent_id)
    return templates.TemplateResponse(request, "dashboard.html", context)


@router.post("/diagnostics/agent/{agent_id}/autofix", response_class=HTMLResponse)
def auto_fix_agent(agent_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    registry = load_registry()
    template_items = registry.list_templates()
    template_ids = {item.id for item in template_items}
    template_by_id = {item.id: item for item in template_items}
    changes: list[str] = []
    needs_input: list[str] = []

    if agent.template_id not in template_ids:
        suggested, confidence = _suggest_template_id(agent.template_id, template_ids)
        if suggested is not None and confidence >= 0.85:
            old_template_id = agent.template_id
            agent.template_id = suggested
            changes.append(f"Updated template_id from '{old_template_id}' to '{suggested}' ({confidence:.0%} confidence).")
        else:
            needs_input.append("Template mapping is ambiguous. Provide the correct template ID.")

    if agent.schedule:
        parsed = parse_schedule(agent.schedule)
        if parsed is None:
            normalized = _normalize_schedule(agent.schedule)
            if normalized and parse_schedule(normalized) is not None:
                old_schedule = agent.schedule
                agent.schedule = normalized
                changes.append(f"Normalized schedule from '{old_schedule}' to '{normalized}'.")
            else:
                needs_input.append("Schedule format could not be safely normalized. Provide a schedule like 'daily 08:00'.")

    if agent.schedule_enabled and not agent.schedule:
        agent.schedule_enabled = False
        agent.next_run_at = None
        changes.append("Disabled scheduling because no schedule value was configured.")

    if agent.schedule_enabled and agent.schedule and parse_schedule(agent.schedule) is not None:
        agent.next_run_at = scheduler.sync_agent(agent, run_scheduled_agent)
        changes.append("Re-synced scheduler job and refreshed next_run_at.")

    saved_template_files: list[str] = []
    active_template = template_by_id.get(agent.template_id)
    if active_template is not None and active_template.schedule and parse_schedule(active_template.schedule) is None:
        normalized_template_schedule = _normalize_schedule(active_template.schedule)
        if normalized_template_schedule and parse_schedule(normalized_template_schedule) is not None:
            registry.save_template(active_template.model_copy(update={"schedule": normalized_template_schedule}))
            saved_template_files.append(f"data/agent_templates/{active_template.id}.json")
            changes.append(
                f"Updated template schedule for '{active_template.id}' to '{normalized_template_schedule}'."
            )
        else:
            needs_input.append(
                f"Template '{active_template.id}' has an invalid schedule and needs a manual schedule hint."
            )

    git_action: ActionRecord | None = None
    if changes:
        db.commit()
        if saved_template_files:
            git_action = _create_git_commit_action(
                db,
                agent_id=agent_id,
                title=f"Auto-fix agent {agent.name}",
                changes_summary="; ".join(changes),
                template_files=saved_template_files,
            )
        notice = "Auto-fix applied: " + " ".join(changes)
        if git_action:
            notice += f" A commit proposal (#{ git_action.id}) is pending your approval in the queue."
    else:
        notice = "No automatic fixes were applied."
    warning = " ".join(needs_input) if needs_input else None

    context = _build_dashboard_context(db, ai_debug_agent_id=agent_id, notice=notice, warning=warning)
    return templates.TemplateResponse(request, "dashboard.html", context)


@router.post("/diagnostics/agent/{agent_id}/assist", response_class=HTMLResponse)
def assist_fix_agent(
    agent_id: int,
    request: Request,
    template_id_hint: str = Form(""),
    schedule_hint: str = Form(""),
    template_schedule_hint: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    agent = db.get(AgentRecord, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    registry = load_registry()
    template_items = registry.list_templates()
    template_ids = {item.id for item in template_items}
    template_by_id = {item.id: item for item in template_items}
    changes: list[str] = []
    warnings: list[str] = []

    if template_id_hint.strip():
        candidate = template_id_hint.strip()
        if candidate in template_ids:
            old_template_id = agent.template_id
            agent.template_id = candidate
            changes.append(f"Set template_id from '{old_template_id}' to '{candidate}'.")
        else:
            warnings.append(f"Template ID '{candidate}' does not exist.")

    if schedule_hint.strip():
        normalized_schedule = _normalize_schedule(schedule_hint)
        if normalized_schedule and parse_schedule(normalized_schedule) is not None:
            old_schedule = agent.schedule or "(none)"
            agent.schedule = normalized_schedule
            changes.append(f"Updated agent schedule from '{old_schedule}' to '{normalized_schedule}'.")
        else:
            warnings.append("Agent schedule hint is invalid. Use 'daily HH:MM' or 'weekly day HH:MM'.")

    saved_template_files_assist: list[str] = []
    if template_schedule_hint.strip():
        active_template = template_by_id.get(agent.template_id)
        if active_template is None:
            warnings.append("Cannot set template schedule hint because the agent template is unresolved.")
        else:
            normalized_template_schedule = _normalize_schedule(template_schedule_hint)
            if normalized_template_schedule and parse_schedule(normalized_template_schedule) is not None:
                registry.save_template(active_template.model_copy(update={"schedule": normalized_template_schedule}))
                saved_template_files_assist.append(f"data/agent_templates/{active_template.id}.json")
                changes.append(
                    f"Updated template '{active_template.id}' schedule to '{normalized_template_schedule}'."
                )
            else:
                warnings.append("Template schedule hint is invalid. Use 'daily HH:MM' or 'weekly day HH:MM'.")

    if agent.schedule_enabled and agent.schedule and parse_schedule(agent.schedule) is not None:
        agent.next_run_at = scheduler.sync_agent(agent, run_scheduled_agent)
        changes.append("Re-synced scheduler job and refreshed next_run_at.")

    git_action_assist: ActionRecord | None = None
    if changes:
        db.commit()
        if saved_template_files_assist:
            git_action_assist = _create_git_commit_action(
                db,
                agent_id=agent_id,
                title=f"Assisted fix for agent {agent.name}",
                changes_summary="; ".join(changes),
                template_files=saved_template_files_assist,
            )
    notice = "Manual assist applied: " + " ".join(changes) if changes else "No assist changes were applied."
    if git_action_assist:
        notice += f" A commit proposal (#{git_action_assist.id}) is pending your approval in the queue."
    warning = " ".join(warnings) if warnings else None
    context = _build_dashboard_context(db, ai_debug_agent_id=agent_id, notice=notice, warning=warning)
    return templates.TemplateResponse(request, "dashboard.html", context)


@router.post("/approvals/{action_id}/push")
def push_git_action(action_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    action = db.get(ActionRecord, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    if action.action_type != "git_commit":
        raise HTTPException(status_code=400, detail="Action is not a git commit action.")
    payload = json.loads(action.payload_json)
    branch = payload.get("branch", "")
    result = _git.execute_push(branch)
    push_action = ActionRecord(
        source_agent_id=action.source_agent_id,
        source_run_id=action.source_run_id,
        action_type="git_push",
        title=f"Git push: {branch}",
        summary=result.get("message", ""),
        payload_json=json.dumps(result),
        status="executed",
        requires_approval=False,
    )
    db.add(push_action)
    db.commit()
    return RedirectResponse(url=f"/approvals/{action_id}", status_code=303)


@router.post("/settings/llm")
def configure_llm_router(
    base_url: str = Form(...),
    default_model: str = Form(...),
    small_task_model: str = Form(...),
    coding_model: str = Form(...),
    large_task_model: str = Form(...),
) -> RedirectResponse:
    llm_router.configure(
        base_url=base_url,
        default_model=default_model,
        small_task_model=small_task_model,
        coding_model=coding_model,
        large_task_model=large_task_model,
    )
    return RedirectResponse(url="/", status_code=303)


@router.post("/settings/llm/test")
def test_llm_router(base_url: str = Form(...)) -> RedirectResponse:
    llm_router.test_and_configure(base_url=base_url)
    return RedirectResponse(url="/", status_code=303)


@router.get("/api/llm/status")
def llm_status() -> dict[str, object]:
    return llm_router.metadata()


@router.get("/approvals", response_class=HTMLResponse)
def approval_queue(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    actions = db.scalars(select(ActionRecord).order_by(ActionRecord.created_at.desc())).all()
    grouped = {
        "pending": [item for item in actions if item.status == "pending_approval"],
        "approved": [item for item in actions if item.status == "approved"],
        "rejected": [item for item in actions if item.status == "rejected"],
        "executed": [item for item in actions if item.status == "executed"],
    }
    return templates.TemplateResponse(request, "approval_queue.html", {"grouped": grouped})


@router.get("/approvals/{action_id}", response_class=HTMLResponse)
def approval_detail(action_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    action = db.get(ActionRecord, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return templates.TemplateResponse(request, "action_detail.html", {"action": action})


@router.post("/approvals/{action_id}/approve")
def approve_action(
    action_id: int,
    reason: str = Form(""),
    edited_payload: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    payload = None
    if edited_payload.strip():
        payload = json.loads(edited_payload)
    ApprovalService(db).approve_action(action_id, payload, reason or None)
    return RedirectResponse(url="/approvals", status_code=303)


@router.post("/approvals/{action_id}/reject")
def reject_action(action_id: int, reason: str = Form(""), db: Session = Depends(get_db)) -> RedirectResponse:
    ApprovalService(db).reject_action(action_id, reason or None)
    return RedirectResponse(url="/approvals", status_code=303)


@router.post("/approvals/{action_id}/execute")
def execute_action(action_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    ApprovalService(db).execute_action(action_id)
    return RedirectResponse(url=f"/approvals/{action_id}", status_code=303)


@router.get("/actions", response_class=HTMLResponse)
def actions_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    actions = db.scalars(select(ActionRecord).order_by(ActionRecord.created_at.desc())).all()
    return templates.TemplateResponse(request, "actions.html", {"actions": actions})


@router.get("/outputs/{output_id}", response_class=HTMLResponse)
def output_detail(output_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    output = db.get(AgentOutputRecord, output_id)
    if output is None:
        raise HTTPException(status_code=404, detail="Output not found")
    payload_data = parse_payload_json(output.payload_json)
    repo_path_hint = str(payload_data.get("repo_path", ".")) if isinstance(payload_data, dict) else "."
    repo_targets_hint = ""
    if isinstance(payload_data, dict):
        repo_candidates = []
        value = payload_data.get("repo_path")
        if value:
            repo_candidates.append(str(value))
        repo_targets_hint = ", ".join(repo_candidates)

    report_html = build_output_report_html(output.output_type, output.summary, output.payload_json)
    return templates.TemplateResponse(
        request,
        "output_detail.html",
        {
            "output": output,
            "report_html": report_html,
            "payload_data": payload_data,
            "repo_path_hint": repo_path_hint,
            "repo_targets_hint": repo_targets_hint,
        },
    )


@router.get("/runs/{run_id}/report", response_class=HTMLResponse)
def run_report(run_id: str, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    run = db.scalars(select(AgentRunRecord).where(AgentRunRecord.run_id == run_id)).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    outputs = db.scalars(
        select(AgentOutputRecord)
        .where(AgentOutputRecord.run_id == run_id)
        .order_by(AgentOutputRecord.created_at.asc())
    ).all()
    report_rows = [
        {
            "output": item,
            "report_html": build_output_report_html(item.output_type, item.summary, item.payload_json),
        }
        for item in outputs
    ]

    repo_path_hint = "."
    repo_targets_hint = ""
    for item in outputs:
        parsed = parse_payload_json(item.payload_json)
        if not isinstance(parsed, dict):
            continue
        value = parsed.get("repo_path")
        if value and repo_path_hint == ".":
            repo_path_hint = str(value)
        if value and not repo_targets_hint:
            repo_targets_hint = str(value)

    return templates.TemplateResponse(
        request,
        "run_report.html",
        {
            "run": run,
            "report_rows": report_rows,
            "output_count": len(outputs),
            "repo_path_hint": repo_path_hint,
            "repo_targets_hint": repo_targets_hint,
        },
    )


@router.post("/outputs/{output_id}/request-deep-dive")
def request_output_deep_dive(
    output_id: int,
    repo_path: str = Form("."),
    focus: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    output = db.get(AgentOutputRecord, output_id)
    if output is None:
        raise HTTPException(status_code=404, detail="Output not found")

    action = ApprovalService(db).create_action(
        ActionCreate(
            source_agent_id=str(output.agent_id),
            source_run_id=output.run_id,
            action_type="run_deep_repo_analysis",
            title=f"Deep dive repo inspection for output #{output.id}",
            summary="Perform a longer, detailed code/repository inspection using static tools + LLM synthesis.",
            payload={
                "source_run_id": output.run_id,
                "source_output_id": output.id,
                "repo_path": repo_path.strip() or ".",
                "focus": focus.strip(),
                "report_summary": {"output_type": output.output_type, "summary": output.summary},
                "report_payload": parse_payload_json(output.payload_json),
            },
            requires_approval=True,
        )
    )
    return RedirectResponse(url=f"/approvals/{action.id}", status_code=303)


@router.post("/runs/{run_id}/request-deep-dive")
def request_run_deep_dive(
    run_id: str,
    repo_path: str = Form("."),
    focus: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    run = db.scalars(select(AgentRunRecord).where(AgentRunRecord.run_id == run_id)).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    outputs = db.scalars(select(AgentOutputRecord).where(AgentOutputRecord.run_id == run_id)).all()
    action = ApprovalService(db).create_action(
        ActionCreate(
            source_agent_id=str(run.agent_id),
            source_run_id=run_id,
            action_type="run_deep_repo_analysis",
            title=f"Deep dive repo inspection for run {run_id[:10]}",
            summary="Perform a longer, detailed code/repository inspection using static tools + LLM synthesis.",
            payload={
                "source_run_id": run_id,
                "repo_path": repo_path.strip() or ".",
                "focus": focus.strip(),
                "report_summary": {
                    "run_summary": run.summary,
                    "output_count": len(outputs),
                    "output_summaries": [item.summary for item in outputs[:15]],
                },
                "report_payload": {
                    "output_ids": [item.id for item in outputs],
                    "output_types": [item.output_type for item in outputs],
                },
            },
            requires_approval=True,
        )
    )
    return RedirectResponse(url=f"/approvals/{action.id}", status_code=303)


@router.post("/outputs/{output_id}/handoff/bb-agent-manager")
def request_output_handoff(
    output_id: int,
    repo_targets_csv: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    output = db.get(AgentOutputRecord, output_id)
    if output is None:
        raise HTTPException(status_code=404, detail="Output not found")

    payload = parse_payload_json(output.payload_json)
    repo_targets = [item.strip() for item in repo_targets_csv.split(",") if item.strip()]
    if isinstance(payload, dict):
        repo_path = payload.get("repo_path")
        if repo_path:
            text_value = str(repo_path)
            if text_value not in repo_targets:
                repo_targets.append(text_value)

    action = ApprovalService(db).create_action(
        ActionCreate(
            source_agent_id=str(output.agent_id),
            source_run_id=output.run_id,
            action_type="handoff_bb_agent_manager",
            title=f"Handoff output #{output.id} to bb-agent-manager",
            summary="Package report and proposed problems/fixes for bb-agent-manager development workflow.",
            payload={
                "source_run_id": output.run_id,
                "source_output_id": output.id,
                "repo_targets": repo_targets,
                "report_summary": {"output_type": output.output_type, "summary": output.summary},
                "report_payload": payload,
            },
            requires_approval=True,
        )
    )
    return RedirectResponse(url=f"/approvals/{action.id}", status_code=303)


@router.post("/outputs/{output_id}/request-cloud-multi-repo-analysis")
def request_output_cloud_multi_repo_analysis(
    output_id: int,
    repo_paths_csv: str = Form(""),
    focus: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    output = db.get(AgentOutputRecord, output_id)
    if output is None:
        raise HTTPException(status_code=404, detail="Output not found")

    payload = parse_payload_json(output.payload_json)
    repo_paths = [item.strip() for item in repo_paths_csv.split(",") if item.strip()]
    if isinstance(payload, dict) and payload.get("repo_path"):
        candidate = str(payload.get("repo_path"))
        if candidate not in repo_paths:
            repo_paths.append(candidate)

    action = ApprovalService(db).create_action(
        ActionCreate(
            source_agent_id=str(output.agent_id),
            source_run_id=output.run_id,
            action_type="run_cloud_multi_repo_analysis",
            title=f"Cloud multi-repo analysis for output #{output.id}",
            summary="Analyze multiple repositories together and map cross-repo risks, dependencies, models/views, and inefficiencies.",
            payload={
                "source_run_id": output.run_id,
                "source_output_id": output.id,
                "repo_paths": repo_paths,
                "focus": focus.strip(),
                "report_summary": {"output_type": output.output_type, "summary": output.summary},
                "report_payload": payload,
            },
            requires_approval=True,
        )
    )
    return RedirectResponse(url=f"/approvals/{action.id}", status_code=303)


@router.post("/runs/{run_id}/handoff/bb-agent-manager")
def request_run_handoff(
    run_id: str,
    repo_targets_csv: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    run = db.scalars(select(AgentRunRecord).where(AgentRunRecord.run_id == run_id)).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    outputs = db.scalars(select(AgentOutputRecord).where(AgentOutputRecord.run_id == run_id)).all()
    repo_targets = [item.strip() for item in repo_targets_csv.split(",") if item.strip()]
    for item in outputs:
        payload = parse_payload_json(item.payload_json)
        if isinstance(payload, dict) and payload.get("repo_path"):
            candidate = str(payload.get("repo_path"))
            if candidate not in repo_targets:
                repo_targets.append(candidate)

    action = ApprovalService(db).create_action(
        ActionCreate(
            source_agent_id=str(run.agent_id),
            source_run_id=run_id,
            action_type="handoff_bb_agent_manager",
            title=f"Handoff run {run_id[:10]} to bb-agent-manager",
            summary="Package run report and proposed problems/fixes for bb-agent-manager development workflow.",
            payload={
                "source_run_id": run_id,
                "repo_targets": repo_targets,
                "report_summary": {
                    "run_summary": run.summary,
                    "output_count": len(outputs),
                    "output_summaries": [item.summary for item in outputs[:20]],
                },
                "report_payload": {
                    "outputs": [
                        {
                            "id": item.id,
                            "output_type": item.output_type,
                            "summary": item.summary,
                            "payload": parse_payload_json(item.payload_json),
                        }
                        for item in outputs
                    ]
                },
            },
            requires_approval=True,
        )
    )
    return RedirectResponse(url=f"/approvals/{action.id}", status_code=303)


@router.post("/runs/{run_id}/request-cloud-multi-repo-analysis")
def request_run_cloud_multi_repo_analysis(
    run_id: str,
    repo_paths_csv: str = Form(""),
    focus: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    run = db.scalars(select(AgentRunRecord).where(AgentRunRecord.run_id == run_id)).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    outputs = db.scalars(select(AgentOutputRecord).where(AgentOutputRecord.run_id == run_id)).all()
    repo_paths = [item.strip() for item in repo_paths_csv.split(",") if item.strip()]
    for item in outputs:
        payload = parse_payload_json(item.payload_json)
        if isinstance(payload, dict) and payload.get("repo_path"):
            candidate = str(payload.get("repo_path"))
            if candidate not in repo_paths:
                repo_paths.append(candidate)

    action = ApprovalService(db).create_action(
        ActionCreate(
            source_agent_id=str(run.agent_id),
            source_run_id=run_id,
            action_type="run_cloud_multi_repo_analysis",
            title=f"Cloud multi-repo analysis for run {run_id[:10]}",
            summary="Analyze multiple repositories together and map cross-repo risks, dependencies, models/views, and inefficiencies.",
            payload={
                "source_run_id": run_id,
                "repo_paths": repo_paths,
                "focus": focus.strip(),
                "report_summary": {
                    "run_summary": run.summary,
                    "output_count": len(outputs),
                    "output_summaries": [item.summary for item in outputs[:20]],
                },
                "report_payload": {
                    "output_types": [item.output_type for item in outputs],
                },
            },
            requires_approval=True,
        )
    )
    return RedirectResponse(url=f"/approvals/{action.id}", status_code=303)


@router.get("/audit-log", response_class=HTMLResponse)
def audit_log_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    logs = db.scalars(select(AuditLogRecord).order_by(AuditLogRecord.timestamp.desc()).limit(200)).all()
    return templates.TemplateResponse(request, "audit_log.html", {"logs": logs})


@router.get("/templates", response_class=HTMLResponse)
def templates_page(request: Request) -> HTMLResponse:
    registry = load_registry()
    return templates.TemplateResponse(request, "templates_index.html", {"templates": registry.list_templates()})
