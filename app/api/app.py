"""FastAPI application factory."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import automation, browser, entities, operations, settings_center, system
from app.automation.scheduler import AgentScheduler
from app.runtime import Runtime, get_runtime


def create_app(runtime: Runtime | None = None) -> FastAPI:
    rt = runtime or get_runtime()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        rt.initialize()
        scheduler = AgentScheduler(rt)
        scheduler.start()
        rt._scheduler = scheduler
        yield
        scheduler.shutdown(wait=False)
        rt.shutdown()

    app = FastAPI(
        title="REsimpli Autonomous System Manager",
        version="0.1.0",
        description="Locally hosted, read-only-by-default CRM management system.",
        lifespan=lifespan,
    )
    app.state.runtime = rt
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(system.router)
    app.include_router(automation.router)
    app.include_router(browser.router)
    app.include_router(settings_center.router)
    app.include_router(operations.router)
    for router in entities.routers:
        app.include_router(router)

    dist = rt.settings.root_dir / "frontend" / "dist"
    if (dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="dashboard")
    return app
