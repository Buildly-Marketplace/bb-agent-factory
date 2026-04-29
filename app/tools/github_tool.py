from __future__ import annotations


class GitHubTool:
    def run(self, payload: dict[str, object]) -> list[dict[str, str]]:
        summary = payload.get("summary", {})
        issues = summary.get("suggested_github_issues", []) if isinstance(summary, dict) else []
        return [
            {
                "title": str(issue),
                "body": "Draft issue only. Human approval required before posting.",
                "status": "draft",
            }
            for issue in issues
        ]
