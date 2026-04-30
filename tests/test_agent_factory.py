from pathlib import Path
import json

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.factory import AgentFactory
from app.agents.permissions import PermissionValidationError, validate_template_permissions
from app.agents.registry import TemplateRegistry
from app.agents.templates import AgentTemplate
from app.database import Base
from app.models.agent import AgentRecord
from app.models.action import ActionRecord
from app.models.agent_run import AgentRunRecord
from app.models.output import AgentOutputRecord
from app.models.approval import ApprovalRecord
from app.models.approval_decision import ApprovalDecisionRecord
from app.models.audit_log import AuditLogRecord
from app.services.llm_router import LLMRouter
from app.config import settings
from app.services.approval_service import ApprovalService
from app.services.report_formatter import build_output_report_html
from app.services.tool_registry import ToolRegistry
from app.agents.runner import AgentRunner
from app.agents.examples.repo_audit import RepoAuditExampleAgent


def make_session(tmp_path: Path) -> tuple[Session, TemplateRegistry]:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)()
    registry = TemplateRegistry(tmp_path / "templates", tmp_path / "docs")
    registry.seed_defaults()
    return session, registry


def test_creating_a_draft_agent(tmp_path: Path) -> None:
    session, registry = make_session(tmp_path)
    record = AgentFactory(session, registry).create_from_request(
        "Create an agent that checks GitHub repos every Friday, finds stale issues, summarizes risks, and drafts tickets."
    )

    assert record.status == "draft"
    assert record.category == "development_task"
    assert "github" in record.allowed_tools_csv


def test_validating_permissions(tmp_path: Path) -> None:
    _, registry = make_session(tmp_path)
    template = registry.get_template("lead-research-agent")
    assert template is not None
    permissions = validate_template_permissions(template)
    assert permissions["can_send_email"] is False


def test_rejecting_unsafe_permissions() -> None:
    template = AgentTemplate(
        id="unsafe",
        name="Unsafe",
        description="Unsafe",
        category="business_task",
        objective="Unsafe",
        system_prompt="Unsafe",
        allowed_tools=["email_draft"],
        can_send_external_messages=True,
    )
    try:
        validate_template_permissions(template)
    except PermissionValidationError:
        assert True
    else:
        assert False


def test_approving_an_agent(tmp_path: Path) -> None:
    session, registry = make_session(tmp_path)
    record = AgentFactory(session, registry).create_from_request("Create a daily business development agent for lead research.")
    approval = session.scalars(select(ApprovalRecord).where(ApprovalRecord.agent_id == record.id)).first()
    assert approval is not None
    approval.status = "approved"
    record.status = "approved"
    session.commit()
    refreshed = session.get(AgentRecord, record.id)
    assert refreshed is not None
    assert refreshed.status == "approved"


def test_running_an_agent_manually(tmp_path: Path) -> None:
    session, registry = make_session(tmp_path)
    record = AgentFactory(session, registry).create_from_request("Create a repo audit agent for a local repo.")
    result = AgentRunner(session, ToolRegistry(), LLMRouter()).run_once(record, target_path=str(tmp_path))
    assert result["agent_id"] == record.template_id
    assert result["run_id"]
    assert result["outputs_created"] >= 1
    assert result["actions_created"] >= 1


def test_runner_creates_outputs_actions_and_run_records(tmp_path: Path) -> None:
    session, registry = make_session(tmp_path)
    record = AgentFactory(session, registry).create_from_request("Create a lead research agent for AI startups.")

    summary = AgentRunner(session, ToolRegistry(), LLMRouter()).run_once(record, target_path=str(tmp_path))

    run = session.scalars(select(AgentRunRecord).where(AgentRunRecord.run_id == summary["run_id"])).first()
    outputs = session.scalars(select(AgentOutputRecord).where(AgentOutputRecord.run_id == summary["run_id"])).all()
    actions = session.scalars(select(ActionRecord).where(ActionRecord.source_run_id == summary["run_id"])).all()

    assert run is not None
    assert outputs
    assert actions
    assert all(item.status == "pending_approval" for item in actions)


def test_approval_lifecycle_blocks_execution_until_approved(tmp_path: Path) -> None:
    session, registry = make_session(tmp_path)
    record = AgentFactory(session, registry).create_from_request("Create a lead research agent for AI startups.")
    summary = AgentRunner(session, ToolRegistry(), LLMRouter()).run_once(record, target_path=str(tmp_path))
    action = session.scalars(select(ActionRecord).where(ActionRecord.source_run_id == summary["run_id"])).first()
    assert action is not None

    service = ApprovalService(session)

    try:
        service.execute_action(action.id)
    except Exception:
        assert True
    else:
        assert False

    approved = service.approve_action(action.id, edited_payload={"edited": True}, reason="looks good")
    assert approved.status == "approved"

    executed = service.execute_action(action.id)
    assert executed.status == "executed"


