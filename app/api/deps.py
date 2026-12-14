"""Authentication and runtime dependencies for the local API."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

from app.runtime import Runtime


def get_runtime(request: Request) -> Runtime:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="Runtime not initialized")
    return runtime


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]


def verify_auth(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_dashboard_token: Annotated[str | None, Header()] = None,
) -> bool:
    runtime: Runtime = get_runtime(request)
    configured = runtime.settings.dashboard_token.get_secret_value()
    if configured:
        supplied = (authorization or "").removeprefix("Bearer ").strip() or (x_dashboard_token or "").strip()
        if supplied != configured:
            raise HTTPException(status_code=401, detail="Unauthorized")
        return True
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(status_code=403, detail="Local access only")
    return True


AuthDep = Annotated[bool, Depends(verify_auth)]
