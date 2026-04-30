from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

from app.schemas.action import ActionCreate
from app.schemas.output import BaseAgentOutput, GitHubIssueDraftOutput, RepoAuditOutput


class RepoAuditExampleAgent:
    def __init__(
        self,
        llm_router,
        static_tool_results: dict[str, str],
        repo_path: str,
        file_summary: dict[str, object] | None = None,
    ) -> None:
        self.llm_router = llm_router
        self.static_tool_results = static_tool_results
        self.repo_path = repo_path
        self.file_summary = file_summary or {"file_count": 0, "sample_files": []}

    def run(self, *, agent_id: int, run_id: str) -> tuple[list[BaseAgentOutput], list[ActionCreate]]:
        now = datetime.utcnow()
        risks = [tool for tool, output in self.static_tool_results.items() if output not in {"", "not installed"}]

        llm_summary = self.llm_router.summarize_development_findings(
            objective="Audit local repository for security and maintainability risks",
            static_results=self.static_tool_results,
            file_summary=self.file_summary,
        )

        repo_reference = self._resolve_repo_reference(Path(self.repo_path))

        issue = GitHubIssueDraftOutput(
            repo=repo_reference,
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

    def _resolve_repo_reference(self, repo_path: Path) -> str:
        if not repo_path.exists():
            return "unknown/local-repo"

        command = ["git", "-C", str(repo_path), "config", "--get", "remote.origin.url"]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False)
        remote_url = (completed.stdout or "").strip()
        if remote_url:
            parsed = self._parse_remote_slug(remote_url)
            if parsed:
                return parsed

        return f"local/{repo_path.resolve().name}"

    def _parse_remote_slug(self, remote_url: str) -> str | None:
        candidate = remote_url.strip().removesuffix(".git")
        if ":" in candidate and "@" in candidate:
            candidate = candidate.split(":", 1)[1]
        if candidate.startswith("http://") or candidate.startswith("https://"):
            parts = candidate.split("/")
            if len(parts) >= 2:
                tail = "/".join(parts[-2:])
                if "/" in tail:
                    return tail
        if "/" in candidate:
            return "/".join(candidate.split("/")[-2:])
        return None
