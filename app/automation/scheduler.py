"""APScheduler-based background jobs with status tracking and safe recovery."""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.automation.monitor import HealthMonitor
from app.logging_config import get_logger
from app.modules.automations import AutomationsModule
from app.modules.buyers import BuyersModule
from app.modules.financials import FinancialModule
from app.modules.leads import LeadsModule
from app.modules.marketing import MarketingModule
from app.modules.transactions import TransactionsModule
from app.reports.generator import ReportGenerator

logger = get_logger("automation.scheduler")

MODULE_CLASSES = [
    LeadsModule, BuyersModule, TransactionsModule,
    AutomationsModule, MarketingModule, FinancialModule,
]


class AgentScheduler:
    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.db = runtime.db
        self.monitor = HealthMonitor(runtime)
        self.scheduler = BackgroundScheduler(timezone=timezone.utc)
        self._started = False

    # ---- lifecycle -----------------------------------------------------
    def start(self) -> None:
        if self._started:
            return
        settings = self.rt.settings
        jobs = [
            ("sync_all", self._sync_all, IntervalTrigger(minutes=settings.sync_interval_minutes)),
            ("health_check", self._health_check, IntervalTrigger(minutes=settings.health_check_interval_minutes)),
            ("approval_expiry", self._expire_approvals, IntervalTrigger(minutes=5)),
            ("daily_report", self._daily_report, CronTrigger(hour=settings.daily_report_hour, minute=0)),
            ("audit_prune", self._prune_audit, CronTrigger(hour=3, minute=0)),
            ("database_backup", self._backup, CronTrigger(hour=3, minute=30)),
        ]
        for name, func, trigger in jobs:
            self._register(name, func, trigger)
            self.db.execute(
                """INSERT INTO background_jobs(name, status, enabled) VALUES (?, 'IDLE', 1)
                   ON CONFLICT(name) DO NOTHING""",
                (name,),
            )
        self.scheduler.start()
        self._started = True
        logger.info("Scheduler started with %d jobs", len(jobs))

    def shutdown(self, wait: bool = False) -> None:
        if self._started:
            self.scheduler.shutdown(wait=wait)
            self._started = False
            logger.info("Scheduler stopped")

    def _register(self, name: str, func: Callable, trigger) -> None:
        self.scheduler.add_job(
            self._wrap(name, func),
            trigger=trigger,
            id=name,
            name=name,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=300,
        )

    def _wrap(self, name: str, func: Callable) -> Callable:
        def runner() -> Any:
            started = time.monotonic()
            self.db.execute(
                """INSERT INTO background_jobs(name, status) VALUES (?, 'IDLE')
                   ON CONFLICT(name) DO NOTHING""",
                (name,),
            )
            self.db.execute(
                "UPDATE background_jobs SET status='RUNNING', last_run_at=? WHERE name=?",
                (datetime.now(timezone.utc).isoformat(), name),
            )
            try:
                result = func()
                duration = int((time.monotonic() - started) * 1000)
                self.db.execute(
                    """UPDATE background_jobs SET status='SUCCESS', last_error=NULL,
                       run_count=run_count+1, last_duration_ms=? WHERE name=?""",
                    (duration, name),
                )
                return result
            except Exception as exc:
                duration = int((time.monotonic() - started) * 1000)
                error = f"{type(exc).__name__}: {exc}"
                logger.exception("Background job %s failed", name)
                self.db.execute(
                    """UPDATE background_jobs SET status='FAILED', last_error=?,
                       run_count=run_count+1, failure_count=failure_count+1,
                       last_duration_ms=? WHERE name=?""",
                    (error, duration, name),
                )
                self.db.execute(
                    "INSERT INTO system_events(level, component, message, details_json) VALUES (?,?,?,?)",
                    ("ERROR", f"job.{name}", "Job failed", __import__("json").dumps({"error": error})),
                )
                self._safe_recovery(name)
                return None

        return runner

    def _safe_recovery(self, name: str) -> None:
        """Only reset stateless client state; never touch live CRM records."""
        row = self.db.fetchone("SELECT failure_count FROM background_jobs WHERE name=?", (name,))
        failures = row["failure_count"] if row else 0
        if failures and failures % 3 == 0:
            self.rt._client = None
            self.db.execute(
                "INSERT INTO system_events(level, component, message) VALUES (?,?,?)",
                ("WARN", f"recovery.{name}", "Integration client reset after repeated failures"),
            )
            logger.warning("Safe recovery applied to job %s", name)

    # ---- job bodies ----------------------------------------------------
    def _sync_all(self) -> dict[str, Any]:
        results = {}
        for cls in MODULE_CLASSES:
            module = cls(self.rt)
            results[module.entity] = module.sync()
            module.analyze()
        return results

    def _health_check(self) -> dict[str, Any]:
        return self.monitor.check()

    def _expire_approvals(self) -> int:
        return self.rt.approvals.expire_stale()

    def _daily_report(self) -> dict[str, Any]:
        return ReportGenerator(self.rt).generate("daily")

    def _prune_audit(self) -> int:
        return self.rt.audit.prune(self.rt.settings.audit_retention_days)

    def _backup(self) -> str | None:
        directory: Path = self.rt.settings.backups_dir
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"resimpli-agent-{datetime.now(timezone.utc).strftime('%Y%m%d')}.db"
        source = sqlite3.connect(str(self.rt.settings.database_path))
        destination = sqlite3.connect(str(target))
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        cutoff = datetime.now(timezone.utc).timestamp() - self.rt.settings.backup_retention_days * 86400
        for old in directory.glob("resimpli-agent-*.db"):
            if old.stat().st_mtime < cutoff:
                old.unlink()
        return str(target)

    # ---- introspection -------------------------------------------------
    def job_status(self) -> list[dict[str, Any]]:
        jobs = self.db.fetchall("SELECT * FROM background_jobs ORDER BY name")
        for job in jobs:
            scheduled = self.scheduler.get_job(job["name"]) if self._started else None
            job["next_run_at"] = str(scheduled.next_run_time) if scheduled and scheduled.next_run_time else None
        return jobs