def test_rejecting_action_records_decision(tmp_path: Path) -> None:
    session, registry = make_session(tmp_path)
    record = AgentFactory(session, registry).create_from_request("Create a lead research agent for AI startups.")
    summary = AgentRunner(session, ToolRegistry(), LLMRouter()).run_once(record, target_path=str(tmp_path))
    action = session.scalars(select(ActionRecord).where(ActionRecord.source_run_id == summary["run_id"])).first()
    assert action is not None

    rejected = ApprovalService(session).reject_action(action.id, "insufficient context")
    decisions = session.scalars(select(ApprovalDecisionRecord).where(ApprovalDecisionRecord.action_id == action.id)).all()

    assert rejected.status == "rejected"
    assert decisions


def test_writing_audit_logs_for_action_decisions(tmp_path: Path) -> None:
    session, registry = make_session(tmp_path)
    record = AgentFactory(session, registry).create_from_request("Create a lead research agent for AI startups.")
    summary = AgentRunner(session, ToolRegistry(), LLMRouter()).run_once(record, target_path=str(tmp_path))
    action = session.scalars(select(ActionRecord).where(ActionRecord.source_run_id == summary["run_id"])).first()
    assert action is not None

    service = ApprovalService(session)
    service.approve_action(action.id, edited_payload=None, reason="approved for draft handling")
    service.execute_action(action.id)

    logs = session.scalars(select(AuditLogRecord).where(AuditLogRecord.action_id == action.id)).all()
    assert logs


def test_creating_and_listing_templates(tmp_path: Path) -> None:
    _, registry = make_session(tmp_path)
    template = AgentTemplate(
        id="custom-template",
        name="Custom Template",
        description="Custom",
        category="personal_task",
        objective="Track routines",
        system_prompt="Help with routines",
        allowed_tools=["web_research"],
    )
    registry.save_template(template)
    template_ids = {item.id for item in registry.list_templates()}
    assert "custom-template" in template_ids


def test_writing_audit_logs(tmp_path: Path) -> None:
    session, registry = make_session(tmp_path)
    record = AgentFactory(session, registry).create_from_request("Create a founder dashboard agent.")
    logs = session.scalars(select(AuditLogRecord).where(AuditLogRecord.agent_id == record.id)).all()
    assert logs


def test_llm_router_prefers_gemma4_when_available(tmp_path: Path, monkeypatch) -> None:
    router = LLMRouter(base_url="http://alderaan.home:11434", config_path=tmp_path / "router.json")

    monkeypatch.setattr(
        router,
        "_fetch_tags_payload",
        lambda: {
            "models": [
                {"name": "qwen2.5:7b", "size": 4683087332, "details": {"family": "qwen2", "parameter_size": "7.6B"}},
                {"name": "gemma4:latest", "size": 9608350718, "details": {"family": "gemma4", "parameter_size": "8.0B"}},
                {"name": "gemma3:latest", "size": 3338801804, "details": {"family": "gemma3", "parameter_size": "4.3B"}},
            ]
        },
    )

    metadata = router.test_and_configure()

    assert metadata["local_default_model"] == "gemma4:latest"
    assert metadata["small_task_model"] == "gemma3:latest"
    assert metadata["coding_model"] == "qwen2.5:7b"
    assert metadata["large_task_model"] == "gemma4:latest"


