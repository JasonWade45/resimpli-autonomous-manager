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

from app.automation.alerts import AlertCenter
from app.automation.monitor import HealthMonitor
from app.browser.client import BrowserReadClient
from app.browser.runner import BrowserRunner
from app.logging_config import get_logger
from app.resimpli.registry import EndpointNotVerified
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
            ("weekly_report", self._weekly_report, CronTrigger(day_of_week="sun", hour=settings.daily_report_hour, minute=15)),
            ("monthly_report", self._monthly_report, CronTrigger(day=1, hour=settings.daily_report_hour, minute=30)),
            ("audit_prune", self._prune_audit, CronTrigger(hour=3, minute=0)),
            ("database_backup", self._backup, CronTrigger(hour=3, minute=30)),
            ("browser_read", self._browser_read,
             IntervalTrigger(minutes=getattr(settings, "browser_read_interval_minutes", 30))),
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

    def set_job_enabled(self, name: str, enabled: bool) -> bool:
        """Enable/disable a scheduled job. Disabled jobs remain registered but no-op."""
        cur = self.db.execute(
            "UPDATE background_jobs SET enabled=? WHERE name=?", (1 if enabled else 0, name)
        )
        if cur.rowcount == 0:
            return False
        job = self.scheduler.get_job(name) if self._started else None
        if job is not None:
            if enabled:
                job.resume()
            else:
                job.pause()
        return True

    def _wrap(self, name: str, func: Callable) -> Callable:
        def runner() -> Any:
            started = time.monotonic()
            self.db.execute(
                """INSERT INTO background_jobs(name, status) VALUES (?, 'IDLE')
                   ON CONFLICT(name) DO NOTHING""",
                (name,),
            )
            state = self.db.fetchone("SELECT enabled FROM background_jobs WHERE name=?", (name,))
            if state and not state["enabled"]:
                self.db.execute(
                    "UPDATE background_jobs SET status='DISABLED' WHERE name=?", (name,)
                )
                return None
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
                AlertCenter(self.rt).job_failed(name, error)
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
        # Know in advance which entities the verified API cannot source.
        # These are legitimate gaps (no transaction/automation endpoints),
        # not failures — skip them without emitting ERROR alerts.
        registry = getattr(self.rt.client, "registry", None)
        browser_client = (
            BrowserReadClient(self.rt.settings)
            if getattr(self.rt.settings, "browser_read_enabled", False)
            else None
        )
        for cls in MODULE_CLASSES:
            module = cls(self.rt)
            if registry is not None:
                try:
                    registry.get(module.entity)
                except EndpointNotVerified as exc:
                    # No verified API endpoint: fall back to a captured snapshot
                    # if the read-only browser layer produced one.
                    if browser_client is not None and browser_client.has_snapshot(module.entity):
                        module.client = browser_client
                        result = module.sync()
                        results[module.entity] = result
                        if not result.get("unchanged"):
                            module.analyze()
                        continue
                    results[module.entity] = {
                        "entity": module.entity, "status": "UNSUPPORTED",
                        "fetched": 0, "written": 0, "unchanged": False,
                        "error": str(exc),
                    }
                    continue
            result = module.sync()
            results[module.entity] = result
            # Analysis is deterministic from local rows; skip it when the
            # dataset fingerprint did not change. This keeps findings fresh
            # without re-writing thousands of recommendations every cycle.
            if not result.get("unchanged"):
                module.analyze()
        return results

    def _health_check(self) -> dict[str, Any]:
        report = self.monitor.check()
        alerts = AlertCenter(self.rt)
        if report.get("healthy"):
            if self.db.fetchone(
                "SELECT id FROM automation_notifications WHERE dedupe_key='health_degraded' AND status='new'"
            ):
                alerts.health_restored()
                self.db.execute(
                    "UPDATE automation_notifications SET status='acknowledged' "
                    "WHERE dedupe_key='health_degraded' AND status='new'"
                )
        elif report.get("issues"):
            alerts.health_degraded(report["issues"])
        return report

    def _expire_approvals(self) -> int:
        return self.rt.approvals.expire_stale()

    def _daily_report(self) -> dict[str, Any]:
        return self._generate_report("daily")

    def _weekly_report(self) -> dict[str, Any]:
        return self._generate_report("weekly")

    def _monthly_report(self) -> dict[str, Any]:
        return self._generate_report("monthly")

    def _generate_report(self, name: str) -> dict[str, Any]:
        report = ReportGenerator(self.rt).generate(name)
        self.db.execute(
            """INSERT INTO report_deliveries(report_name, destination, status, details_json)
               VALUES (?, 'local', 'STORED', ?)""",
            (name, __import__("json").dumps({
                "generated_at": report.get("generated_at"),
                "source": report.get("data_source"),
            })),
        )
        return report

    def _prune_audit(self) -> int:
        return self.rt.audit.prune(self.rt.settings.audit_retention_days)

    def _browser_read(self) -> dict[str, Any]:
        """Refresh read-only browser snapshots. No-op when not configured."""
        return BrowserRunner(self.rt).refresh()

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
