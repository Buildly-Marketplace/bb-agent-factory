from __future__ import annotations

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.routers.actions import router as actions_router
from app.routers.agents import router as agents_router
from app.routers.approvals import router as approvals_router
from app.routers.dashboard import router as dashboard_router
from app.runtime import lifespan


app = FastAPI(title="Buildly Prime Agent Factory", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.include_router(dashboard_router)
app.include_router(agents_router)
app.include_router(approvals_router)
app.include_router(actions_router)
