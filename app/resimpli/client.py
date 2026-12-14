"""HTTP client for VERIFIED REsimpli Open API v6 endpoints only.

Verified facts (official docs, 2026-12-14):
  - base URL https://api.resimpli.com/api/v6/openapi
  - auth: raw API key in Authorization header, NO "Bearer" prefix
  - every endpoint is POST with a JSON body
  - response: {statusCode, data:{items,page,limit,count}, message, type}
  - rate limit 500/min; 429 on exceed
No endpoint is called unless the registry marks it verified. Never fabricates data.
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
    source = "resimpli_live"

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

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        if not self._token:
            raise AuthenticationError("No REsimpli API token configured")
        if not self.settings.resimpli_api_base_url:
            raise AuthenticationError("No REsimpli API base URL configured")
        url = path.lstrip("/")
        payload = body or {}
        for attempt in range(self._max_retries + 1):
            self._limiter.wait()
            try:
                response = self._session.request(
                    method,
                    url,
                    json=payload,
                    # Raw key, NO Bearer prefix (official docs; Bearer returns 401).
                    headers={"Authorization": self._token, "Accept": "application/json"},
                )
                if response.status_code == 429:
                    raise httpx.HTTPStatusError("rate limited", request=response.request, response=response)
                response.raise_for_status()
                data = response.json() if response.content else {}
                # Offline-safe: validate the envelope, never fabricate success.
                if isinstance(data, dict) and data.get("type") == "ERROR":
                    raise AuthenticationError(f"REsimpli API error: {data.get('message', 'unknown')}")
                return data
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
            result = self._request(spec.method, spec.path or "")
            user = result.get("data", {}) if isinstance(result, dict) else {}
            name = " ".join(str(user.get(k, "")) for k in ("firstName", "lastName")).strip()
            return {
                "connected": True,
                "status": "OK",
                "source": self.source,
                "account": name or None,
                "email": user.get("email") if isinstance(user, dict) else None,
            }
        except Exception as exc:
            return {"connected": False, "status": "FAILED", "reason": type(exc).__name__}

    def list_records(self, entity: str, since: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        spec = self.registry.get(entity)
        pagination = spec.pagination or {}
        size = min(100, max(1, int(pagination.get("size") or limit)))
        page_param = pagination.get("page_param") or "page"
        size_param = pagination.get("size_param") or "limit"
        extra = dict(pagination.get("body_extra") or {})
        # Some verified endpoints (e.g. marketingCampaignList) reject page/limit
        # and return all items in one call. Only paginate when the registry says so.
        paginated = bool(pagination.get("paginated", True))
        pages = range(1, 101) if paginated else range(1, 2)
        records: list[dict[str, Any]] = []
        for page in pages:  # hard cap; 100 pages x 100 = 10k records max
            body: dict[str, Any] = ({page_param: page, size_param: size} if paginated else {})
            body.update(extra)
            payload = self._request(spec.method, spec.path or "", body)
            items, total = self._unwrap(payload, spec)
            records.extend(items)
            if not items or (paginated and len(items) < size):
                break
            if total is not None and len(records) >= total:
                break
        return records

    def _unwrap(self, payload: Any, spec: Any) -> tuple[list[dict[str, Any]], int | None]:
        """Unwrap the verified response envelope {statusCode, data:{items:[...],count}}."""
        data = payload.get("data", payload) if isinstance(payload, dict) else None
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)], None
        if isinstance(data, dict):
            items = data.get("items")
            count = data.get("count")
            if isinstance(items, list):
                return [r for r in items if isinstance(r, dict)], (int(count) if isinstance(count, (int, float)) else None)
        return [], None

    def close(self) -> None:
        self._session.close()
