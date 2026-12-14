"""HTTP client for verified REsimpli API endpoints only.

No endpoint, permission or response structure is assumed. If the registry marks
an endpoint unverified the client fails fast instead of guessing a URL.
"""
from __future__ import annotations

import time
from collections import deque
from threading import Lock
from typing import Any

import httpx

from app.config import Settings
from app.logging_config import get_logger
from app.resimpli.registry import EndpointNotVerified, EndpointRegistry

logger = get_logger("resimpli.client")


class AuthenticationError(Exception):
    pass


class RateLimiter:
    """Conservative sliding-window limiter; never exceeds configured rate."""

    def __init__(self, per_minute: int) -> None:
        self.per_minute = max(1, int(per_minute))
        self._calls: deque[float] = deque()
        self._lock = Lock()

    def wait(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                while self._calls and now - self._calls[0] >= 60.0:
                    self._calls.popleft()
                if len(self._calls) < self.per_minute:
                    self._calls.append(now)
                    return
                delay = 60.0 - (now - self._calls[0])
            time.sleep(max(0.05, delay))


class ResimpliAPIClient:
    source = "resimpli_api"

    def __init__(self, settings: Settings, registry: EndpointRegistry) -> None:
        self.settings = settings
        self.registry = registry
        self._token = settings.resimpli_api_token.get_secret_value()
        self._limiter = RateLimiter(settings.rate_limit_per_minute)
        self._max_retries = settings.max_retries
        self._session = httpx.Client(
            base_url=settings.resimpli_api_base_url.rstrip("/") + "/",
            timeout=httpx.Timeout(settings.request_timeout_seconds),
            follow_redirects=False,
        )

    def describe(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "base_url": self.settings.resimpli_api_base_url or None,
            "configured": bool(self._token),
            "rate_limit_per_minute": self.settings.rate_limit_per_minute,
            "verified_endpoints": sorted(
                name for name, state in self.registry.status().items() if state["callable"]
            ),
        }

    def _request(self, method: str, path: str, params: dict[str, Any] | None = None) -> Any:
        if not self._token:
            raise AuthenticationError("No REsimpli API token configured")
        if not self.settings.resimpli_api_base_url:
            raise AuthenticationError("No REsimpli API base URL configured")
        url = path.lstrip("/")
        for attempt in range(self._max_retries + 1):
            self._limiter.wait()
            try:
                response = self._session.request(
                    method,
                    url,
                    params=params,
                    # REsimpli Open API v6 requires the raw API key in the
                    # Authorization header with NO "Bearer " prefix. Sending
                    # "Bearer <key>" returns 401 (verified in official docs:
                    # developer.resimpli.com and help article "What's New in
                    # the Open API").
                    headers={"Authorization": self._token, "Accept": "application/json"},
                )
                if response.status_code == 429:
                    raise httpx.HTTPStatusError("rate limited", request=response.request, response=response)
                response.raise_for_status()
                return response.json() if response.content else {}
            except (httpx.HTTPStatusError, httpx.RequestError) as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                logger.warning("REsimpli request %s %s failed (attempt %s, status=%s)", method, url, attempt + 1, status)
                if attempt >= self._max_retries or (status is not None and 400 <= status < 500 and status != 429):
                    raise
                time.sleep(min(2 ** attempt, 8))

    def auth_check(self) -> dict[str, Any]:
        """Real authentication test — never reports success without a real call."""
        try:
            spec = self.registry.get("auth_check")
        except EndpointNotVerified as exc:
            return {"connected": False, "status": "BLOCKED", "reason": str(exc)}
        try:
            self._request(spec.method, spec.path or "")
            return {"connected": True, "status": "OK", "source": self.source}
        except Exception as exc:
            return {"connected": False, "status": "FAILED", "reason": type(exc).__name__}

    def list_records(self, entity: str, since: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        spec = self.registry.get(entity)
        pagination = spec.pagination or {}
        size = int(pagination.get("size") or limit)
        page_param = pagination.get("page_param") or "page"
        size_param = pagination.get("size_param") or "limit"
        since_param = pagination.get("since_param")
        records: list[dict[str, Any]] = []
        for page in range(1, 11):  # hard cap avoids aggressive polling
            params: dict[str, Any] = {page_param: page, size_param: size}
            if since and since_param:
                params[since_param] = since
            payload = self._request(spec.method, spec.path or "", params=params)
            if isinstance(payload, list):
                batch = payload
            elif spec.records_key:
                batch = payload.get(spec.records_key, []) if isinstance(payload, dict) else []
            elif isinstance(payload, dict):
                batch = next((v for v in payload.values() if isinstance(v, list)), [])
            else:
                batch = []
            records.extend(batch)
            if len(batch) < size:
                break
        return records

    def close(self) -> None:
        self._session.close()
