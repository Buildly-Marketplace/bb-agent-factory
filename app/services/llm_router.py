from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.config import settings


@dataclass(slots=True)
class OllamaModelProfile:
    name: str
    family: str
    parameter_size: str
    size_bytes: int
    capability: str


class LLMRouter:
    def __init__(self, base_url: str | None = None, config_path: Path | None = None, timeout_seconds: float = 4.0) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.config_path = config_path or settings.router_config_path
        self.timeout_seconds = timeout_seconds
        self.generation_timeout_seconds = settings.ollama_generation_timeout_seconds
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self._state = self._load_state()

    def route_for_category(self, category: str, task_size: str = "medium") -> str:
        if category == "development_task":
            return self._state["coding_model"]
        if task_size == "small":
            return self._state["small_task_model"]
        if task_size == "large" or category == "primary_objective":
            return self._state["large_task_model"]
        return self._state["default_model"]

    def test_and_configure(self, base_url: str | None = None) -> dict[str, object]:
        if base_url:
            self.base_url = base_url.rstrip("/")
            self._state["base_url"] = self.base_url
        profiles = self.discover_models()
        available_names = [profile.name for profile in profiles]

        self._state["default_model"] = self._pick_model(
            available_names,
            [self._state["default_model"], settings.local_default_model, "gemma4:latest", "gemma4"],
            fallback=available_names[0] if available_names else settings.local_default_model,
        )
        self._state["small_task_model"] = self._pick_model(
            available_names,
            ["gemma3:latest", "gemma3", self._state["small_task_model"], self._state["default_model"]],
            fallback=self._state["default_model"],
        )
        self._state["coding_model"] = self._pick_model(
            available_names,
            [self._state["coding_model"], settings.coding_model, "qwen2.5:7b", "qwen2.5", self._state["default_model"]],
            fallback=self._state["default_model"],
        )
        self._state["large_task_model"] = self._pick_model(
            available_names,
            [self._state["large_task_model"], "gemma4:latest", "gemma4", self._state["default_model"]],
            fallback=self._state["default_model"],
        )
        self._save_state()
        return self.metadata()

    def configure(
        self,
        *,
        base_url: str,
        default_model: str,
        small_task_model: str,
        coding_model: str,
        large_task_model: str,
    ) -> dict[str, object]:
        self.base_url = base_url.rstrip("/")
        self._state.update(
            {
                "base_url": self.base_url,
                "default_model": default_model,
                "small_task_model": small_task_model,
                "coding_model": coding_model,
                "large_task_model": large_task_model,
            }
        )
        self._save_state()
        return self.test_and_configure()

    def discover_models(self) -> list[OllamaModelProfile]:
        payload = self._fetch_tags_payload()
        models = payload.get("models", [])
        profiles: list[OllamaModelProfile] = []
        for model in models:
            details = model.get("details", {})
            name = model.get("name", "")
            family = details.get("family") or (details.get("families") or [""])[0]
            parameter_size = details.get("parameter_size", "")
            size_bytes = int(model.get("size", 0))
            profiles.append(
                OllamaModelProfile(
                    name=name,
                    family=family,
                    parameter_size=parameter_size,
                    size_bytes=size_bytes,
                    capability=self._classify_capability(name=name, family=family, parameter_size=parameter_size, size_bytes=size_bytes),
                )
            )
        profiles.sort(key=lambda item: item.size_bytes)
        return profiles

    def metadata(self) -> dict[str, object]:
        status = self.connection_status()
        configured_fallback_model = self._configured_fallback_model()
        available_models = [
            {
                "name": profile.name,
                "family": profile.family,
                "parameter_size": profile.parameter_size,
                "size_bytes": profile.size_bytes,
                "capability": profile.capability,
            }
            for profile in status["models"]
        ]
        return {
            "local_default_model": self._state["default_model"],
            "small_task_model": self._state["small_task_model"],
            "coding_model": self._state["coding_model"],
            "large_task_model": self._state["large_task_model"],
            "fallback_model": settings.fallback_model,
            "configured_fallback_model": configured_fallback_model,
            "fallback_configured": configured_fallback_model is not None,
            "hosted_enabled": settings.hosted_llm_enabled,
            "ollama_base_url": self.base_url,
            "ollama_reachable": status["reachable"],
            "ollama_error": status["error"],
            "available_models": available_models,
        }

    def connection_status(self) -> dict[str, object]:
        try:
            models = self.discover_models()
            return {"reachable": True, "error": None, "models": models}
        except Exception as exc:
            return {"reachable": False, "error": str(exc), "models": []}

    def generate_plan(self, category: str, objective: str) -> dict[str, str]:
        model = self.route_for_category(category, task_size="medium")
        fallback_model = self._configured_fallback_model()
        system_prompt = (
            "You are Prime's local planning model. Provide concise, actionable plans for governed agents. "
            "Respect human approval gates and local-first constraints."
        )
        user_prompt = (
            f"Create a short execution plan for a {category} agent with objective: {objective}. "
            "Respond in 3-5 sentences and mention any approval-sensitive steps."
        )
        try:
            summary = self._generate_text_response(system_prompt=system_prompt, user_prompt=user_prompt, model=model)
            return {
                "status": "completed",
                "model": model,
                "summary": summary,
                "warning": "",
                "fallback_used": "false",
                "hosted_fallback": fallback_model or "",
            }
        except Exception as exc:
            error_message = self._format_exception_message(exc)
            if fallback_model:
                return {
                    "status": "fallback",
                    "model": model,
                    "summary": f"Fallback planning summary for {category}: review the objective, gather local evidence, and hold approval-sensitive actions for human review.",
                    "warning": f"Local model {model} failed: {error_message}. A secondary model is configured ({fallback_model}), so a degraded fallback summary was returned.",
                    "fallback_used": "true",
                    "hosted_fallback": fallback_model,
                }
            return {
                "status": "failed",
                "model": model,
                "summary": "",
                "warning": f"Local model {model} failed: {error_message}. No secondary LLM is configured, so no fallback plan was generated.",
                "fallback_used": "false",
                "hosted_fallback": "",
            }

    def summarize_development_findings(
        self,
        objective: str,
        static_results: dict[str, str],
        file_summary: dict[str, object],
    ) -> dict[str, object]:
        risks = [name for name, output in static_results.items() if output not in {"not installed", ""}]
        model = self.route_for_category("development_task", task_size="large")
        fallback_model = self._configured_fallback_model()
        system_prompt = (
            "You are a cautious local code audit model. Summarize static analysis outputs into structured JSON only. "
            "Do not recommend automatic file changes or direct external actions."
        )
        user_prompt = (
            "Summarize the following repo audit context as JSON with keys: "
            "top_risks, duplicate_code, security_concerns, refactor_plan, suggested_github_issues.\n\n"
            f"Objective: {objective}\n"
            f"Static tool results: {json.dumps(static_results)}\n"
            f"File scan summary: {json.dumps(file_summary)}\n"
            "Requirements: top_risks and suggested_github_issues must be arrays of strings."
        )
        try:
            response = self._generate_json_response(system_prompt=system_prompt, user_prompt=user_prompt, model=model)
            return {
                "status": "completed",
                "model": model,
                "warning": "",
                "fallback_used": False,
                "hosted_fallback": fallback_model,
                "top_risks": self._coerce_string_list(response.get("top_risks")) or risks or ["No local static tools were available; analysis is limited."],
                "duplicate_code": str(response.get("duplicate_code", "Use radon or semgrep output when installed.")),
                "security_concerns": str(response.get("security_concerns", "Draft summary based on installed static tools only.")),
                "refactor_plan": str(response.get("refactor_plan", f"Review {file_summary.get('file_count', 0)} files for simplification and missing tests.")),
                "suggested_github_issues": self._coerce_string_list(response.get("suggested_github_issues")) or [
                    f"Audit follow-up for objective: {objective}",
                    "Add missing automated checks where coverage is weak.",
                ],
            }
        except Exception as exc:
            error_message = self._format_exception_message(exc)
            warning = (
                f"Local model {model} failed: {error_message}. "
                + (
                    f"A secondary model is configured ({fallback_model}), so a degraded fallback summary was returned."
                    if fallback_model
                    else "No secondary LLM is configured, so this report is limited to deterministic local analysis."
                )
            )
            return {
                "status": "fallback" if fallback_model else "failed",
                "model": model,
                "warning": warning,
                "fallback_used": bool(fallback_model),
                "hosted_fallback": fallback_model,
                "top_risks": risks or ["No local static tools were available; analysis is limited."],
                "duplicate_code": "Unavailable because the local LLM summary failed; use radon or semgrep output when installed.",
                "security_concerns": "Limited to deterministic static-tool output because the local LLM summary failed.",
                "refactor_plan": f"Review {file_summary.get('file_count', 0)} files manually and re-run after restoring LLM connectivity.",
                "suggested_github_issues": [
                    f"Audit follow-up for objective: {objective}",
                    "Restore local LLM connectivity or configure a secondary LLM for fallback.",
                ],
            }

    def _fetch_tags_payload(self) -> dict[str, object]:
        response = httpx.get(f"{self.base_url}/api/tags", timeout=self.timeout_seconds)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Unexpected Ollama response payload.")
        return payload

    def _generate_text_response(self, *, system_prompt: str, user_prompt: str, model: str) -> str:
        payload = self._request_chat_completion(system_prompt=system_prompt, user_prompt=user_prompt, model=model)
        content = payload.get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Ollama returned an empty response.")
        return content.strip()

    def _generate_json_response(self, *, system_prompt: str, user_prompt: str, model: str) -> dict[str, Any]:
        text = self._generate_text_response(system_prompt=system_prompt, user_prompt=user_prompt, model=model)
        cleaned = self._strip_code_fences(text)
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            raise ValueError("Expected a JSON object from Ollama.")
        return parsed

    def _request_chat_completion(self, *, system_prompt: str, user_prompt: str, model: str) -> dict[str, Any]:
        response = httpx.post(
            f"{self.base_url}/api/chat",
            json={
                "model": model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=self.generation_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Unexpected Ollama chat response payload.")
        return payload

    def _load_state(self) -> dict[str, str]:
        defaults = {
            "base_url": self.base_url,
            "default_model": settings.local_default_model,
            "small_task_model": settings.local_default_model,
            "coding_model": settings.coding_model,
            "large_task_model": settings.local_default_model,
        }
        if not self.config_path.exists():
            return defaults
        stored = json.loads(self.config_path.read_text())
        if not isinstance(stored, dict):
            return defaults
        return {**defaults, **{key: str(value) for key, value in stored.items() if value is not None}}

    def _save_state(self) -> None:
        self.config_path.write_text(json.dumps(self._state, indent=2))

    def _strip_code_fences(self, value: str) -> str:
        cleaned = value.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        return cleaned.strip()

    def _coerce_string_list(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item).strip()]

    def _configured_fallback_model(self) -> str | None:
        if not settings.hosted_llm_enabled:
            return None
        fallback_model = settings.fallback_model.strip()
        if not fallback_model or fallback_model.lower().endswith("disabled"):
            return None
        return fallback_model

    def _format_exception_message(self, exc: Exception) -> str:
        message = str(exc).strip()
        return message or exc.__class__.__name__

    def _pick_model(self, available: list[str], preferred: list[str], fallback: str) -> str:
        for candidate in preferred:
            if not candidate:
                continue
            matched = self._find_matching_model(available, candidate)
            if matched:
                return matched
        return fallback

    def _find_matching_model(self, available: list[str], requested: str) -> str | None:
        normalized_requested = self._normalize_model_name(requested)
        for candidate in available:
            if self._normalize_model_name(candidate) == normalized_requested:
                return candidate
        return None

    def _normalize_model_name(self, value: str) -> str:
        normalized = value.lower().strip()
        if ":" not in normalized:
            normalized = f"{normalized}:latest"
        return normalized

    def _classify_capability(self, *, name: str, family: str, parameter_size: str, size_bytes: int) -> str:
        descriptor = f"{name} {family} {parameter_size}".lower()
        if "coder" in descriptor or "qwen" in descriptor:
            return "coding"
        param_match = re.search(r"([0-9]+(?:\.[0-9]+)?)b", parameter_size.lower())
        if param_match:
            billions = float(param_match.group(1))
            if billions <= 5:
                return "small"
            if billions >= 8:
                return "large"
        if size_bytes <= 5_000_000_000:
            return "small"
        if size_bytes >= 9_000_000_000:
            return "large"
        return "general"
