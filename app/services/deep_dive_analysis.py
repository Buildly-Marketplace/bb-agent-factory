from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from app.services.llm_router import LLMRouter


class DeepDiveAnalysisService:
    """Performs a longer repo inspection pass for development workflows."""

    def __init__(self, llm_router: LLMRouter) -> None:
        self.llm_router = llm_router

    def run(self, payload: dict[str, object]) -> dict[str, object]:
        repo_path = Path(str(payload.get("repo_path", "."))).resolve()
        focus = str(payload.get("focus", ""))
        source_run_id = str(payload.get("source_run_id", ""))

        file_summary = self._scan_repo(repo_path)
        static_results = self._run_static_tools(repo_path)

        objective = "Deep-dive repository inspection"
        if focus:
            objective += f" focused on: {focus}"

        llm_summary = self.llm_router.summarize_development_findings(
            objective=objective,
            static_results=static_results,
            file_summary=file_summary,
        )

        top_problems = self._build_top_problems(static_results=static_results, llm_summary=llm_summary)
        proposed_fixes = self._build_proposed_fixes(llm_summary=llm_summary, focus=focus)

        report = {
            "report_type": "deep_repo_audit",
            "source_run_id": source_run_id,
            "repo_path": str(repo_path),
            "focus": focus,
            "created_at": datetime.utcnow().isoformat(),
            "scan_summary": file_summary,
            "static_tool_results": static_results,
            "llm_summary": llm_summary,
            "top_problems": top_problems,
            "proposed_fixes": proposed_fixes,
            "executive_summary": llm_summary.get("refactor_plan") or "Deep-dive inspection completed.",
        }

        report_path = self._persist_report(report, source_run_id=source_run_id)
        report["report_path"] = str(report_path)
        report["status"] = "deep_dive_completed"
        return report

    def _scan_repo(self, repo_path: Path) -> dict[str, object]:
        files: list[Path] = []
        extension_counts: dict[str, int] = {}
        line_count_total = 0
        todo_hits = 0

        if not repo_path.exists() or not repo_path.is_dir():
            return {
                "repo_exists": False,
                "file_count": 0,
                "line_count_total": 0,
                "sample_files": [],
                "extension_counts": {},
                "todo_hits": 0,
            }

        for path in repo_path.rglob("*"):
            if not path.is_file():
                continue
            if "/.git/" in str(path):
                continue
            files.append(path)
            if len(files) > 1500:
                break

        for path in files:
            ext = path.suffix.lower() or "(no_ext)"
            extension_counts[ext] = extension_counts.get(ext, 0) + 1

            try:
                text = path.read_text(errors="ignore")
            except Exception:
                continue

            line_count_total += text.count("\n") + (1 if text else 0)
            todo_hits += text.lower().count("todo") + text.lower().count("fixme")

        sorted_exts = sorted(extension_counts.items(), key=lambda item: item[1], reverse=True)[:12]
        sample_files = [str(path.relative_to(repo_path)) for path in files[:25]]
        return {
            "repo_exists": True,
            "file_count": len(files),
            "line_count_total": line_count_total,
            "sample_files": sample_files,
            "extension_counts": [{"extension": name, "count": count} for name, count in sorted_exts],
            "todo_hits": todo_hits,
        }

    def _run_static_tools(self, repo_path: Path) -> dict[str, str]:
        tools = {
            "ruff": ["ruff", str(repo_path)],
            "bandit": ["bandit", "-r", str(repo_path)],
            "semgrep": ["semgrep", "--quiet", "--config", "auto", str(repo_path)],
            "radon": ["radon", "cc", "-s", str(repo_path)],
            "pytest": ["pytest", "-q", str(repo_path)],
        }
        results: dict[str, str] = {}
        for tool, command in tools.items():
            if shutil.which(tool) is None:
                results[tool] = "not installed"
                continue
            try:
                completed = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
            except Exception as exc:  # pragma: no cover - defensive fallback
                results[tool] = str(exc)
                continue
            output = completed.stdout or completed.stderr or f"exit={completed.returncode}"
            results[tool] = output[:2500]
        return results

    def _build_top_problems(self, *, static_results: dict[str, str], llm_summary: dict[str, object]) -> list[str]:
        problems: list[str] = []
        llm_risks = llm_summary.get("top_risks", [])
        if isinstance(llm_risks, list):
            problems.extend(str(item) for item in llm_risks if str(item).strip())

        for tool, output in static_results.items():
            lowered = output.lower()
            if output in {"not installed", ""}:
                continue
            if "error" in lowered or "warning" in lowered or "fail" in lowered:
                problems.append(f"{tool} reported potential issues.")

        seen: set[str] = set()
        deduped: list[str] = []
        for item in problems:
            key = item.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped[:12] or ["No major issues were surfaced by current static tools."]

    def _build_proposed_fixes(self, *, llm_summary: dict[str, object], focus: str) -> list[str]:
        fixes: list[str] = []
        refactor_plan = str(llm_summary.get("refactor_plan", "")).strip()
        if refactor_plan:
            fixes.append(refactor_plan)

        suggested_issues = llm_summary.get("suggested_github_issues", [])
        if isinstance(suggested_issues, list):
            fixes.extend(f"Track fix as issue: {item}" for item in suggested_issues if str(item).strip())

        if focus:
            fixes.append(f"Prioritize fixes related to focus area: {focus}")

        return fixes[:12] or ["Create remediation issues and prioritize by production risk."]

    def _persist_report(self, report: dict[str, object], *, source_run_id: str) -> Path:
        reports_dir = Path("data/agent_outputs/deep_dive_reports")
        reports_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        suffix = source_run_id[:12] if source_run_id else "manual"
        file_path = reports_dir / f"deep-dive-{suffix}-{stamp}.json"
        file_path.write_text(json.dumps(report, indent=2))
        return file_path
