from __future__ import annotations

from datetime import datetime

from app.schemas.action import ActionCreate
from app.schemas.output import BaseAgentOutput, GitHubIssueDraftOutput, RepoAuditOutput


class RepoAuditExampleAgent:
    def __init__(self, llm_router, static_tool_results: dict[str, str], repo_path: str) -> None:
        self.llm_router = llm_router
        self.static_tool_results = static_tool_results
        self.repo_path = repo_path

    def run(self, *, agent_id: int, run_id: str) -> tuple[list[BaseAgentOutput], list[ActionCreate]]:
        now = datetime.utcnow()
        risks = [tool for tool, output in self.static_tool_results.items() if output not in {"", "not installed"}]

        llm_summary = self.llm_router.summarize_development_findings(
            objective="Audit local repository for security and maintainability risks",
            static_results=self.static_tool_results,
            file_summary={"file_count": 0, "sample_files": []},
        )

        issue = GitHubIssueDraftOutput(
            repo="buildly/example-app",
            title="Refactor duplicate authentication validation logic",
            description="The audit found duplicated validation logic in multiple files.",
            labels=["refactor", "tech-debt"],
            priority="medium",
        )

        audit_output = RepoAuditOutput(
            repo_path=self.repo_path,
            summary=str(llm_summary.get("refactor_plan", "Audit completed")),
            security_findings=[str(item) for item in llm_summary.get("top_risks", risks)],
            duplicate_code_findings=[str(llm_summary.get("duplicate_code", "No duplicate analysis available"))],
            inefficiency_findings=["Review complexity hotspots from radon when available."],
            missing_test_findings=["Coverage verification pending."] ,
            recommended_refactor_path=[str(llm_summary.get("refactor_plan", "Plan review required"))],
            suggested_issues=[issue],
        )

        outputs = [
            BaseAgentOutput(
                agent_id=str(agent_id),
                run_id=run_id,
                output_type="repo_audit",
                summary=audit_output.summary,
                confidence_score=0.8,
                raw_data=audit_output.model_dump(),
                created_at=now,
            )
        ]

        actions = [
            ActionCreate(
                source_agent_id=str(agent_id),
                source_run_id=run_id,
                action_type="create_github_issue",
                title=issue.title,
                summary="Repo audit issue suggestion generated from static + LLM summary.",
                payload=issue.model_dump(),
                requires_approval=True,
            )
        ]

        return outputs, actions
