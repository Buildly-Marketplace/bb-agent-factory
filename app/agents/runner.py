from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.agents.examples.ai_search_dominance import AISearchDominanceExampleAgent
from app.agents.examples.lead_research import LeadResearchExampleAgent
from app.agents.examples.repo_audit import RepoAuditExampleAgent
from app.models.agent import AgentRecord
from app.models.agent_run import AgentRunRecord
from app.models.output import AgentOutputRecord
from app.schemas.output import BaseAgentOutput
from app.services.approval_service import ApprovalService
from app.services.audit import AuditLogger
from app.services.llm_router import LLMRouter
from app.services.tool_registry import ToolRegistry


STATIC_TOOLS = ["ruff", "bandit", "pip-audit", "semgrep", "gitleaks", "radon", "pytest", "coverage"]


class AgentRunner:
    def __init__(self, db: Session, tool_registry: ToolRegistry, llm_router: LLMRouter) -> None:
        self.db = db
        self.tool_registry = tool_registry
        self.llm_router = llm_router
        self.audit = AuditLogger(db)

    def run_once(self, agent: AgentRecord, target_path: str | None = None) -> dict[str, object]:
        run_id = uuid.uuid4().hex
        tools = [tool for tool in agent.allowed_tools_csv.split(",") if tool]
        approval_service = ApprovalService(self.db)
        output_models: list[BaseAgentOutput] = []
        action_models = []

        if agent.template_id == "ai_search_dominance_agent":
            output_models, action_models = AISearchDominanceExampleAgent(self.tool_registry.web_research()).run(agent_id=agent.id, run_id=run_id)
        elif "lead" in agent.template_id or (agent.category == "business_task" and "research" in agent.objective.lower()):
            output_models, action_models = LeadResearchExampleAgent(self.tool_registry.web_research()).run(
                agent_id=agent.id,
                run_id=run_id,
                objective=agent.objective,
            )
        elif agent.category == "development_task":
            scan_root = Path(target_path or ".")
            static_results = self._run_static_tools(scan_root)
            file_summary = self.tool_registry.file_scan().run({"path": str(scan_root)})
            output_models, action_models = RepoAuditExampleAgent(
                self.llm_router,
                static_tool_results=static_results,
                repo_path=str(scan_root),
                file_summary=file_summary,
            ).run(agent_id=agent.id, run_id=run_id)
        else:
            plan = self.llm_router.generate_plan(agent.category, agent.objective)
            output_models = [
                BaseAgentOutput(
                    agent_id=str(agent.id),
                    run_id=run_id,
                    output_type="plan",
                    summary=str(plan.get("summary", "")),
                    confidence_score=0.6,
                    raw_data=plan,
                    created_at=agent.updated_at,
                )
            ]

        run = AgentRunRecord(run_id=run_id, agent_id=agent.id, status="completed", summary=f"Outputs={len(output_models)} Actions={len(action_models)}")
        self.db.add(run)

        outputs_created = 0
        for item in output_models:
            self.db.add(
                AgentOutputRecord(
                    agent_id=agent.id,
                    run_id=run_id,
                    output_type=item.output_type,
                    summary=item.summary,
                    payload_json=json.dumps(item.raw_data),
                    confidence_score=item.confidence_score,
                )
            )
            outputs_created += 1

        actions_created = 0
        for action in action_models:
            approval_service.create_action(action)
            actions_created += 1

        self.db.commit()

        results: dict[str, object] = {
            "agent_id": agent.template_id,
            "run_id": run_id,
            "outputs_created": outputs_created,
            "actions_created": actions_created,
            "requires_approval": True,
            "status": "completed",
        }

        self.audit.log(
            agent_id=agent.id,
            run_id=run_id,
            action_type="agent_run_once",
            event_type="agent_run",
            input_summary=agent.objective,
            output_summary=json.dumps(results)[:2000],
            tools_used=",".join(tools),
            tools_used_json=json.dumps(tools),
            status="completed",
        )
        return results

    def _run_static_tools(self, scan_root: Path) -> dict[str, str]:
        results: dict[str, str] = {}
        for tool in STATIC_TOOLS:
            if shutil.which(tool) is None:
                results[tool] = "not installed"
                continue
            command = [tool]
            if tool in {"ruff", "bandit", "semgrep", "radon", "pytest"}:
                command.append(str(scan_root))
            try:
                completed = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
                output = completed.stdout or completed.stderr or f"exit={completed.returncode}"
                results[tool] = output[:500]
            except Exception as exc:  # pragma: no cover - defensive fallback
                results[tool] = str(exc)
        return results
