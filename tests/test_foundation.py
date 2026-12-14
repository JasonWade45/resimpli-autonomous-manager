"""Phase 2 foundation tests."""
from __future__ import annotations

import pytest

from app.config import Settings
from app.runtime import Runtime
from app.security.permissions import (
    ApprovalRequired,
    PermissionDenied,
    PermissionGuard,
    PermissionLevel,
)

REQUIRED_TABLES = {
    "leads", "buyers", "transactions", "automations", "marketing_campaigns",
    "financial_records", "sync_history", "audit_logs", "approvals",
    "background_jobs", "system_events", "ai_recommendations", "application_settings",
    "schema_migrations",
}


@pytest.fixture
def runtime(tmp_path):
    settings = Settings(root_dir=tmp_path, dashboard_token="super-secret-token")
    rt = Runtime(settings)
    rt.initialize()
    yield rt
    rt.shutdown()


def test_all_tables_created(runtime):
    rows = runtime.db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")
    names = {r["name"] for r in rows}
    assert REQUIRED_TABLES <= names, REQUIRED_TABLES - names


def test_migrations_are_idempotent(runtime):
    assert runtime.db.migrate() == []
    assert {r["version"] for r in runtime.db.fetchall("SELECT * FROM schema_migrations")} == {
        "001_initial_schema", "002_settings_center", "003_automation"
    }


def test_audit_chain_and_redaction(runtime):
    aid = runtime.audit.log(
        actor="tester", action="test.action", resource_type="lead", resource_id="L1",
        permission_level=1, after={"api_token": "abc123secret", "note": "hello"},
    )
    row = runtime.db.fetchone("SELECT * FROM audit_logs WHERE id=?", (aid,))
    assert "abc123secret" not in row["after_json"]
    assert "***REDACTED***" in row["after_json"]
    ok, _ = runtime.audit.verify_chain()
    assert ok


def test_approval_lifecycle(runtime):
    approval = runtime.approvals.create("record.delete", "lead", {"id": "L1"}, requested_by="tester")
    assert not runtime.approvals.is_approved(approval["id"], "record.delete", "lead")
    with pytest.raises(ValueError):
        runtime.approvals.approve(approval["id"] + 999)
    runtime.approvals.approve(approval["id"], decided_by="operator")
    assert runtime.approvals.is_approved(approval["id"], "record.delete", "lead")
    assert not runtime.approvals.is_approved(approval["id"], "message.send", "lead")
    runtime.approvals.consume(approval["id"])
    assert not runtime.approvals.is_approved(approval["id"], "record.delete", "lead")


def test_permission_levels():
    guard = PermissionGuard(PermissionLevel.READ_ONLY)
    with pytest.raises(PermissionDenied):
        guard.require(PermissionLevel.CONTROLLED_EXECUTION)
    guard = PermissionGuard(3)
    with pytest.raises(ApprovalRequired):
        guard.require(3, action="automation.activate")
    guard.require(3, action="lead.update")


def test_public_config_hides_secrets(runtime):
    public = runtime.settings.public_dict()
    assert "super-secret-token" not in str(public)
    assert public["dashboard_auth_enabled"] is True
    assert public["permission_level"] == 1
