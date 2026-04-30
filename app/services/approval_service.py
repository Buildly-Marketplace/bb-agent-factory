from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.action import ActionRecord
from app.models.output import AgentOutputRecord
from app.models.approval_decision import ApprovalDecisionRecord
from app.schemas.action import ActionCreate
from app.services.action_engine import ActionEngine
from app.services.audit import AuditLogger


class ApprovalService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditLogger(db)
        self.engine = ActionEngine()

    def create_action(self, action: ActionCreate) -> ActionRecord:
        record = ActionRecord(
            source_agent_id=int(action.source_agent_id),
            source_run_id=action.source_run_id,
            action_type=action.action_type,
            title=action.title,
            summary=action.summary,
            payload_json=json.dumps(action.payload),
            status="pending_approval" if action.requires_approval else "approved",
            requires_approval=action.requires_approval,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        self.audit.log(
            agent_id=record.source_agent_id,
            run_id=record.source_run_id,
            action_id=record.id,
            action_type="action_created",
            event_type="action_created",
            input_summary=record.summary,
            output_summary=record.payload_json,
            tools_used_json="[]",
            status=record.status,
            approval_required=record.requires_approval,
            approved_by_user=False,
        )
        return record

    def list_actions(self) -> list[ActionRecord]:
        return list(self.db.scalars(select(ActionRecord).order_by(ActionRecord.created_at.desc())).all())

    def get_action(self, action_id: int) -> ActionRecord | None:
        return self.db.get(ActionRecord, action_id)

    def approve_action(self, action_id: int, edited_payload: dict[str, object] | None, reason: str | None) -> ActionRecord:
        action = self._require_action(action_id)
        if edited_payload is not None:
            action.payload_json = json.dumps(edited_payload)
        action.status = "approved"
        action.approved_at = datetime.utcnow()
        decision = ApprovalDecisionRecord(
            action_id=action.id,
            decision="approve",
            reason=reason,
            edited_payload_json=json.dumps(edited_payload) if edited_payload is not None else None,
        )
        self.db.add(decision)
        self.db.commit()
        self.db.refresh(action)
        self.audit.log(
            agent_id=action.source_agent_id,
            run_id=action.source_run_id,
            action_id=action.id,
            action_type="action_approved",
            event_type="action_approved",
            input_summary=action.title,
            output_summary=reason or "approved",
            tools_used_json="[\"human\"]",
            status="completed",
            approval_required=action.requires_approval,
            approved_by_user=True,
        )
        return action

    def reject_action(self, action_id: int, reason: str | None) -> ActionRecord:
        action = self._require_action(action_id)
        action.status = "rejected"
        decision = ApprovalDecisionRecord(action_id=action.id, decision="reject", reason=reason)
        self.db.add(decision)
        self.db.commit()
        self.db.refresh(action)
        self.audit.log(
            agent_id=action.source_agent_id,
            run_id=action.source_run_id,
            action_id=action.id,
            action_type="action_rejected",
            event_type="action_rejected",
            input_summary=action.title,
            output_summary=reason or "rejected",
            tools_used_json="[\"human\"]",
            status="completed",
            approval_required=action.requires_approval,
            approved_by_user=True,
        )
        return action

    def execute_action(self, action_id: int) -> ActionRecord:
        action = self._require_action(action_id)
        try:
            action = self.engine.execute(action)
            self.db.add(action)
            self._persist_output_from_action(action)
            self.db.commit()
            self.db.refresh(action)
            self.audit.log(
                agent_id=action.source_agent_id,
                run_id=action.source_run_id,
                action_id=action.id,
                action_type="action_executed",
                event_type="action_executed",
                input_summary=action.title,
                output_summary=action.error_message or "executed",
                tools_used_json="[\"action_engine\"]",
                status="completed",
                approval_required=action.requires_approval,
                approved_by_user=True,
            )
            return action
        except Exception as exc:
            action.status = "failed"
            action.error_message = str(exc)
            self.db.add(action)
            self.db.commit()
            self.db.refresh(action)
            self.audit.log(
                agent_id=action.source_agent_id,
                run_id=action.source_run_id,
                action_id=action.id,
                action_type="action_execution_failed",
                event_type="action_execution_failed",
                input_summary=action.title,
                output_summary="",
                tools_used_json="[\"action_engine\"]",
                status="failed",
                approval_required=action.requires_approval,
                approved_by_user=False,
                error_message=str(exc),
            )
            raise

    def _persist_output_from_action(self, action: ActionRecord) -> None:
        if action.action_type not in {"run_deep_repo_analysis", "run_cloud_multi_repo_analysis", "handoff_bb_agent_manager"}:
            return

        try:
            payload = json.loads(action.error_message or "{}")
        except json.JSONDecodeError:
            payload = {"raw_text": action.error_message or ""}

        if action.action_type == "run_deep_repo_analysis":
            output_type = "deep_repo_audit"
            summary = str(payload.get("executive_summary", "Deep-dive analysis executed."))
            confidence = 0.85
        elif action.action_type == "run_cloud_multi_repo_analysis":
            output_type = "cloud_multi_repo_audit"
            summary = str(payload.get("executive_summary", "Cloud multi-repo analysis executed."))
            confidence = 0.82
        else:
            output_type = "bb_agent_manager_handoff"
            summary = "bb-agent-manager handoff packet created."
            confidence = 0.8

        record = AgentOutputRecord(
            agent_id=action.source_agent_id,
            run_id=action.source_run_id,
            output_type=output_type,
            summary=summary,
            payload_json=json.dumps(payload),
            confidence_score=confidence,
        )
        self.db.add(record)

    def _require_action(self, action_id: int) -> ActionRecord:
        action = self.get_action(action_id)
        if action is None:
            raise ValueError("Action not found")
        return action
