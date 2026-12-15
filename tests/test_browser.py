"""Phase 3: read-only browser capture layer (no real browser required)."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.automation.scheduler import AgentScheduler
from app.browser.client import BrowserReadClient, BrowserSnapshotMissing
from app.browser.guard import ReadOnlyGuard
from app.browser.profile import CaptureProfile, apply_field_map, extract_records
from app.browser.runner import BrowserRunner
from app.config import Settings
from app.resimpli.mock_client import MockResimpliClient
from app.resimpli.registry import EndpointNotVerified
from app.runtime import Runtime


def make_runtime(tmp_path, **overrides):
    settings = Settings(root_dir=tmp_path, resimpli_use_mock=True, **overrides)
    rt = Runtime(settings)
    rt.initialize()
    return rt


# ---- guard -------------------------------------------------------------
def test_guard_allows_reads_and_blocks_mutations():
    guard = ReadOnlyGuard()
    assert guard.check("GET", "https://app.resimpli.com/api/leads").allowed is True
    assert guard.check("POST", "https://app.resimpli.com/api/auth/login").allowed is True
    assert guard.check("POST", "https://app.resimpli.com/api/leads/list").allowed is True

    blocked = [
        ("DELETE", "https://app.resimpli.com/api/leads/1"),
        ("PUT", "https://app.resimpli.com/api/leads/1"),
        ("PATCH", "https://app.resimpli.com/api/leads/1"),
        ("POST", "https://app.resimpli.com/api/automations/send"),
        ("POST", "https://app.resimpli.com/api/leads/create"),
        ("POST", "https://app.resimpli.com/api/leads/bulk-update"),
    ]
    for method, url in blocked:
        decision = guard.check(method, url)
        assert decision.allowed is False, f"{method} {url} should be blocked"

    summary = guard.summary()
    assert summary["blocked_requests"] == len(blocked)
    assert len(summary["violations"]) == len(blocked)
    assert all(v["reason"] for v in summary["violations"])


def test_guard_respects_explicit_post_allowlist():
    guard = ReadOnlyGuard(allowed_post_patterns=["/api/opaque-read"])
    assert guard.check("POST", "https://app.resimpli.com/api/opaque-read").allowed is True
    # A write-shaped URL is still blocked even if it contains the pattern.
    assert guard.check("POST", "https://app.resimpli.com/api/opaque-read/delete").allowed is False


# ---- profile parsing ---------------------------------------------------
def test_extract_records_and_field_map():
    payload = {"data": {"items": [{"_id": "a", "address": "1 Main St"}]}}
    records = extract_records(payload, "data.items")
    assert len(records) == 1 and records[0]["_id"] == "a"
    assert extract_records(payload, "data.missing") == []
    assert extract_records({"rows": [1, 2]}, "rows") == []

    mapped = apply_field_map(records, {"property_address": "address"})
    assert mapped[0]["property_address"] == "1 Main St"
    assert mapped[0]["address"] == "1 Main St"


def test_profile_loads_entities(tmp_path):
    path = tmp_path / "profile.yaml"
    path.write_text(
        "base_url: https://app.resimpli.com\n"
        "start_urls: [https://app.resimpli.com/transactions]\n"
        "entities:\n"
        "  transactions:\n"
        "    url_pattern: /transactions\n"
        "    records_path: data\n"
        "    field_map: {property_address: address}\n",
        encoding="utf-8",
    )
    profile = CaptureProfile.load(path)
    assert profile.configured is True
    assert profile.entities["transactions"].records_path == "data"
    assert profile.entities["transactions"].field_map == {"property_address": "address"}


# ---- snapshot client ---------------------------------------------------
def test_snapshot_client_reads_snapshots(tmp_path):
    rt = make_runtime(tmp_path)
    try:
        client = BrowserReadClient(rt.settings)
        assert client.has_snapshot("transactions") is False
        assert client.auth_check()["connected"] is False

        snap = rt.settings.browser_snapshots_dir / "transactions.json"
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_text(json.dumps({
            "entity": "transactions",
            "captured_at": "2026-01-01T00:00:00+00:00",
            "records": [{"id": "t1", "property_address": "1 Main St", "status": "OPEN"}],
        }), encoding="utf-8")

        assert client.has_snapshot("transactions") is True
        rows = client.list_records("transactions")
        assert len(rows) == 1 and rows[0]["id"] == "t1"
        assert client.auth_check()["connected"] is True
        assert client.describe()["writes"] == "never"
    finally:
        rt.shutdown()


def test_snapshot_client_raises_when_missing(tmp_path):
    rt = make_runtime(tmp_path)
    try:
        try:
            BrowserReadClient(rt.settings).list_records("automations")
            raise AssertionError("expected BrowserSnapshotMissing")
        except BrowserSnapshotMissing:
            pass
    finally:
        rt.shutdown()


# ---- scheduler fallback ------------------------------------------------
class _UnverifiedRegistry:
    def get(self, name: str):
        if name == "transactions":
            raise EndpointNotVerified("no verified endpoint for transactions")
        return object()


class _RegistryClient(MockResimpliClient):
    """Mock payloads but with a registry that marks transactions unsupported."""

    def __init__(self) -> None:
        super().__init__()
        self.registry = _UnverifiedRegistry()


def test_browser_snapshot_fills_api_gap(tmp_path):
    rt = make_runtime(tmp_path, browser_read_enabled=True)
    try:
        rt._client = _RegistryClient()
        snap = rt.settings.browser_snapshots_dir / "transactions.json"
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_text(json.dumps({
            "entity": "transactions",
            "captured_at": "2026-01-01T00:00:00+00:00",
            "records": [
                {"id": "t1", "property_address": "1 Main St", "status": "OPEN"},
                {"id": "t2", "property_address": "2 Oak Ave", "status": "CLOSED"},
            ],
        }), encoding="utf-8")

        results = AgentScheduler(rt)._sync_all()
        assert results["transactions"]["status"] == "SUCCESS"
        assert results["transactions"]["fetched"] == 2
        assert results["transactions"]["written"] == 2
        assert rt.db.fetchone(
            "SELECT COUNT(*) AS n FROM transactions"
        )["n"] >= 2
    finally:
        rt.shutdown()


def test_unsupported_stays_skipped_without_snapshot(tmp_path):
    rt = make_runtime(tmp_path, browser_read_enabled=True)
    try:
        rt._client = _RegistryClient()
        results = AgentScheduler(rt)._sync_all()
        assert results["transactions"]["status"] == "UNSUPPORTED"
    finally:
        rt.shutdown()


# ---- runner is inert unless configured ---------------------------------
def test_runner_unavailable_by_default(tmp_path):
    rt = make_runtime(tmp_path)
    try:
        runner = BrowserRunner(rt)
        status = runner.status()
        assert status["enabled"] is False
        assert status["read_only"] is True
        assert status["available"] is False
        assert "browser_read_enabled" in status["reason"]
        assert runner.refresh()["status"] == "UNAVAILABLE"
        assert runner.discover()["status"] == "UNAVAILABLE"
    finally:
        rt.shutdown()


def test_runner_reports_missing_profile_when_enabled(tmp_path):
    rt = make_runtime(tmp_path, browser_read_enabled=True)
    try:
        status = BrowserRunner(rt).status()
        assert status["enabled"] is True
        assert status["available"] is False
        assert "profile" in status["reason"] or "session" in status["reason"]
    finally:
        rt.shutdown()


def test_pick_best_and_summarise_response():
    candidates = [
        {"url": "/transactions?page=1", "method": "POST", "status": 200,
         "body": {"data": [{"id": "1"}]}},
        {"url": "/transactions?page=2", "method": "POST", "status": 200,
         "body": {"data": [{"id": "1"}, {"id": "2"}, {"id": "3"}]}},
    ]
    best = BrowserRunner._pick_best(candidates, "data")
    assert best is not None and len(best["body"]["data"]) == 3
    summary = BrowserRunner._summarise_response(best)
    assert summary["record_count"] == 3
    assert "data" in summary["top_level_keys"]


# ---- API ---------------------------------------------------------------
def test_browser_status_endpoint(tmp_path):
    rt = make_runtime(tmp_path)
    app = create_app(rt)
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/automation/browser/status")
            assert response.status_code == 200
            body = response.json()
            assert body["read_only"] is True
            assert body["enabled"] is False
    finally:
        rt.shutdown()
