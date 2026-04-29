from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
import json as _json

from fastapi.templating import Jinja2Templates
from sqlalchemy import text

from app.agents.registry import TemplateRegistry
from app.agents.runner import AgentRunner
from app.database import Base, engine, get_db
from app.models.agent import AgentRecord
from app.services.llm_router import LLMRouter
from app.services.scheduler import AgentScheduler
from app.services.tool_registry import ToolRegistry


templates = Jinja2Templates(directory="app/templates")
templates.env.filters["fromjson"] = _json.loads
tool_registry = ToolRegistry()
llm_router = LLMRouter()
scheduler = AgentScheduler()


def _reconcile_sqlite_schema() -> None:
    if engine.dialect.name != "sqlite":
        return

    # Keep local SQLite files forward-compatible when models add new columns.
    required_columns = {
        "run_id": "VARCHAR(64)",
        "action_id": "INTEGER",
        "event_type": "VARCHAR(128) DEFAULT 'event'",
        "input_summary": "TEXT DEFAULT ''",
        "output_summary": "TEXT DEFAULT ''",
        "tools_used": "TEXT DEFAULT ''",
        "tools_used_json": "TEXT DEFAULT '[]'",
        "approval_required": "BOOLEAN DEFAULT 1",
        "approved_by_user": "BOOLEAN DEFAULT 0",
        "status": "VARCHAR(32) DEFAULT 'completed'",
        "error_message": "TEXT",
    }

    with engine.begin() as conn:
        table_exists = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='audit_logs'")
        ).scalar_one_or_none()
        if table_exists is None:
            return

        rows = conn.execute(text("PRAGMA table_info(audit_logs)")).fetchall()
        existing_columns = {row[1] for row in rows}
        for column_name, column_sql in required_columns.items():
            if column_name in existing_columns:
                continue
            conn.execute(text(f"ALTER TABLE audit_logs ADD COLUMN {column_name} {column_sql}"))


def load_registry() -> TemplateRegistry:
    registry = TemplateRegistry()
    registry.seed_defaults()
    return registry


def run_scheduled_agent(agent_id: int) -> None:
    with next(get_db()) as db:
        agent = db.get(AgentRecord, agent_id)
        if agent is None:
            return
        AgentRunner(db, tool_registry, llm_router).run_once(agent)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Path("data").mkdir(exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _reconcile_sqlite_schema()
    load_registry()
    llm_router.test_and_configure()
    scheduler.start()
    yield
