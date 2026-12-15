"""Phase 7 scheduler, monitoring and recovery tests."""
from __future__ import annotations

import pytest

from app.automation.scheduler import AgentScheduler
from app.config import Settings
from app.resimpli.mock_client import MockResimpliClient
from app.runtime import Runtime
from app.security.approvals import ApprovalQueue


@pytest.fixture
def runtime(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True))
    rt.initialize()
    yield rt
    rt.shutdown()


def test_scheduler_job_registration(runtime):
    scheduler = AgentScheduler(runtime)
    scheduler.start()
    try:
        names = {j["name"] for j in scheduler.job_status()}
        assert names == {
            "sync_all", "health_check", "approval_expiry",
            "daily_report", "weekly_report", "monthly_report",
            "audit_prune", "database_backup", "browser_read",
        }
        assert all(j["status"] == "IDLE" for j in scheduler.job_status())
    finally:
        scheduler.shutdown(wait=False)


def test_job_bodies(runtime):
    scheduler = AgentScheduler(runtime)
    results = scheduler._sync_all()
    assert results["leads"]["status"] == "SUCCESS"
    assert runtime.db.fetchone("SELECT COUNT(*) AS n FROM ai_recommendations")["n"] > 0
    health = scheduler._health_check()
    assert health["healthy"] is True
    assert scheduler._expire_approvals() >= 0
    assert "generated_at" in scheduler._daily_report()
    assert scheduler._backup()


def test_failure_tracking_and_safe_recovery(runtime):
    scheduler = AgentScheduler(runtime)
    runtime._client = MockResimpliClient()
    runner = scheduler._wrap("sync_all", lambda: 1 / 0)
    for _ in range(3):
        runner()
    job = runtime.db.fetchone("SELECT * FROM background_jobs WHERE name='sync_all'")
    assert job["status"] == "FAILED"
    assert "ZeroDivisionError" in job["last_error"]
    assert job["failure_count"] == 3
    assert runtime._client is None  # stateless client safely reset
    errors = runtime.db.fetchall(
        "SELECT * FROM system_events WHERE component='recovery.sync_all'"
    )
    assert len(errors) == 1


def test_approval_expiry(runtime):
    queue = ApprovalQueue(runtime.db, runtime.audit, ttl_hours=-1)
    approval = queue.create("record.delete", "lead", {}, requested_by="test")
    assert runtime.approvals.expire_stale() >= 1
    assert queue.get(approval["id"])["status"] == "EXPIRED"
    assert not queue.is_approved(approval["id"], "record.delete", "lead")
