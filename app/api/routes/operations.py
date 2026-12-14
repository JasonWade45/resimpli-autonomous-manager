"""Approvals, audit, AI assistant, reports and automation proposals."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from app.ai.engine import AIEngine
from app.api.deps import AuthDep, RuntimeDep, verify_auth
from app.modules.automations import AutomationsModule
from app.reports.generator import ReportGenerator

router = APIRouter(prefix="/api/v1", tags=["operations"], dependencies=[Depends(verify_auth)])

REPORT_NAMES = {
    "daily", "weekly", "monthly", "leads", "buyers", "automations",
    "transactions", "financial", "system_health",
}


# ---- approvals ---------------------------------------------------------
@router.get("/approvals")
def list_approvals(runtime: RuntimeDep, status: str | None = None) -> dict[str, Any]:
    return {"items": runtime.approvals.list(status=status)}


@router.post("/approvals")
def create_approval(runtime: RuntimeDep, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    required = ("action", "resource_type", "payload")
    if any(key not in payload for key in required):
        raise HTTPException(status_code=400, detail=f"Required fields: {', '.join(required)}")
    return runtime.approvals.create(
        action=str(payload["action"]),
        resource_type=str(payload["resource_type"]),
        payload=payload["payload"],
        requested_by=str(payload.get("requested_by", "dashboard")),
        resource_id=payload.get("resource_id"),
        permission_level=int(payload.get("permission_level", 3)),
    )


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: int, runtime: RuntimeDep, _: AuthDep,
            payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        runtime.guard.require(3)
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    try:
        return runtime.approvals.approve(
            approval_id,
            decided_by=str(payload.get("decided_by", "dashboard")),
            note=payload.get("note"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/approvals/{approval_id}/reject")
def reject(approval_id: int, runtime: RuntimeDep, _: AuthDep,
           payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        runtime.guard.require(3)
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    try:
        return runtime.approvals.reject(
            approval_id,
            decided_by=str(payload.get("decided_by", "dashboard")),
            note=payload.get("note"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---- audit -------------------------------------------------------------
@router.get("/audit")
def audit_logs(runtime: RuntimeDep, limit: int = 100, offset: int = 0,
               action: str | None = None, resource_type: str | None = None) -> dict[str, Any]:
    return {"items": runtime.audit.list_logs(
        limit=min(limit, 500), offset=offset, action=action, resource_type=resource_type
    )}


@router.get("/audit/verify")
def audit_verify(runtime: RuntimeDep) -> dict[str, Any]:
    ok, index = runtime.audit.verify_chain()
    return {"valid": ok, "checked_entries": index}


# ---- AI ----------------------------------------------------------------
@router.get("/ai/status")
def ai_status(runtime: RuntimeDep) -> dict[str, Any]:
    return AIEngine(runtime).status()


@router.post("/ai/ask")
def ai_ask(runtime: RuntimeDep, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    question = str(payload.get("question", "")).strip()
    if not question:
        raise HTTPException(status_code=400, detail="question is required")
    return AIEngine(runtime).answer(question)


# ---- reports -----------------------------------------------------------
@router.get("/reports")
def list_reports(runtime: RuntimeDep) -> dict[str, Any]:
    rows = runtime.db.fetchall(
        "SELECT key, updated_at FROM application_settings WHERE key LIKE 'report:%' "
        "ORDER BY updated_at DESC LIMIT 50"
    )
    return {"items": rows}


@router.get("/reports/{name}")
def get_report(name: str, runtime: RuntimeDep) -> dict[str, Any]:
    row = runtime.db.fetchone(
        "SELECT value_json, updated_at FROM application_settings WHERE key LIKE ? "
        "ORDER BY updated_at DESC LIMIT 1",
        (f"report:{name}:%",),
    )
    if not row:
        raise HTTPException(status_code=404, detail="Report not found")
    return {"generated_at": row["updated_at"], "report": json.loads(row["value_json"])}


@router.post("/reports/generate/{name}")
def generate_report(name: str, runtime: RuntimeDep, _: AuthDep) -> dict[str, Any]:
    if name not in REPORT_NAMES:
        raise HTTPException(status_code=400, detail="Unknown report")
    return ReportGenerator(runtime).generate(name)


# ---- automation proposals ---------------------------------------------
@router.get("/proposals")
def list_proposals(runtime: RuntimeDep) -> dict[str, Any]:
    return {"items": AutomationsModule(runtime).list_proposals()}


@router.post("/proposals")
def create_proposal(runtime: RuntimeDep, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    config = payload.get("config") or payload
    return AutomationsModule(runtime).propose(config, requested_by=str(payload.get("requested_by", "dashboard")))


@router.post("/proposals/{proposal_id}/test")
def test_proposal(proposal_id: int, runtime: RuntimeDep, _: AuthDep) -> dict[str, Any]:
    try:
        return AutomationsModule(runtime).test_proposal(proposal_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/proposals/{proposal_id}/apply")
def apply_proposal(proposal_id: int, runtime: RuntimeDep, _: AuthDep,
                   payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    return AutomationsModule(runtime).apply_proposal(
        proposal_id, approval_id=payload.get("approval_id"),
        actor=str(payload.get("actor", "dashboard")),
    )
