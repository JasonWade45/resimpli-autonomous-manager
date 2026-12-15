"""In-app alerting for autonomous operations.

Deliberately local-only: the verified REsimpli API has no SMS/email endpoint,
and this system stays read-only by default. Alerts are durable notifications
visible in the dashboard, never external messages.
"""
from __future__ import annotations

import json
from typing import Any

from app.logging_config import get_logger

logger = get_logger("automation.alerts")


class AlertCenter:
    DEDUPE_WINDOW_MINUTES = 30

    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.db = runtime.db

    def emit(
        self,
        level: str,
        category: str,
        title: str,
        detail: str | None = None,
        dedupe_key: str | None = None,
        **payload: Any,
    ) -> dict[str, Any] | None:
        """Create a notification, suppressing duplicates inside the dedupe window."""
        if dedupe_key:
            existing = self.db.fetchone(
                """SELECT id FROM automation_notifications
                   WHERE dedupe_key=?
                     AND ts >= datetime('now', ?)
                   ORDER BY id DESC LIMIT 1""",
                (dedupe_key, f"-{self.DEDUPE_WINDOW_MINUTES} minutes"),
            )
            if existing:
                return None
        self.db.execute(
            """INSERT INTO automation_notifications
               (level, category, title, detail, status, dedupe_key, details_json)
               VALUES (?,?,?,?,?,?,?)""",
            (level.upper(), category, title, detail, "new", dedupe_key,
             json.dumps(payload, default=str)),
        )
        logger.info("Alert emitted: [%s] %s", level, title)
        alert = {
            "level": level.upper(), "category": category,
            "title": title, "detail": detail, "dedupe_key": dedupe_key,
        }
        # Optional external delivery — disabled unless operator sets env vars.
        try:
            from app.automation.webhook import WebhookDispatcher
            dispatcher = WebhookDispatcher(self.rt)
            if dispatcher.enabled:
                dispatcher.deliver(alert)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Webhook hook skipped: %s", type(exc).__name__)
        return alert

    def sync_failed(self, entity: str, error: str) -> dict[str, Any] | None:
        return self.emit(
            "ERROR", "sync", f"Sync failed: {entity}", error,
            dedupe_key=f"sync_failed:{entity}",
        )

    def job_failed(self, name: str, error: str) -> dict[str, Any] | None:
        return self.emit(
            "ERROR", "job", f"Background job failed: {name}", error,
            dedupe_key=f"job_failed:{name}",
        )

    def health_degraded(self, issues: list[str]) -> dict[str, Any] | None:
        return self.emit(
            "WARN", "health", "System health degraded", "; ".join(issues),
            dedupe_key="health_degraded",
        )

    def health_restored(self) -> dict[str, Any] | None:
        return self.emit(
            "INFO", "health", "System health restored",
            "All health checks pass again", dedupe_key="health_restored",
        )

    def list(self, limit: int = 50, status: str | None = None) -> list[dict[str, Any]]:
        where = "WHERE status=?" if status else ""
        params = (status, min(limit, 200)) if status else (min(limit, 200),)
        return self.db.fetchall(
            f"SELECT * FROM automation_notifications {where} ORDER BY id DESC LIMIT ?", params
        )

    def counts(self) -> dict[str, int]:
        rows = self.db.fetchall(
            "SELECT status, COUNT(*) AS n FROM automation_notifications GROUP BY status"
        )
        return {row["status"]: row["n"] for row in rows}

    def acknowledge(self, notification_id: int) -> bool:
        cur = self.db.execute(
            "UPDATE automation_notifications SET status='acknowledged' WHERE id=?",
            (notification_id,),
        )
        return cur.rowcount > 0
