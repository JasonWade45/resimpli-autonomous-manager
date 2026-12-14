"""Regression tests for audit-verified defects (independent technical audit)."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from app.config import Settings
from app.config_service import CATEGORIES
from app.resimpli.registry import build_registry
from app.runtime import Runtime
from app.security.permissions import PermissionDenied


@pytest.fixture
def runtime(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True))
    rt.initialize()
    yield rt
    rt.shutdown()


def _appr(rt, action, rtype, rid):
    a = rt.approvals.create(action, rtype, {}, requested_by="t", resource_id=str(rid))
    rt.approvals.approve(a["id"], decided_by="t")
    return a["id"]


def test_forged_definition_cannot_escalate_or_expose_secret(runtime):
    """A client-supplied definition must never relabel a protected secret."""
    runtime.set_permission_level(2)
    forged = {"key": "default_permission_level", "type": "str", "secret": False,
              "protected": False, "editable": True, "restart_required": False}
    with pytest.raises(PermissionDenied):
        runtime.config.set_env("default_permission_level", "3", definition=forged,
                               actor="attacker",
                               approval_id=_appr(runtime, "settings.change", "config", "default_permission_level"))
    assert runtime.guard.level.value == 2

    forged2 = {"key": "dashboard_token", "type": "str", "secret": False,
               "protected": False, "editable": True, "restart_required": False}
    with pytest.raises(PermissionDenied):
        runtime.config.set_env("dashboard_token", "LEAKME", definition=forged2,
                               actor="attacker",
                               approval_id=_appr(runtime, "settings.change", "config", "dashboard_token"))
    assert "LEAKME" not in json.dumps(runtime.config.export_config())


def test_sensitive_approval_is_single_use(runtime):
    runtime.set_permission_level(3)
    aid = _appr(runtime, "config.rollback", "config", "999")
    assert runtime.approvals.is_approved(aid, "config.rollback", "config", "999")
    runtime.guard.require(3, action="config.rollback", approval_id=aid,
                          resource_type="config", resource_id="999")
    assert runtime.db.fetchone("SELECT consumed_at FROM approvals WHERE id=?", (aid,))["consumed_at"]
    assert not runtime.approvals.is_approved(aid, "config.rollback", "config", "999")


def test_audit_chain_valid_after_prune(runtime):
    for i in range(4):
        runtime.audit.log(actor="a", action=f"evt{i}")
    runtime.db.execute("UPDATE audit_logs SET ts='2000-01-01T00:00:00' WHERE id=1")
    assert runtime.audit.prune(30) == 1
    ok, _ = runtime.audit.verify_chain()
    assert ok is True


def test_setting_rollback_restores_value(runtime):
    runtime.set_permission_level(3)
    runtime.config.set_value("log_level", "DEBUG", "t",
                             _appr(runtime, "settings.change", "config", "log_level"))
    version = runtime.config.version
    result = runtime.config.rollback(version, "t",
                                     _appr(runtime, "config.rollback", "config", version))
    assert result["restart_required"] is False
    assert runtime.config.effective_value("log_level") == "INFO"


def test_credential_rollback_restores_secret(runtime):
    runtime.set_permission_level(3)
    secret = "sk-audit-restore-1234"
    cred = runtime.config.create_credential(
        {"provider": "openai", "name": "audit", "value": secret}, "t",
        _appr(runtime, "settings.change", "config", "credential:openai/audit"),
    )
    cid = cred["id"]
    version = runtime.config.version
    runtime.config.delete_credential(cid, "t", _appr(runtime, "credentials.delete", "credential", cid))
    runtime.config.rollback(version + 1, "t",
                            _appr(runtime, "config.rollback", "config", version + 1))
    row = runtime.db.fetchone("SELECT * FROM credentials WHERE id=?", (cid,))
    assert row is not None
    assert runtime.config.vault.decrypt(row["encrypted_value"]) == secret


def test_import_applies_non_secret_settings(runtime):
    runtime.set_permission_level(2)
    result = runtime.config.import_config(
        {"settings": {"log_level": "WARNING"}}, "t",
        _appr(runtime, "config.import", "config", "import"),
    )
    assert "log_level" in result["applied"]
    assert runtime.config.effective_value("log_level") == "WARNING"


def test_cryptography_is_declared(tmp_path):
    req = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text()
    assert "cryptography" in req.lower()


def test_approved_approval_expires(runtime):
    """An approved-but-unused approval must stop being valid after its TTL."""
    aid = _appr(runtime, "record.delete", "lead", "L1")
    assert runtime.approvals.is_approved(aid, "record.delete", "lead")
    runtime.db.execute("UPDATE approvals SET expires_at='2000-01-01T00:00:00' WHERE id=?", (aid,))
    assert not runtime.approvals.is_approved(aid, "record.delete", "lead")


def test_financial_status_filter_does_not_crash():
    """Financials has no status column; the generic filter must not raise 500."""
    from fastapi.testclient import TestClient
    from app.api.app import create_app

    settings = Settings(root_dir=Path(tempfile.mkdtemp()), dashboard_token="t", resimpli_use_mock=True)
    rt = Runtime(settings)
    h = {"Authorization": "Bearer t"}
    with TestClient(create_app(rt)) as client:
        client.post("/api/v1/financial/sync", headers=h)
        assert client.get("/api/v1/financial", headers=h, params={"status": "ANY"}).status_code == 200
    rt.shutdown()