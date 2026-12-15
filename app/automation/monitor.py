"""System health monitoring."""
from __future__ import annotations

import json

from app.logging_config import get_logger

logger = get_logger("automation.monitor")


class HealthMonitor:
    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.db = runtime.db

    def check(self) -> dict:
        db_ok, db_error = self._check_database()
        chain_ok, broken_at = self.rt.audit.verify_chain()

        failed_jobs = self.db.fetchall(
            "SELECT name, last_error FROM background_jobs WHERE last_error IS NOT NULL"
        )
        # Only failures inside the window count as "recent". Old failures must
        # not keep the system permanently degraded after a later success.
        recent_failures = self.db.fetchall(
            """SELECT * FROM sync_history
               WHERE status='FAILED'
                 AND julianday(started_at) >= julianday('now', '-30 minutes')
               ORDER BY id DESC LIMIT 5"""
        )
        pending = self.db.fetchone(
            "SELECT COUNT(*) AS n FROM approvals WHERE status='PENDING'"
        )["n"]

        # Data freshness SLA: supported entities synced via the verified API
        # must have a recent successful sync. Unsupported entities (no endpoint)
        # are legitimately absent and never counted as stale.
        freshness_limit = getattr(self.rt.settings, "data_freshness_max_minutes", 60)
        stale = self.db.fetchall(
            """SELECT entity, last_success_at,
                      (julianday('now') - julianday(last_success_at)) * 1440 AS age_minutes
               FROM sync_state
               WHERE last_success_at IS NOT NULL
                 AND (julianday('now') - julianday(last_success_at)) * 1440 > ?
               ORDER BY age_minutes DESC""",
            (freshness_limit,),
        )

        try:
            connection = self.rt.client.auth_check()
        except Exception as exc:
            connection = {"connected": False, "status": "ERROR", "reason": type(exc).__name__}

        issues: list[str] = []
        if not db_ok:
            issues.append(f"Database error: {db_error}")
        if not chain_ok:
            issues.append(f"Audit chain broken at entry {broken_at}")
        if recent_failures:
            issues.append(f"{len(recent_failures)} recent failed sync(s)")
        if stale:
            names = ", ".join(f"{r['entity']} ({int(r['age_minutes'])}m)" for r in stale)
            issues.append(f"Stale datasets beyond {freshness_limit}m: {names}")
        if connection.get("status") == "FAILED":
            issues.append("REsimpli connection test failed")

        healthy = (
            db_ok and chain_ok and not recent_failures and not stale
            and connection.get("status") != "FAILED"
        )
        report = {
            "healthy": healthy,
            "database": {"ok": db_ok, "error": db_error},
            "audit_chain": {"ok": chain_ok, "broken_at": broken_at if not chain_ok else None},
            "connection": connection,
            "failed_jobs": failed_jobs,
            "recent_sync_failures": recent_failures,
            "stale_datasets": stale,
            "freshness_limit_minutes": freshness_limit,
            "pending_approvals": pending,
            "issues": issues,
        }
        self.db.execute(
            "INSERT INTO system_events(level, component, message, details_json) VALUES (?,?,?,?)",
            (
                "INFO" if healthy else "ERROR",
                "health",
                "Health check: " + ("OK" if healthy else "DEGRADED"),
                json.dumps(report, default=str),
            ),
        )
        return report

    def _check_database(self) -> tuple[bool, str | None]:
        try:
            self.db.fetchone("SELECT 1")
            return True, None
        except Exception as exc:
            return False, str(exc)
