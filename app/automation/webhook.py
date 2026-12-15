"""Optional outbound webhook alerts.

OPT-IN ONLY. Nothing is sent unless the operator sets both environment
variables (and a matching non-empty value in Settings Center if desired):

    RESIMPLI_AGENT_ALERT_WEBHOOK_URL   e.g. https://hooks.example.com/...
    RESIMPLI_AGENT_ALERT_WEBHOOK_KEY   optional shared secret (signs payload)

Delivery is best-effort and fully fail-safe: any error is logged, recorded as
a `failed` notification row, and never interrupts the autonomous loop. The
verified REsimpli API has no SMS/email endpoint, so this is the only external
notification channel, and it is disabled by default.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Any

import httpx

from app.logging_config import get_logger

logger = get_logger("automation.webhook")

URL_ENV = "RESIMPLI_AGENT_ALERT_WEBHOOK_URL"
KEY_ENV = "RESIMPLI_AGENT_ALERT_WEBHOOK_KEY"


class WebhookDispatcher:
    TIMEOUT_SECONDS = 10

    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.url = os.environ.get(URL_ENV, "").strip()
        self.key = os.environ.get(KEY_ENV, "").strip()

    @property
    def enabled(self) -> bool:
        return bool(self.url)

    def deliver(self, notification: dict[str, Any]) -> dict[str, Any]:
        """POST a signed JSON alert to the configured webhook, best-effort."""
        if not self.enabled or notification is None:
            return {"delivered": False, "reason": "not configured"}
        payload = {
            "service": "REsimpli Autonomous System Manager",
            "source": getattr(self.rt.client, "source", "unknown"),
            "alert": {
                "level": notification.get("level"),
                "category": notification.get("category"),
                "title": notification.get("title"),
                "detail": notification.get("detail"),
                "dedupe_key": notification.get("dedupe_key"),
            },
        }
        body = json.dumps(payload, default=str, separators=(",", ":")).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "REsimpli-Agent/0.2"}
        if self.key:
            headers["X-REsimpli-Signature"] = hmac.new(
                self.key.encode("utf-8"), body, hashlib.sha256
            ).hexdigest()
        try:
            response = httpx.post(
                self.url, content=body, headers=headers,
                timeout=self.TIMEOUT_SECONDS, follow_redirects=False,
            )
            ok = 200 <= response.status_code < 300
            result = {"delivered": ok, "status_code": response.status_code}
        except Exception as exc:
            result = {"delivered": False, "error": type(exc).__name__}
            logger.warning("Webhook alert delivery failed: %s", type(exc).__name__)

        self.rt.db.execute(
            """INSERT INTO report_deliveries(report_name, destination, status, details_json)
               VALUES (?, 'webhook', ?, ?)""",
            (f"alert:{notification.get('category', 'general')}",
             "DELIVERED" if result["delivered"] else "FAILED",
             json.dumps(result, default=str)),
        )
        return result
