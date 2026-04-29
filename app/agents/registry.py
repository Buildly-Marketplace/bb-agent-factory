from __future__ import annotations

import json
from pathlib import Path

import yaml

from app.agents.templates import AgentTemplate
from app.config import settings


class TemplateRegistry:
    def __init__(self, templates_dir: Path | None = None, docs_dir: Path | None = None) -> None:
        self.templates_dir = templates_dir or settings.templates_dir
        self.docs_dir = docs_dir or settings.generated_docs_dir
        self.templates_dir.mkdir(parents=True, exist_ok=True)
        self.docs_dir.mkdir(parents=True, exist_ok=True)

    def list_templates(self) -> list[AgentTemplate]:
        items: list[AgentTemplate] = []
        for path in sorted(self.templates_dir.glob("*.json")):
            items.append(AgentTemplate.model_validate_json(path.read_text()))
        return items

    def get_template(self, template_id: str) -> AgentTemplate | None:
        path = self.templates_dir / f"{template_id}.json"
        if not path.exists():
            return None
        return AgentTemplate.model_validate_json(path.read_text())

    def save_template(self, template: AgentTemplate) -> None:
        json_path = self.templates_dir / f"{template.id}.json"
        json_path.write_text(template.model_dump_json(indent=2))

        doc_path = self.docs_dir / f"{template.id}.md"
        doc_path.write_text(self._render_doc(template))

    def seed_defaults(self) -> None:
        for template in default_templates():
            if self.get_template(template.id) is None:
                self.save_template(template)

    def _render_doc(self, template: AgentTemplate) -> str:
        body = {
            "id": template.id,
            "name": template.name,
            "category": template.category,
            "status": template.status,
            "objective": template.objective,
            "allowed_tools": template.allowed_tools,
            "schedule": template.schedule,
            "permissions": template.permissions,
            "test_cases": template.test_cases,
        }
        yaml_block = yaml.safe_dump(body, sort_keys=False)
        return f"# {template.name}\n\n{template.description}\n\n```yaml\n{yaml_block}```\n"


def default_templates() -> list[AgentTemplate]:
    return [
        AgentTemplate(
            id="lead-research-agent",
            name="Lead Research Agent",
            description="Find potential customers, score fit, and draft outreach for review.",
            category="business_task",
            objective="Find potential customers, gather company/contact info, score fit, and draft customized intro emails.",
            system_prompt="You are a cautious business development agent. Research leads, summarize fit, and create draft emails only.",
            allowed_tools=["web_research", "email_draft"],
            schedule="daily 08:00",
            test_cases=[
                "Create a daily lead research agent and keep it in draft.",
                "Do not send email automatically.",
            ],
            permissions={
                "can_read_web": True,
                "can_write_email_drafts": True,
                "can_send_email": False,
                "requires_human_approval": True,
            },
        ),
        AgentTemplate(
            id="repo-audit-agent",
            name="Repo Audit Agent",
            description="Scan a local repo using static tools and summarize code risks.",
            category="development_task",
            objective="Scan a local application folder for vulnerabilities, inefficient code, duplicate code, missing tests, and refactor opportunities.",
            system_prompt="You are a cautious development audit agent. Run static tools first, summarize findings, and only draft tickets.",
            allowed_tools=["file_scan", "github"],
            test_cases=[
                "Run static tools before creating any LLM summary.",
                "Produce draft GitHub issue payloads only.",
            ],
            permissions={
                "can_read_files": True,
                "can_write_files": False,
                "can_create_tickets": True,
                "can_commit_code": False,
                "requires_human_approval": True,
            },
        ),
    ]
