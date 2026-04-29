from __future__ import annotations

import json
import re
import uuid

from sqlalchemy.orm import Session

from app.agents.permissions import validate_template_permissions
from app.agents.registry import TemplateRegistry
from app.agents.templates import AgentCategory, AgentTemplate
from app.models.agent import AgentRecord
from app.models.approval import ApprovalRecord
from app.services.audit import AuditLogger


class AgentFactory:
    def __init__(self, db: Session, registry: TemplateRegistry) -> None:
        self.db = db
        self.registry = registry
        self.audit = AuditLogger(db)

    def create_from_request(self, request_text: str) -> AgentRecord:
        template = self._propose_template(request_text)
        permissions = validate_template_permissions(template)
        self.registry.save_template(template)

        record = AgentRecord(
            template_id=template.id,
            name=template.name,
            description=template.description,
            category=template.category,
            objective=template.objective,
            schedule=template.schedule,
            status="draft",
            approval_required=template.approval_required,
            schedule_enabled=False,
            allowed_tools_csv=",".join(template.allowed_tools),
            permissions_yaml=json.dumps(permissions, indent=2),
            system_prompt=template.system_prompt,
            test_cases_text="\n".join(template.test_cases),
            source_request=request_text,
        )
        self.db.add(record)
        self.db.flush()

        approval = ApprovalRecord(
            agent_id=record.id,
            summary=f"Approve agent {record.name}",
            proposed_payload=template.model_dump_json(indent=2),
        )
        self.db.add(approval)
        self.db.commit()
        self.db.refresh(record)

        self.audit.log(
            agent_id=record.id,
            action_type="agent_created",
            input_summary=request_text,
            output_summary=f"Created draft agent {record.name}",
            tools_used="prime",
            status="completed",
        )
        return record

    def _propose_template(self, request_text: str) -> AgentTemplate:
        category = self._classify(request_text)
        base = self._match_existing(category, request_text)
        identifier = re.sub(r"[^a-z0-9]+", "-", request_text.lower()).strip("-")[:50] or str(uuid.uuid4())
        schedule = self._extract_schedule(request_text)
        tools = self._infer_tools(category, request_text)
        name = self._infer_name(category, request_text, base)
        objective = request_text.strip().rstrip(".")
        description = f"Prime-generated template for: {objective}."
        test_cases = [
            "New agents are created as draft.",
            "Unsafe permissions are rejected.",
            "Schedule must remain toggleable and visible.",
        ]

        return AgentTemplate(
            id=base.id if base else identifier,
            name=name,
            description=description,
            category=category.value,
            objective=objective,
            system_prompt=self._build_system_prompt(category, objective),
            allowed_tools=tools,
            schedule=schedule,
            approval_required=True,
            can_create_agents=category == AgentCategory.PRIMARY_OBJECTIVE,
            test_cases=test_cases,
            permissions={},
            status="draft",
        )

    def _classify(self, request_text: str) -> AgentCategory:
        text = request_text.lower()
        if any(term in text for term in ["github", "repo", "code", "security", "ticket", "refactor"]):
            return AgentCategory.DEVELOPMENT_TASK
        if any(term in text for term in ["email", "lead", "customer", "founder", "outreach", "sales"]):
            return AgentCategory.BUSINESS_TASK
        if any(term in text for term in ["family", "fitness", "personal", "calendar", "household"]):
            return AgentCategory.PERSONAL_TASK
        return AgentCategory.PRIMARY_OBJECTIVE

    def _match_existing(self, category: AgentCategory, request_text: str) -> AgentTemplate | None:
        templates = self.registry.list_templates()
        text = request_text.lower()
        for template in templates:
            if template.category != category.value:
                continue
            if any(token in text for token in template.name.lower().split()):
                return template
        return None

    def _extract_schedule(self, request_text: str) -> str | None:
        text = request_text.lower()
        if "every friday" in text:
            return "weekly friday 09:00"
        if "daily" in text:
            return "daily 08:00"
        if "weekly" in text:
            return "weekly monday 09:00"
        return None

    def _infer_tools(self, category: AgentCategory, request_text: str) -> list[str]:
        tools: set[str] = set()
        text = request_text.lower()
        if category == AgentCategory.BUSINESS_TASK:
            tools.update(["web_research", "email_draft"])
        if category == AgentCategory.DEVELOPMENT_TASK:
            tools.update(["file_scan", "github"])
        if "github" in text:
            tools.add("github")
        if "email" in text:
            tools.add("email_draft")
        if "repo" in text or "file" in text:
            tools.add("file_scan")
        if not tools:
            tools.add("web_research")
        return sorted(tools)

    def _infer_name(self, category: AgentCategory, request_text: str, base: AgentTemplate | None) -> str:
        if base is not None:
            return base.name
        if category == AgentCategory.DEVELOPMENT_TASK:
            return "GitHub Repo Audit Agent" if "github" in request_text.lower() else "Repo Audit Agent"
        if category == AgentCategory.BUSINESS_TASK:
            return "Buildly Lead Research Agent"
        if category == AgentCategory.PERSONAL_TASK:
            return "Personal Planning Agent"
        return "Prime Objective Agent"

    def _build_system_prompt(self, category: AgentCategory, objective: str) -> str:
        return (
            f"You are a governed {category.value} agent. Objective: {objective}. "
            "You must remain local-first, log every action, avoid unsafe permission escalation, "
            "and require human approval before activation or external effects."
        )
