"""Autonomous operation status and safe operator controls.

All read endpoints are read-only. Job toggles require CONTROLLED_EXECUTION
(level 2) and the manual sync trigger stays within the read-only sync path.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from app.api.deps import AuthDep, RuntimeDep, verify_auth
from app.automation.alerts import AlertCenter
from app.automation.scheduler import AgentScheduler
from app.automation.webhook import WebhookDispatcher

router = APIRouter(prefix="/api/v1/automation", tags=["automation"],
                   dependencies=[Depends(verify_auth)])


def _scheduler(runtime) -> AgentScheduler:
    scheduler = getattr(runtime, "_scheduler", None)
    if scheduler is None:
        raise HTTPException(status_code=503, detail="Scheduler not running")
    return scheduler


@router.get("/status")
def automation_status(runtime: RuntimeDep) -> dict[str, Any]:
    scheduler = getattr(runtime, "_scheduler", None)
    jobs = scheduler.job_status() if scheduler else []
    sync_state = runtime.db.fetchall("SELECT * FROM sync_state ORDER BY entity")
    deliveries = runtime.db.fetchall(
        "SELECT report_name, delivered_at, destination, status FROM report_deliveries "
        "ORDER BY id DESC LIMIT 12"
    )
    return {
        "scheduler_running": bool(scheduler and scheduler._started),
        "jobs": jobs,
        "sync_state": sync_state,
        "notifications": AlertCenter(runtime).counts(),
        "report_deliveries": deliveries,
        "policy": {
            "default_permission_level": runtime.guard.level.name,
            "external_messaging": "unsupported",
            "writes": "require level 2/3 and explicit approval",
            "incremental_sync": "content fingerprint skips unchanged datasets",
            "webhook_alerts": "enabled" if WebhookDispatcher(runtime).enabled else "disabled",
            "data_freshness_max_minutes": getattr(runtime.settings, "data_freshness_max_minutes", 60),
        },
    }


@router.get("/notifications")
def notifications(runtime: RuntimeDep, limit: int = 50, status: str | None = None):
    return {"items": AlertCenter(runtime).list(limit=limit, status=status)}


@router.post("/notifications/{notification_id}/acknowledge")
def acknowledge(notification_id: int, runtime: RuntimeDep) -> dict[str, Any]:
    ok = AlertCenter(runtime).acknowledge(notification_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"id": notification_id, "status": "acknowledged"}


@router.post("/sync")
def sync_now(runtime: RuntimeDep) -> dict[str, Any]:
    """Run one full read-only sync cycle immediately (no CRM writes)."""
    scheduler = _scheduler(runtime)
    return {"results": scheduler._sync_all()}


@router.post("/jobs/{name}/toggle")
def toggle_job(name: str, runtime: RuntimeDep, _: AuthDep,
                payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        runtime.guard.require(2, action="automation.job.toggle")
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    enabled = bool(payload.get("enabled", True))
    scheduler = _scheduler(runtime)
    if not scheduler.set_job_enabled(name, enabled):
        raise HTTPException(status_code=404, detail="Unknown job")
    runtime.audit.log(
        actor=str(payload.get("actor", "dashboard")),
        action="automation.job.toggle",
        resource_type="background_job",
        resource_id=name,
        permission_level=runtime.guard.level.value,
        details={"enabled": enabled},
    )
    return {"name": name, "enabled": enabled}
