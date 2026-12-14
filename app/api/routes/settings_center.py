"""Settings Center API: credentials, environment variables and configuration."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from app.api.deps import AuthDep, RuntimeDep, verify_auth
from app.config_service import CATEGORIES, ConfigError
from app.integrations.providers import provider_catalog
from app.security.permissions import PermissionDenied

router = APIRouter(
    prefix="/api/v1/settings-center",
    tags=["settings-center"],
    dependencies=[Depends(verify_auth)],
)


def _approval(payload: dict[str, Any]) -> int | None:
    value = payload.get("approval_id")
    return int(value) if value not in (None, "", 0) else None


def _handle(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionDenied):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ConfigError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/categories")
def categories() -> dict[str, Any]:
    return {"categories": CATEGORIES}


@router.get("/overview")
def overview(runtime: RuntimeDep) -> dict[str, Any]:
    return runtime.config.health_overview()


@router.get("/catalog")
def catalog(runtime: RuntimeDep) -> dict[str, Any]:
    return {"items": runtime.config.catalog(), "version": runtime.config.version}


@router.put("/settings/{key}")
def set_setting(key: str, runtime: RuntimeDep, _: AuthDep,
                payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return runtime.config.set_value(
            key, payload.get("value"), payload.get("actor", "dashboard"),
            _approval(payload), payload.get("reason", ""),
        )
    except Exception as exc:
        raise _handle(exc)


@router.post("/settings/{key}/reset")
def reset_setting(key: str, runtime: RuntimeDep, _: AuthDep,
                  payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        return runtime.config.reset_to_default(
            key, payload.get("actor", "dashboard"), _approval(payload)
        )
    except Exception as exc:
        raise _handle(exc)


@router.get("/providers")
def providers() -> dict[str, Any]:
    return {"providers": provider_catalog()}


@router.get("/credentials")
def list_credentials(runtime: RuntimeDep, provider: str | None = None) -> dict[str, Any]:
    return {"items": runtime.config.list_credentials(provider)}


@router.post("/credentials")
def create_credential(runtime: RuntimeDep, _: AuthDep,
                      payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return runtime.config.create_credential(
            payload, payload.get("actor", "dashboard"), _approval(payload)
        )
    except Exception as exc:
        raise _handle(exc)


@router.patch("/credentials/{credential_id}")
def update_credential(credential_id: int, runtime: RuntimeDep, _: AuthDep,
                      payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return runtime.config.update_credential(
            credential_id, payload, payload.get("actor", "dashboard"), _approval(payload)
        )
    except Exception as exc:
        raise _handle(exc)


@router.delete("/credentials/{credential_id}")
def delete_credential(credential_id: int, runtime: RuntimeDep, _: AuthDep,
                      payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        runtime.config.delete_credential(
            credential_id, payload.get("actor", "dashboard"), _approval(payload)
        )
        return {"deleted": credential_id}
    except Exception as exc:
        raise _handle(exc)


@router.post("/credentials/{credential_id}/test")
def test_credential(credential_id: int, runtime: RuntimeDep, _: AuthDep,
                    payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        return runtime.config.test_credential(
            credential_id, payload.get("actor", "dashboard")
        )
    except Exception as exc:
        raise _handle(exc)


@router.post("/credentials/{credential_id}/reveal")
def reveal_credential(credential_id: int, runtime: RuntimeDep, _: AuthDep,
                      payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        value = runtime.config.reveal_credential(
            credential_id, payload.get("actor", "dashboard"), _approval(payload)
        )
        return {"value": value, "warning": "Displayed once. Do not store or share this value."}
    except Exception as exc:
        raise _handle(exc)


@router.get("/env")
def list_env(runtime: RuntimeDep) -> dict[str, Any]:
    return {"items": runtime.config.list_env()}


@router.put("/env/{key}")
def set_env(key: str, runtime: RuntimeDep, _: AuthDep,
            payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return runtime.config.set_env(
            key, str(payload.get("value", "")), payload.get("definition"),
            payload.get("actor", "dashboard"), _approval(payload),
        )
    except Exception as exc:
        raise _handle(exc)


@router.delete("/env/{key}")
def delete_env(key: str, runtime: RuntimeDep, _: AuthDep,
               payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        runtime.config.delete_env(key, payload.get("actor", "dashboard"), _approval(payload))
        return {"deleted": key}
    except Exception as exc:
        raise _handle(exc)


@router.get("/history")
def history(runtime: RuntimeDep, limit: int = 100) -> dict[str, Any]:
    return {"items": runtime.config.history(limit)}


@router.post("/rollback/{version}")
def rollback(version: int, runtime: RuntimeDep, _: AuthDep,
             payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        return runtime.config.rollback(
            version, payload.get("actor", "dashboard"), _approval(payload)
        )
    except Exception as exc:
        raise _handle(exc)


@router.get("/export")
def export_config(runtime: RuntimeDep) -> dict[str, Any]:
    return runtime.config.export_config()


@router.post("/import")
def import_config(runtime: RuntimeDep, _: AuthDep,
                  payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return runtime.config.import_config(
            payload, payload.get("actor", "dashboard"), _approval(payload)
        )
    except Exception as exc:
        raise _handle(exc)


@router.post("/restart")
def request_restart(runtime: RuntimeDep, _: AuthDep,
                    payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        return runtime.config.request_restart(
            payload.get("actor", "dashboard"), _approval(payload)
        )
    except Exception as exc:
        raise _handle(exc)