def test_llm_router_persists_user_selection(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "router.json"
    router = LLMRouter(base_url="http://alderaan.home:11434", config_path=config_path)

    monkeypatch.setattr(
        router,
        "_fetch_tags_payload",
        lambda: {
            "models": [
                {"name": "qwen2.5:7b", "size": 4683087332, "details": {"family": "qwen2", "parameter_size": "7.6B"}},
                {"name": "gemma4:latest", "size": 9608350718, "details": {"family": "gemma4", "parameter_size": "8.0B"}},
                {"name": "gemma3:latest", "size": 3338801804, "details": {"family": "gemma3", "parameter_size": "4.3B"}},
            ]
        },
    )

    router.configure(
        base_url="http://alderaan.home:11434",
        default_model="gemma4:latest",
        small_task_model="gemma3:latest",
        coding_model="qwen2.5:7b",
        large_task_model="gemma4:latest",
    )

    saved = json.loads(config_path.read_text())
    assert saved["base_url"] == "http://alderaan.home:11434"
    assert saved["coding_model"] == "qwen2.5:7b"


def test_llm_router_generate_plan_uses_live_chat_response(tmp_path: Path, monkeypatch) -> None:
    router = LLMRouter(base_url="http://alderaan.home:11434", config_path=tmp_path / "router.json")

    monkeypatch.setattr(
        router,
        "_request_chat_completion",
        lambda **_: {"message": {"content": "Review the objective, gather evidence, and queue approval-sensitive actions for human review."}},
    )

    result = router.generate_plan("business_task", "Draft a founder outreach workflow")

    assert result["status"] == "completed"
    assert result["model"]
    assert "human review" in result["summary"].lower()
    assert result["warning"] == ""


def test_llm_router_summarize_development_findings_uses_live_json(tmp_path: Path, monkeypatch) -> None:
    router = LLMRouter(base_url="http://alderaan.home:11434", config_path=tmp_path / "router.json")

    monkeypatch.setattr(
        router,
        "_request_chat_completion",
        lambda **_: {
            "message": {
                "content": json.dumps(
                    {
                        "top_risks": ["bandit findings need review"],
                        "duplicate_code": "Repeated helper logic appears in two modules.",
                        "security_concerns": "Potential insecure defaults detected.",
                        "refactor_plan": "Consolidate shared helpers and add tests.",
                        "suggested_github_issues": ["Review security warnings", "Refactor duplicate helpers"],
                    }
                )
            }
        },
    )

    result = router.summarize_development_findings(
        "Audit the repo",
        {"bandit": "warning output", "ruff": "not installed"},
        {"file_count": 4},
    )

    assert result["status"] == "completed"
    assert result["top_risks"] == ["bandit findings need review"]
    assert result["suggested_github_issues"] == ["Review security warnings", "Refactor duplicate helpers"]


def test_llm_router_does_not_fallback_without_secondary_model(tmp_path: Path, monkeypatch) -> None:
    router = LLMRouter(base_url="http://alderaan.home:11434", config_path=tmp_path / "router.json")

    monkeypatch.setattr(settings, "hosted_llm_enabled", False)
    monkeypatch.setattr(settings, "fallback_model", "hosted-openai-disabled")
    monkeypatch.setattr(router, "_request_chat_completion", lambda **_: (_ for _ in ()).throw(RuntimeError("ollama unavailable")))

    result = router.generate_plan("business_task", "Draft a founder outreach workflow")

    assert result["status"] == "failed"
    assert result["summary"] == ""
    assert result["hosted_fallback"] == ""
    assert "No secondary LLM is configured" in result["warning"]


def test_llm_router_reports_degraded_fallback_when_secondary_model_exists(tmp_path: Path, monkeypatch) -> None:
    router = LLMRouter(base_url="http://alderaan.home:11434", config_path=tmp_path / "router.json")

    monkeypatch.setattr(settings, "hosted_llm_enabled", True)
    monkeypatch.setattr(settings, "fallback_model", "gpt-4.1-mini")
    monkeypatch.setattr(router, "_request_chat_completion", lambda **_: (_ for _ in ()).throw(RuntimeError("ollama unavailable")))

    result = router.generate_plan("business_task", "Draft a founder outreach workflow")

    assert result["status"] == "fallback"
    assert result["hosted_fallback"] == "gpt-4.1-mini"
    assert result["fallback_used"] == "true"
    assert "secondary model is configured" in result["warning"]


def test_repo_audit_uses_real_repo_reference(tmp_path: Path) -> None:
    router = LLMRouter(base_url="http://example.invalid:11434", config_path=tmp_path / "router.json")
    agent = RepoAuditExampleAgent(
        router,
        static_tool_results={"ruff": "warning: test"},
        repo_path=str(tmp_path),
        file_summary={"file_count": 1, "sample_files": ["main.py"]},
    )

    repo_ref = agent._resolve_repo_reference(tmp_path)

    assert repo_ref.startswith("local/") or "/" in repo_ref


def test_cloud_multi_repo_report_formatter() -> None:
    payload = {
        "repo_count": 2,
        "focus": "models and shared libs",
        "repos": [
            {"repo_name": "repo-a", "repo_path": "/tmp/repo-a", "file_count": 10, "model_files": 3, "view_files": 2},
            {"repo_name": "repo-b", "repo_path": "/tmp/repo-b", "file_count": 12, "model_files": 2, "view_files": 4},
        ],
        "cross_repo_connections": ["Shared library fastapi across repo-a, repo-b"],
        "shared_libraries": [{"library": "fastapi", "repos": ["repo-a", "repo-b"]}],
        "model_view_hotspots": ["repo-a: model_files=3, view_files=2"],
        "top_problems": ["Version mismatch in shared dependencies"],
        "proposed_fixes": ["Standardize shared library versions"],
        "executive_summary": "Cloud multi-repo analysis completed.",
    }

    html = build_output_report_html("cloud_multi_repo_audit", "multi repo", json.dumps(payload))

    assert "Cloud Multi-Repo Scope" in html
    assert "Shared Libraries" in html
    assert "Standardize shared library versions" in html
