from sqlalchemy.orm import Session

from app.models.audit_log import AuditLogRecord


class AuditLogger:
    def __init__(self, db: Session) -> None:
        self.db = db

    def log(
        self,
        *,
        agent_id: int | None,
        run_id: str | None = None,
        action_id: int | None = None,
        action_type: str,
        event_type: str = "event",
        input_summary: str,
        output_summary: str,
        tools_used: str = "",
        tools_used_json: str = "[]",
        status: str,
        approval_required: bool = True,
        approved_by_user: bool = False,
        error_message: str | None = None,
    ) -> AuditLogRecord:
        record = AuditLogRecord(
            agent_id=agent_id,
            run_id=run_id,
            action_id=action_id,
            action_type=action_type,
            event_type=event_type,
            input_summary=input_summary,
            output_summary=output_summary,
            tools_used=tools_used,
            tools_used_json=tools_used_json,
            status=status,
            approval_required=approval_required,
            approved_by_user=approved_by_user,
            error_message=error_message,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record
