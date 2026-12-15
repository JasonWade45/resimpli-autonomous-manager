"""Phase 1 automation: incremental sync, alerts, reports and controls."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.automation.alerts import AlertCenter
from app.automation.scheduler import AgentScheduler
from app.config import Settings
from app.modules.leads import LeadsModule
from app.runtime import Runtime


def make_runtime(tmp_path, **overrides):
    settings = Settings(root_dir=tmp_path, resimpli_use_mock=True, **overrides)
    rt = Runtime(settings)
    rt.initialize()
    return rt


def test_incremental_sync_skips_unchanged_dataset(tmp_path):
    rt = make_runtime(tmp_path)
    try:
        first = LeadsModule(rt).sync()
        assert first["status"] == "SUCCESS" and first["written"] > 0
        assert first["unchanged"] is False
        state = rt.db.fetchone("SELECT * FROM sync_state WHERE entity='leads'")
        assert state and state["fingerprint"] == first["fingerprint"]

        second = LeadsModule(rt).sync()
        assert second["unchanged"] is True
        assert second["written"] == 0
        assert second["fetched"] == first["fetched"]
        state = rt.db.fetchone("SELECT * FROM sync_state WHERE entity='leads'")
        assert state["unchanged_runs"] >= 1
        assert state["last_change_at"] is not None

        # Force bypasses the skip.
        forced = LeadsModule(runtime=rt).sync(force=True)
        assert forced["unchanged"] is False and forced["written"] > 0
    finally:
        rt.shutdown()


def test_alert_dedupe_and_acknowledge(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True))
    rt.db.initialize()
    alerts = AlertCenter(rt)
    first = alerts.sync_failed("leads", "connection reset")
    second = alerts.sync_failed("leads", "connection reset again")
    assert first is not None and second is None
    items = alerts.list()
    assert len(items) == 1 and items[0]["level"] == "ERROR"
    assert alerts.acknowledge(items[0]["id"]) is True
    assert alerts.counts() == {"acknowledged": 1}
    rt.db.close()


def test_health_degraded_creates_notification(tmp_path):
    from app.automation.scheduler import AgentScheduler
    from app.database.database import Database

    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True))
    rt.initialize()
    # Force an unhealthy report by writing a failed sync entry.
    rt.db.execute(
        """INSERT INTO sync_history(entity, operation, source, status, started_at)
           VALUES ('leads','sync','test','FAILED',datetime('now'))"""
    )
    scheduler = AgentScheduler(rt)
    report = scheduler._health_check()
    assert report["healthy"] is False
    notes = AlertCenter(rt).list()
    assert any(n["category"] == "health" for n in notes)

    # Stale failures outside the 30-minute window must not keep health degraded.
    rt.db.execute("UPDATE sync_history SET started_at=datetime('now', '-2 hours')")
    report2 = scheduler._health_check()
    assert report2["healthy"] is True
    rt.db.close()


def test_stale_dataset_marks_health_unhealthy(tmp_path):
    from app.automation.scheduler import AgentScheduler

    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True,
                          data_freshness_max_minutes=1))
    rt.initialize()
    rt.db.execute(
        """INSERT INTO sync_state(entity, last_success_at, last_fetched, last_written)
           VALUES ('leads', datetime('now', '-2 hours'), 10, 10)"""
    )
    report = AgentScheduler(rt)._health_check()
    assert report["healthy"] is False
    assert any("Stale datasets" in issue for issue in report["issues"])
    assert report["stale_datasets"][0]["entity"] == "leads"
    rt.db.close()


def test_webhook_disabled_by_default_and_signed_when_enabled(tmp_path, monkeypatch):
    from app.automation.webhook import WebhookDispatcher

    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True))
    rt.initialize()
    monkeypatch.delenv("RESIMPLI_AGENT_ALERT_WEBHOOK_URL", raising=False)
    dispatcher = WebhookDispatcher(rt)
    assert dispatcher.enabled is False
    assert dispatcher.deliver({"level": "ERROR", "title": "x"})["delivered"] is False

    monkeypatch.setenv("RESIMPLI_AGENT_ALERT_WEBHOOK_URL", "https://example.test/hook")
    monkeypatch.setenv("RESIMPLI_AGENT_ALERT_WEBHOOK_KEY", "shared-secret")
    calls = {}

    class FakeResponse:
        status_code = 200

    def fake_post(url, content=None, headers=None, timeout=None, follow_redirects=None):
        calls["url"] = url
        calls["headers"] = headers
        calls["content"] = content
        return FakeResponse()

    monkeypatch.setattr("app.automation.webhook.httpx.post", fake_post)
    dispatcher = WebhookDispatcher(rt)
    assert dispatcher.enabled is True
    result = dispatcher.deliver({"level": "WARN", "category": "health", "title": "degraded"})
    assert result["delivered"] is True
    assert calls["url"] == "https://example.test/hook"
    assert "X-REsimpli-Signature" in calls["headers"]
    assert b"degraded" in calls["content"]
    rt.db.close()


def test_automation_api_and_job_toggle(tmp_path):
    from fastapi.testclient import TestClient

    from app.api.app import create_app

    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True))
    rt.initialize()
    with TestClient(create_app(rt)) as client:
        _run_api_assertions(client, rt)
    rt.shutdown()


def _run_api_assertions(client, rt) -> None:
    headers = {}
    status = client.get("/api/v1/automation/status", headers=headers)
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["scheduler_running"] is True
    assert any(j["name"] == "sync_all" for j in body["jobs"])

    # Level 1 cannot toggle jobs.
    denied = client.post("/api/v1/automation/jobs/health_check/toggle",
                         json={"enabled": False}, headers=headers)
    assert denied.status_code == 403

    rt.set_permission_level(2)
    toggled = client.post("/api/v1/automation/jobs/health_check/toggle",
                          json={"enabled": False}, headers=headers)
    assert toggled.status_code == 200 and toggled.json()["enabled"] is False
    assert rt.db.fetchone(
        "SELECT enabled FROM background_jobs WHERE name='health_check'"
    )["enabled"] == 0
    synced = client.post("/api/v1/automation/sync", headers=headers)
    assert synced.status_code == 200 and "results" in synced.json()
    rt.shutdown()


def test_live_unsupported_entities_are_skipped(tmp_path):
    """Entities with no verified endpoint must be SKIPPED, not ERROR alerts."""
    from pathlib import Path
    from app.automation.scheduler import AgentScheduler
    from app.resimpli.registry import EndpointRegistry

    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=False))
    rt.initialize()

    reg = EndpointRegistry(
        Path(__file__).resolve().parents[1] / "config" / "resimpli_endpoints.example.yaml"
    )

    class FakeLive:
        source = "resimpli_live"
        registry = reg

    rt._client = FakeLive()
    scheduler = AgentScheduler(rt)
    results = scheduler._sync_all()
    assert results["transactions"]["status"] == "UNSUPPORTED"
    assert results["automations"]["status"] == "UNSUPPORTED"
    rt.db.close()

