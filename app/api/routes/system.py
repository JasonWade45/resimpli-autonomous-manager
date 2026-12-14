"""System status, settings, approvals overview and dashboard data."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from app.ai.engine import AIEngine
from app.api.deps import AuthDep, RuntimeDep, verify_auth
from app.automation.monitor import HealthMonitor
from app.resimpli.registry import build_registry

router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "REsimpli Autonomous System Manager", "version": "0.1.0"}


@router.get("/status", dependencies=[Depends(verify_auth)])
def status(runtime: RuntimeDep) -> dict[str, Any]:
    counts = {}
    for table in ("leads", "buyers", "transactions", "automations",
                  "marketing_campaigns", "financial_records", "ai_recommendations"):
        counts[table] = runtime.db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"]
    scheduler = getattr(runtime, "_scheduler", None)
    return {
        "connection": runtime.client.auth_check(),
        "source": getattr(runtime.client, "source", "unknown"),
        "permission_level": runtime.guard.level.name,
        "counts": counts,
        "pending_approvals": runtime.db.fetchone(
            "SELECT COUNT(*) AS n FROM approvals WHERE status='PENDING'"
        )["n"],
        "jobs": scheduler.job_status() if scheduler else [],
        "ai": AIEngine(runtime).status(),
        "endpoints": build_registry(runtime.settings).status(),
        "settings": runtime.settings.public_dict(),
    }


@router.get("/settings", dependencies=[Depends(verify_auth)])
def get_settings(runtime: RuntimeDep) -> dict[str, Any]:
    return runtime.settings.public_dict()


@router.post("/settings/permission-level", dependencies=[Depends(verify_auth)])
def set_permission_level(
    runtime: RuntimeDep,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    level = int(payload.get("level", 0))
    if level not in (1, 2, 3):
        raise HTTPException(status_code=400, detail="level must be 1, 2 or 3")
    try:
        runtime.guard.require(
            3, action="settings.change", approval_id=payload.get("approval_id"),
            resource_type="settings", resource_id="permission_level",
        )
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    runtime.set_permission_level(level, actor=payload.get("actor", "dashboard"))
    return {"permission_level": runtime.guard.level.name}


@router.get("/dashboard/overview", dependencies=[Depends(verify_auth)])
def overview(runtime: RuntimeDep) -> dict[str, Any]:
    def count(table: str) -> int:
        return runtime.db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"]

    leads_by_status = runtime.db.fetchall(
        "SELECT status, COUNT(*) AS n FROM leads GROUP BY status ORDER BY n DESC"
    )
    recent_findings = runtime.db.fetchall(
        "SELECT kind, category, title, detail, source, ts FROM ai_recommendations ORDER BY id DESC LIMIT 12"
    )
    recent_syncs = runtime.db.fetchall(
        "SELECT entity, status, records_written, error_message, finished_at FROM sync_history ORDER BY id DESC LIMIT 8"
    )
    recent_events = runtime.db.fetchall(
        "SELECT ts, level, component, message FROM system_events ORDER BY id DESC LIMIT 12"
    )
    approvals = runtime.db.fetchall(
        "SELECT id, action, resource_type, status, created_at, expires_at FROM approvals "
        "WHERE status='PENDING' ORDER BY id DESC LIMIT 10"
    )
    return {
        "connection": runtime.client.auth_check(),
        "source": getattr(runtime.client, "source", "unknown"),
        "counts": {
            "leads": count("leads"),
            "buyers": count("buyers"),
            "transactions": count("transactions"),
            "automations": count("automations"),
            "campaigns": count("marketing_campaigns"),
            "financial_records": count("financial_records"),
            "findings": count("ai_recommendations"),
        },
        "leads_by_status": leads_by_status,
        "recent_findings": recent_findings,
        "recent_syncs": recent_syncs,
        "recent_events": recent_events,
        "pending_approvals": approvals,
        "health": HealthMonitor(runtime).check(),
    }
