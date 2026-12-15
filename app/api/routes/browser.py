"""Read-only browser capture endpoints.

Capture only ever reads: the runner blocks mutating requests at the network
layer. Triggering a capture is still an operator action, so it requires
CONTROLLED_EXECUTION (level 2) and is written to the audit log.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from app.api.deps import AuthDep, RuntimeDep, verify_auth
from app.browser.runner import BrowserRunner

router = APIRouter(prefix="/api/v1/automation/browser", tags=["browser"],
                   dependencies=[Depends(verify_auth)])


@router.get("/status")
def browser_status(runtime: RuntimeDep) -> dict[str, Any]:
    return BrowserRunner(runtime).status()


@router.post("/discover")
def browser_discover(runtime: RuntimeDep, _: AuthDep,
                     payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        runtime.guard.require(2, action="browser.discover")
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    result = BrowserRunner(runtime).discover()
    runtime.audit.log(
        actor=str(payload.get("actor", "dashboard")),
        action="browser.discover",
        resource_type="browser_capture",
        resource_id="discover",
        permission_level=runtime.guard.level.value,
        details={"status": result.get("status"), "responses": result.get("responses", 0)},
    )
    return result


@router.post("/refresh")
def browser_refresh(runtime: RuntimeDep, _: AuthDep,
                    payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        runtime.guard.require(2, action="browser.refresh")
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    entities = payload.get("entities") or None
    result = BrowserRunner(runtime).refresh(entities=entities)
    runtime.audit.log(
        actor=str(payload.get("actor", "dashboard")),
        action="browser.refresh",
        resource_type="browser_capture",
        resource_id="refresh",
        permission_level=runtime.guard.level.value,
        details={"status": result.get("status"), "results": result.get("results", {})},
    )
    return result
