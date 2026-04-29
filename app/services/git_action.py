from __future__ import annotations

import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class GitActionService:
    """Safe, local-first git operations for committing diagnostic fixes.

    Keeps changes on a feature branch and never force-pushes.
    All destructive operations (push) require a separate, explicit call so
    the approval gate can sit between them.
    """

    def __init__(self, repo_root: Path | None = None) -> None:
        self.root = repo_root or _REPO_ROOT

    # ─── repo state ───────────────────────────────────────────────────────────

    def is_git_repo(self) -> bool:
        result = self._run(["git", "rev-parse", "--git-dir"], check=False)
        return result.returncode == 0

    def ensure_init(self) -> str:
        if self.is_git_repo():
            return "already initialized"
        self._run(["git", "init"])
        self._ensure_gitignore()
        self._run(["git", "add", ".gitignore"])
        self._run(["git", "commit", "-m", "chore: initial repository setup"])
        return "initialized"

    def current_branch(self) -> str:
        result = self._run(["git", "rev-parse", "--abbrev-ref", "HEAD"], check=False)
        if result.returncode != 0:
            return "HEAD"
        return result.stdout.strip()

    def remote_url(self) -> str | None:
        result = self._run(["git", "remote", "get-url", "origin"], check=False)
        if result.returncode != 0:
            return None
        url = result.stdout.strip()
        return url or None

    def pr_url_hint(self, branch: str) -> str | None:
        remote = self.remote_url()
        if remote is None:
            return None
        # Normalize SSH to HTTPS for PR URL construction.
        https = re.sub(r"^git@([^:]+):", r"https://\1/", remote)
        https = https.rstrip("/").removesuffix(".git")
        return f"{https}/compare/{branch}?expand=1"

    # ─── diff and status ──────────────────────────────────────────────────────

    def changed_tracked_files(self, paths: list[str]) -> list[str]:
        """Return only the files from `paths` that git considers modified or new."""
        if not paths:
            return []
        args = ["git", "status", "--porcelain", "--", *paths]
        result = self._run(args, check=False)
        changed: list[str] = []
        for line in result.stdout.splitlines():
            code = line[:2].strip()
            filename = line[3:].strip()
            if code and filename:
                changed.append(filename)
        return changed

    def unified_diff(self, paths: list[str], max_bytes: int = 6000) -> str:
        """Return a unified diff for the given paths (staged or unstaged)."""
        if not paths:
            return ""
        result = self._run(["git", "diff", "HEAD", "--", *paths], check=False)
        diff = result.stdout
        if not diff.strip():
            result = self._run(["git", "diff", "--", *paths], check=False)
            diff = result.stdout
        if len(diff) > max_bytes:
            diff = diff[:max_bytes] + "\n... (diff truncated)"
        return diff or "(no diff available; files may be untracked)"

    # ─── commit workflow ──────────────────────────────────────────────────────

    def build_commit_proposal(
        self,
        *,
        title: str,
        changes_summary: str,
        files: list[str],
    ) -> dict[str, Any]:
        ts = datetime.utcnow().strftime("%Y%m%d-%H%M")
        branch = f"fix/diag-{ts}"
        commit_message = f"fix: {title} [{ts}]\n\n{changes_summary}"
        diff = self.unified_diff(files)
        changed = self.changed_tracked_files(files)
        remote = self.remote_url()
        return {
            "branch": branch,
            "commit_message": commit_message,
            "files": files,
            "changed_files": changed,
            "diff": diff,
            "changes_summary": changes_summary,
            "remote_url": remote,
            "pr_url_hint": self.pr_url_hint(branch),
            "has_remote": remote is not None,
        }

    def execute_commit(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Apply the commit proposal: init if needed, branch, stage, commit."""
        init_status = self.ensure_init()
        branch: str = payload["branch"]
        commit_message: str = payload["commit_message"]
        files: list[str] = payload.get("files", [])

        base_branch = self.current_branch()
        if base_branch in ("HEAD", branch):
            self._run(["git", "checkout", "-b", branch])
        else:
            self._run(["git", "checkout", "-b", branch])

        if files:
            self._run(["git", "add", "--", *files])
        else:
            self._run(["git", "add", "--all"])

        commit_result = self._run(
            ["git", "commit", "-m", commit_message], check=False
        )
        if commit_result.returncode != 0:
            if "nothing to commit" in commit_result.stdout + commit_result.stderr:
                return {
                    "status": "nothing_to_commit",
                    "branch": branch,
                    "init": init_status,
                    "message": "No file changes were staged; commit skipped.",
                }
            return {
                "status": "commit_failed",
                "branch": branch,
                "init": init_status,
                "message": commit_result.stderr.strip() or commit_result.stdout.strip(),
            }

        hash_result = self._run(["git", "rev-parse", "--short", "HEAD"], check=False)
        commit_hash = hash_result.stdout.strip() if hash_result.returncode == 0 else "unknown"
        return {
            "status": "committed",
            "branch": branch,
            "commit_hash": commit_hash,
            "init": init_status,
            "message": f"Committed as {commit_hash} on {branch}.",
        }

    def execute_push(self, branch: str) -> dict[str, Any]:
        """Push branch to origin. Separate from commit so approval can gate it."""
        remote = self.remote_url()
        if remote is None:
            return {
                "status": "no_remote",
                "message": (
                    "No remote 'origin' is configured. "
                    "Add one with: git remote add origin <url>"
                ),
                "pr_url_hint": None,
            }
        push_result = self._run(
            ["git", "push", "--set-upstream", "origin", branch], check=False
        )
        if push_result.returncode != 0:
            return {
                "status": "push_failed",
                "message": push_result.stderr.strip() or push_result.stdout.strip(),
            }
        return {
            "status": "pushed",
            "branch": branch,
            "remote": remote,
            "pr_url_hint": self.pr_url_hint(branch),
            "message": f"Branch '{branch}' pushed to origin.",
        }

    # ─── internal ─────────────────────────────────────────────────────────────

    def _run(self, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(self.root),
            check=check,
        )

    def _ensure_gitignore(self) -> None:
        path = self.root / ".gitignore"
        default_ignores = "\n".join([
            "# Runtime data",
            "data/agent_factory.db",
            "data/llm_router_config.json",
            "__pycache__/",
            "*.py[cod]",
            "*.egg-info/",
            ".venv/",
            "venv/",
            ".env",
            "",
        ])
        if path.exists():
            existing = path.read_text()
            # Only add missing entries, never overwrite.
            additions = [
                line for line in default_ignores.splitlines()
                if line and not line.startswith("#") and line not in existing
            ]
            if additions:
                with path.open("a") as f:
                    f.write("\n# Added by bb-agent-factory diagnostic service\n")
                    f.write("\n".join(additions) + "\n")
        else:
            path.write_text(default_ignores)
