"""Settings Center: encryption, authorization, validation, history and API."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.config import Settings
from app.config_service import CATEGORIES, ConfigError
from app.integrations import providers as provider_module
from app.runtime import Runtime
from app.security.permissions import PermissionDenied
from app.security.secrets import SecretVault

TOKEN = "settings-center-token"
SECRET = "sk-abcdefghijklmnopqrstuvwxyz123456"


@pytest.fixture
def runtime(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path, dashboard_token=TOKEN, resimpli_use_mock=True))
    rt.initialize()
    rt.set_permission_level(3)
    yield rt
    rt.shutdown()


def approve(rt, action, resource_type, resource_id):
    entry = rt.approvals.create(
        action, resource_type, {}, requested_by="test", resource_id=str(resource_id)
    )
    rt.approvals.approve(entry["id"], decided_by="test")
    return entry["id"]


def test_vault_uses_separate_key_and_no_plaintext(tmp_path):
    vault = SecretVault.for_root(tmp_path)
    blob = vault.encrypt(SECRET)
    assert SECRET not in blob
    assert vault.decrypt(blob) == SECRET
    assert vault.mask(SECRET) == "sk-********************"
    assert vault.key_path == tmp_path / "data" / "secrets.key"
    assert vault.key_path.exists()


def test_credential_encrypted_masked_and_audited(runtime):
    approval = approve(runtime, "settings.change", "config", "credential:openai/main")
    credential = runtime.config.create_credential(
        {"provider": "openai", "name": "main", "value": SECRET,
         "base_url": "https://api.openai.com/v1", "enabled": True},
        actor="test", approval_id=approval,
    )
    assert credential["masked_value"] == "sk-********************"
    assert SECRET not in json.dumps(credential)
    raw = runtime.db.fetchone("SELECT * FROM credentials WHERE id=?", (credential["id"],))
    assert SECRET not in raw["encrypted_value"]
    assert runtime.config.reveal_credential(credential["id"], "test",
        approve(runtime, "credentials.reveal", "credential", credential["id"])) == SECRET
    logs = json.dumps(runtime.audit.list_logs(limit=200))
    assert SECRET not in logs
    assert runtime.config.test_credential(credential["id"])["status"] in {"SUCCESS", "FAILED", "BLOCKED"}


def test_reveal_and_delete_require_approval(runtime):
    approval = approve(runtime, "settings.change", "config", "credential:groq/main")
    credential = runtime.config.create_credential(
        {"provider": "groq", "name": "main", "value": SECRET}, "test", approval
    )
    with pytest.raises(PermissionDenied):
        runtime.config.reveal_credential(credential["id"], "test", None)
    with pytest.raises(PermissionDenied):
        runtime.config.delete_credential(credential["id"], "test", None)


def test_validation_and_12_categories(runtime):
    assert len(CATEGORIES) == 12
    with pytest.raises(ConfigError):
        runtime.config.validate({"label": "URL", "type": "url", "required": True}, "not-a-url")
    with pytest.raises(ConfigError):
        runtime.config.validate({"label": "N", "type": "int", "min": 1, "max": 3, "required": True}, 9)
    assert runtime.config.validate({"label": "N", "type": "int", "min": 1, "max": 3}, "2") == 2


def test_env_variable_lifecycle_and_history(runtime):
    approval = approve(runtime, "settings.change", "config", "CUSTOM_FLAG")
    result = runtime.config.set_env("CUSTOM_FLAG", "enabled", actor="test", approval_id=approval)
    assert result["restart_required"] is True
    row = runtime.db.fetchone("SELECT * FROM env_variables WHERE key='CUSTOM_FLAG'")
    assert runtime.config.vault.decrypt(row["encrypted_value"]) == "enabled"
    assert "enabled" not in row["encrypted_value"]
    version = runtime.config.version
    delete_approval = approve(runtime, "settings.change", "env", "CUSTOM_FLAG")
    runtime.config.delete_env("CUSTOM_FLAG", "test", delete_approval)
    assert runtime.db.fetchone("SELECT * FROM env_variables WHERE key='CUSTOM_FLAG'") is None
    delete_version = version + 1
    rollback_approval = approve(runtime, "config.rollback", "config", str(delete_version))
    runtime.config.rollback(delete_version, "test", rollback_approval)
    assert runtime.db.fetchone("SELECT * FROM env_variables WHERE key='CUSTOM_FLAG'") is not None


def test_export_contains_no_secrets(runtime):
    approval = approve(runtime, "settings.change", "config", "credential:anthropic/main")
    runtime.config.create_credential(
        {"provider": "anthropic", "name": "main", "value": SECRET}, "test", approval
    )
    exported = json.dumps(runtime.config.export_config())
    assert SECRET not in exported
    assert "value" not in exported or SECRET not in exported


class FakeResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text


class FakeClient:
    status = 200

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def request(self, *args, **kwargs):
        return FakeResponse(self.status, '{"data":[{"id":"model"}]}')


def test_connection_test_requires_real_response(monkeypatch, runtime):
    monkeypatch.setattr(provider_module.httpx, "Client", FakeClient)
    credential = {"base_url": "https://api.openai.com/v1", "extra": {}}
    ok = provider_module.test_connection("openai", credential, SECRET)
    assert ok["status"] == "SUCCESS" and ok["ok"] is True
    FakeClient.status = 401
    bad = provider_module.test_connection("openai", credential, SECRET)
    assert bad["status"] == "FAILED" and bad["ok"] is False
    assert bad["http_status"] == 401
    assert SECRET not in bad["message"]


def test_resimpli_connection_blocked_without_verified_endpoint(runtime):
    from app.resimpli.registry import EndpointNotVerified

    def blocked_getter(name):
        raise EndpointNotVerified(f"Endpoint '{name}' is UNVERIFIED")

    result = provider_module.test_connection(
        "resimpli", {"base_url": "https://api.example.test"}, SECRET, blocked_getter
    )
    assert result["status"] == "BLOCKED" and result["ok"] is False
    assert "UNVERIFIED" in result["message"]


def test_settings_center_api_flow(tmp_path):
    runtime = Runtime(Settings(root_dir=tmp_path, dashboard_token=TOKEN, resimpli_use_mock=True))
    runtime.initialize()
    runtime.set_permission_level(3)
    approval = approve(runtime, "settings.change", "config", "credential:custom/primary")
    app = create_app(runtime)
    h = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app) as client:
        assert client.get("/api/v1/settings-center/overview", headers=h).status_code == 200
        catalog = client.get("/api/v1/settings-center/catalog", headers=h).json()
        assert len({i["category"] for i in catalog["items"]}) == 12
        assert SECRET not in json.dumps(catalog["items"])
        created = client.post("/api/v1/settings-center/credentials", headers=h, json={
            "provider": "custom", "name": "primary", "value": SECRET,
            "base_url": "https://example.test", "approval_id": approval,
        })
        assert created.status_code == 200
        cid = created.json()["id"]
        listed = client.get("/api/v1/settings-center/credentials", headers=h).json()
        assert SECRET not in json.dumps(listed)
        assert listed["items"][0]["masked_value"] == "sk-********************"
        reveal_approval = approve(runtime, "credentials.reveal", "credential", cid)
        revealed = client.post(f"/api/v1/settings-center/credentials/{cid}/reveal", headers=h,
                               json={"approval_id": reveal_approval})
        assert revealed.json()["value"] == SECRET
        exported = client.get("/api/v1/settings-center/export", headers=h).text
        assert SECRET not in exported
        assert client.get("/api/v1/settings-center/history", headers=h).status_code == 200
    runtime.shutdown()


def test_frontend_bundle_contains_settings_center():
    assets = list((Path(__file__).resolve().parents[1] / "frontend" / "dist" / "assets").glob("*.js"))
    assert assets
    assert any("Configuration History" in a.read_text(encoding="utf-8") for a in assets)
