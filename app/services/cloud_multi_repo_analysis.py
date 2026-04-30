from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from app.services.llm_router import LLMRouter


class CloudMultiRepoAnalysisService:
    """Analyzes multiple repos together and maps cross-repo connections."""

    def __init__(self, llm_router: LLMRouter) -> None:
        self.llm_router = llm_router

    def run(self, payload: dict[str, object]) -> dict[str, object]:
        repo_paths = payload.get("repo_paths", [])
        if not isinstance(repo_paths, list):
            repo_paths = []
        source_run_id = str(payload.get("source_run_id", ""))
        focus = str(payload.get("focus", ""))

        repos = [Path(str(item)).resolve() for item in repo_paths if str(item).strip()]
        repo_summaries = [self._scan_repo(repo) for repo in repos]

        shared_libraries = self._shared_libraries(repo_summaries)
        cross_repo_connections = self._cross_repo_connections(repo_summaries)
        model_view_hotspots = self._model_view_hotspots(repo_summaries)

        llm_summary = self.llm_router.summarize_development_findings(
            objective=f"Cloud-native multi-repo analysis {focus}".strip(),
            static_results={"cloud_multi_repo": json.dumps(cross_repo_connections)[:2500]},
            file_summary={
                "repo_count": len(repo_summaries),
                "file_count": sum(int(item.get("file_count", 0)) for item in repo_summaries),
                "sample_files": [name for repo in repo_summaries for name in repo.get("sample_files", [])[:2]][:12],
            },
        )

        top_problems = self._build_top_problems(repo_summaries, cross_repo_connections, llm_summary)
        proposed_fixes = self._build_proposed_fixes(shared_libraries, llm_summary, focus)

        report = {
            "report_type": "cloud_multi_repo_audit",
            "source_run_id": source_run_id,
            "focus": focus,
            "created_at": datetime.utcnow().isoformat(),
            "repo_count": len(repo_summaries),
            "repos": repo_summaries,
            "cross_repo_connections": cross_repo_connections,
            "shared_libraries": shared_libraries,
            "model_view_hotspots": model_view_hotspots,
            "llm_summary": llm_summary,
            "top_problems": top_problems,
            "proposed_fixes": proposed_fixes,
            "executive_summary": llm_summary.get("refactor_plan") or "Multi-repo cloud analysis completed.",
            "status": "cloud_multi_repo_completed",
        }
        report_path = self._persist_report(report, source_run_id)
        report["report_path"] = str(report_path)
        return report

    def _scan_repo(self, repo: Path) -> dict[str, Any]:
        if not repo.exists() or not repo.is_dir():
            return {
                "repo_path": str(repo),
                "repo_name": repo.name,
                "exists": False,
                "file_count": 0,
                "sample_files": [],
                "imports": [],
                "libraries": [],
                "model_files": 0,
                "view_files": 0,
            }

        files = [path for path in repo.rglob("*") if path.is_file() and "/.git/" not in str(path)][:2000]
        imports: list[str] = []
        libraries: dict[str, int] = {}
        model_files = 0
        view_files = 0
        sample_files = [str(path.relative_to(repo)) for path in files[:20]]

        for path in files:
            lower_name = path.name.lower()
            if "model" in lower_name:
                model_files += 1
            if "view" in lower_name or "template" in lower_name:
                view_files += 1

            if path.suffix.lower() not in {".py", ".js", ".ts", ".tsx", ".jsx"}:
                continue
            try:
                text = path.read_text(errors="ignore")
            except Exception:
                continue

            for line in text.splitlines()[:400]:
                stripped = line.strip()
                if stripped.startswith("import "):
                    token = stripped.replace("import ", "").split(" ")[0].split(".")[0]
                    imports.append(token)
                elif stripped.startswith("from "):
                    token = stripped.replace("from ", "").split(" ")[0].split(".")[0]
                    imports.append(token)
                elif stripped.startswith("const ") and "require(" in stripped:
                    token = stripped.split("require(", 1)[1].split(")", 1)[0].strip("'\" ")
                    imports.append(token.split("/")[0])

        for token in imports:
            cleaned = token.strip()
            if not cleaned:
                continue
            libraries[cleaned] = libraries.get(cleaned, 0) + 1

        top_libs = sorted(libraries.items(), key=lambda item: item[1], reverse=True)[:25]
        return {
            "repo_path": str(repo),
            "repo_name": repo.name,
            "exists": True,
            "file_count": len(files),
            "sample_files": sample_files,
            "imports": imports[:300],
            "libraries": [{"name": name, "count": count} for name, count in top_libs],
            "model_files": model_files,
            "view_files": view_files,
        }

    def _shared_libraries(self, repos: list[dict[str, Any]]) -> list[dict[str, object]]:
        lib_map: dict[str, set[str]] = {}
        for repo in repos:
            repo_name = str(repo.get("repo_name", "unknown"))
            libs = repo.get("libraries", [])
            if not isinstance(libs, list):
                continue
            for lib in libs:
                if not isinstance(lib, dict):
                    continue
                name = str(lib.get("name", "")).strip()
                if not name:
                    continue
                lib_map.setdefault(name, set()).add(repo_name)

        result = [
            {"library": name, "repos": sorted(list(repo_names)), "repo_count": len(repo_names)}
            for name, repo_names in lib_map.items()
            if len(repo_names) > 1
        ]
        result.sort(key=lambda item: int(item["repo_count"]), reverse=True)
        return result[:30]

    def _cross_repo_connections(self, repos: list[dict[str, Any]]) -> list[str]:
        connections: list[str] = []
        shared = self._shared_libraries(repos)
        for item in shared[:15]:
            repos_csv = ", ".join(str(repo) for repo in item.get("repos", []))
            connections.append(f"Shared library {item.get('library')} across: {repos_csv}")
        if not connections and len(repos) > 1:
            connections.append("No obvious shared library signals were detected in current scan limits.")
        return connections

    def _model_view_hotspots(self, repos: list[dict[str, Any]]) -> list[str]:
        hotspots = []
        for repo in repos:
            repo_name = str(repo.get("repo_name", "unknown"))
            model_files = int(repo.get("model_files", 0))
            view_files = int(repo.get("view_files", 0))
            if model_files + view_files == 0:
                continue
            hotspots.append(f"{repo_name}: model_files={model_files}, view_files={view_files}")
        return hotspots[:20]

    def _build_top_problems(
        self,
        repos: list[dict[str, Any]],
        connections: list[str],
        llm_summary: dict[str, object],
    ) -> list[str]:
        problems: list[str] = []
        risks = llm_summary.get("top_risks", [])
        if isinstance(risks, list):
            problems.extend(str(item) for item in risks if str(item).strip())
        if len(repos) <= 1:
            problems.append("Multi-repo analysis received one or fewer repositories.")
        if not connections and len(repos) > 1:
            problems.append("Cross-repo dependency mapping was weak; imports may be inconsistent.")
        return problems[:20] or ["No high-severity multi-repo issues detected in this pass."]

    def _build_proposed_fixes(self, shared_libraries: list[dict[str, object]], llm_summary: dict[str, object], focus: str) -> list[str]:
        fixes: list[str] = []
        refactor_plan = str(llm_summary.get("refactor_plan", "")).strip()
        if refactor_plan:
            fixes.append(refactor_plan)
        if shared_libraries:
            fixes.append("Standardize shared library versions across repositories.")
        fixes.append("Define cross-repo ownership for model/view contracts and shared interfaces.")
        if focus:
            fixes.append(f"Prioritize remediation in requested focus area: {focus}")
        return fixes[:20]

    def _persist_report(self, report: dict[str, object], source_run_id: str) -> Path:
        reports_dir = Path("data/agent_outputs/cloud_multi_repo_reports")
        reports_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        suffix = source_run_id[:12] if source_run_id else "manual"
        file_path = reports_dir / f"cloud-multi-repo-{suffix}-{stamp}.json"
        file_path.write_text(json.dumps(report, indent=2))
        return file_path
