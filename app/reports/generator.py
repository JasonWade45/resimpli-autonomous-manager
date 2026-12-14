"""Deterministic reports built from synchronized local data and verified findings."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable

from app.logging_config import get_logger
from app.modules.automations import AutomationsModule
from app.modules.buyers import BuyersModule
from app.modules.financials import FinancialModule
from app.modules.leads import LeadsModule
from app.modules.marketing import MarketingModule
from app.modules.transactions import TransactionsModule

logger = get_logger("reports")


class ReportGenerator:
    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.db = runtime.db
        self.modules = {
            "leads": LeadsModule(runtime),
            "buyers": BuyersModule(runtime),
            "transactions": TransactionsModule(runtime),
            "automations": AutomationsModule(runtime),
            "marketing": MarketingModule(runtime),
            "financial": FinancialModule(runtime),
        }

    def _findings(self, category: str | None = None) -> list[dict[str, Any]]:
        if category:
            return self.db.fetchall(
                "SELECT * FROM ai_recommendations WHERE category=? ORDER BY id DESC", (category,)
            )
        return self.db.fetchall("SELECT * FROM ai_recommendations ORDER BY id DESC LIMIT 500")

    def _system_health(self) -> dict[str, Any]:
        jobs = self.db.fetchall("SELECT name, status, last_error, failure_count FROM background_jobs")
        failures = self.db.fetchall(
            "SELECT * FROM sync_history WHERE status='FAILED' ORDER BY id DESC LIMIT 10"
        )
        return {
            "jobs": jobs,
            "recent_sync_failures": failures,
            "events": self.db.fetchall(
                "SELECT ts, level, component, message FROM system_events ORDER BY id DESC LIMIT 20"
            ),
        }

    def build(self, name: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        report: dict[str, Any] = {
            "name": name,
            "generated_at": now.isoformat(),
            "period": {
                "daily": "last 24 hours",
                "weekly": "last 7 days",
                "monthly": "last 30 days",
            }.get(name, "current snapshot"),
            "data_source": getattr(self.rt.client, "source", "unknown"),
            "note": "Test-source data unless a verified live sync has succeeded.",
            "summaries": {key: module.summary() for key, module in self.modules.items()},
            "findings": self._findings(),
        }
        if name == "system_health":
            report["health"] = self._system_health()
        if name in {"daily", "weekly", "monthly"}:
            report["health"] = self._system_health()
        return report

    def generate(self, name: str, persist: bool = True) -> dict[str, Any]:
        report = self.build(name)
        if persist:
            key = f"report:{name}:{report['generated_at'][:10]}"
            self.db.execute(
                """INSERT INTO application_settings(key, value_json) VALUES (?,?)
                   ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                   updated_at=datetime('now')""",
                (key, json.dumps(report, default=str)),
            )
            path = self.rt.settings.data_dir / "reports"
            path.mkdir(parents=True, exist_ok=True)
            (path / f"{name}-{report['generated_at'][:10]}.json").write_text(
                json.dumps(report, indent=2, default=str), encoding="utf-8"
            )
        return report

    def generate_all(self) -> dict[str, dict[str, Any]]:
        names = [
            "daily", "weekly", "monthly", "leads", "buyers", "automations",
            "transactions", "financial", "system_health",
        ]
        return {name: self.generate(name) for name in names}
