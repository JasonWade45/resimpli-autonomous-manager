"""Provider registry and real connection testing.

No provider is required. A connection is reported successful only after an
actual authenticated HTTP response is received. REsimpli uses only endpoints
that were independently verified in the endpoint registry.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from app.logging_config import get_logger, redact
from app.resimpli.registry import EndpointNotVerified

logger = get_logger("integrations.providers")

# Public documented base URLs / read-only model-list endpoints for optional
# providers. These are only contacted if the operator configures them.
PROVIDERS: dict[str, dict[str, Any]] = {
    "resimpli": {
        "label": "REsimpli", "auth": "bearer", "base_url": "", "test_path": None,
        "requires_key": True, "verified_registry": True,
        "note": "Only independently verified endpoints are tested; no endpoint is guessed.",
    },
    "ollama": {
        "label": "Ollama", "auth": "none", "base_url": "http://127.0.0.1:11434",
        "test_path": "/api/tags", "method": "GET", "requires_key": False,
        "note": "Local free LLM runtime.",
    },
    "openai": {
        "label": "OpenAI", "auth": "bearer", "base_url": "https://api.openai.com/v1",
        "test_path": "/models", "method": "GET", "requires_key": True,
        "note": "Optional paid provider; configure only if you already use it.",
    },
    "anthropic": {
        "label": "Anthropic", "auth": "x-api-key", "base_url": "https://api.anthropic.com/v1",
        "test_path": "/models", "method": "GET", "requires_key": True,
        "extra_headers": {"anthropic-version": "2023-06-01"},
        "note": "Optional paid provider; configure only if you already use it.",
    },
    "gemini": {
        "label": "Google Gemini", "auth": "query_key",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "test_path": "/models", "method": "GET", "requires_key": True,
        "note": "Optional provider; configure only if you already use it.",
    },
    "groq": {
        "label": "Groq", "auth": "bearer", "base_url": "https://api.groq.com/openai/v1",
        "test_path": "/models", "method": "GET", "requires_key": True,
        "note": "Optional provider; configure only if you already use it.",
    },
    "deepseek": {
        "label": "DeepSeek", "auth": "bearer", "base_url": "https://api.deepseek.com/v1",
        "test_path": "/models", "method": "GET", "requires_key": True,
        "note": "Optional provider; configure only if you already use it.",
    },
    "custom": {
        "label": "Custom API", "auth": "bearer", "base_url": "", "test_path": None,
        "method": "GET", "requires_key": False,
        "note": "Requires an explicitly configured verified test path; nothing is guessed.",
    },
}


def provider_catalog() -> dict[str, dict[str, Any]]:
    return {
        name: {
            "label": spec["label"], "auth": spec["auth"],
            "default_base_url": spec.get("base_url", ""),
            "requires_key": spec.get("requires_key", False),
            "note": spec.get("note", ""),
        }
        for name, spec in PROVIDERS.items()
    }


def _result(status: str, ok: bool, message: str, started: float, **extra: Any) -> dict[str, Any]:
    result = {
        "ok": ok,
        "status": status,
        "message": redact(message)[:300],
        "latency_ms": int((time.monotonic() - started) * 1000),
        "tested_at": datetime.now(timezone.utc).isoformat(),
    }
    result.update(extra)
    return result


def test_connection(
    provider: str,
    credential: dict[str, Any],
    secret_value: str,
    registry_getter: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """Perform a real connection test. No success is ever assumed."""
    started = time.monotonic()
    spec = PROVIDERS.get(provider)
    if not spec:
        return _result("FAILED", False, f"Unknown provider '{provider}'", started)
    if spec.get("requires_key") and not secret_value:
        return _result("FAILED", False, "No API key configured", started, provider=provider)

    extra: dict[str, Any] = credential.get("extra") or {}
    base_url = (credential.get("base_url") or spec.get("base_url") or "").rstrip("/")
    test_path = extra.get("test_path") or spec.get("test_path")
    method = str(extra.get("test_method") or spec.get("method") or "GET").upper()

    if spec.get("verified_registry"):
        if registry_getter is None:
            return _result("BLOCKED", False, "Endpoint registry unavailable", started, provider=provider)
        try:
            endpoint = registry_getter("auth_check")
        except EndpointNotVerified as exc:
            return _result("BLOCKED", False, str(exc), started, provider=provider)
        # Keep the configured base URL; only the path comes from the registry.
        test_path = endpoint.path
        method = endpoint.method

    if not base_url or not test_path:
        return _result(
            "BLOCKED", False,
            "No verified test endpoint configured. Set a base URL and a verified test path first.",
            started, provider=provider,
        )

    headers: dict[str, str] = {"Accept": "application/json"}
    params: dict[str, str] = {}
    auth = extra.get("auth_type") or spec.get("auth")
    if secret_value:
        if auth == "bearer":
            headers["Authorization"] = f"Bearer {secret_value}"
        elif auth == "x-api-key":
            headers["x-api-key"] = secret_value
        elif auth == "query_key":
            params["key"] = secret_value
    for key, value in (spec.get("extra_headers") or {}).items():
        headers[key] = value
    for key, value in (extra.get("headers") or {}).items():
        if str(key).lower() not in {"authorization", "x-api-key", "cookie"}:
            headers[str(key)] = str(value)

    timeout = min(15.0, max(3.0, float(extra.get("timeout_seconds") or 10)))
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            response = client.request(
                method,
                f"{base_url}/{str(test_path).lstrip('/')}",
                headers=headers,
                params=params,
            )
        body = redact(response.text[:200])
        ok = 200 <= response.status_code < 300
        return _result(
            "SUCCESS" if ok else "FAILED", ok,
            f"HTTP {response.status_code}: {body}",
            started, provider=provider, http_status=response.status_code,
        )
    except httpx.HTTPError as exc:
        return _result("FAILED", False, f"{type(exc).__name__}: network request failed", started, provider=provider)
    except Exception as exc:
        return _result("FAILED", False, f"{type(exc).__name__}", started, provider=provider)
