"""Phase 6 API tests."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.config import Settings
from app.runtime import Runtime

TOKEN = "test-dashboard-token"


@pytest.fixture
def client(tmp_path):
    runtime = Runtime(Settings(
        root_dir=tmp_path, resimpli_use_mock=True,
        dashboard_token=TOKEN, sync_interval_minutes=600,
        health_check_interval_minutes=600,
    ))
    app = create_app(runtime)
    with TestClient(app) as test_client:
        yield test_client, runtime


def headers():
    return {"Authorization": f"Bearer {TOKEN}"}


def test_health_is_public(client):
    test_client, _ = client
    response = test_client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_authentication_required(client):
    test_client, _ = client
    assert test_client.get("/api/v1/status").status_code == 401
    assert test_client.get("/api/v1/status", headers=headers()).status_code == 200


def test_status_and_overview(client):
    test_client, runtime = client
    status = test_client.get("/api/v1/status", headers=headers()).json()
    assert status["source"] == "test"
    assert status["permission_level"] == "READ_ONLY"
    assert status["pending_approvals"] == 0
    overview = test_client.get("/api/v1/dashboard/overview", headers=headers()).json()
    assert "counts" in overview and "health" in overview


def test_entity_sync_list_and_analysis(client):
    test_client, _ = client
    assert test_client.post("/api/v1/leads/sync", headers=headers()).json()["status"] == "SUCCESS"
    listed = test_client.get("/api/v1/leads", headers=headers()).json()
    assert listed["total"] > 0
    assert test_client.get("/api/v1/leads?q=Test", headers=headers()).json()["total"] > 0
    assert test_client.post("/api/v1/automations/sync", headers=headers()).json()["status"] == "SUCCESS"
    analysis = test_client.post("/api/v1/automations/analyze", headers=headers()).json()
    assert analysis["count"] > 0


def test_ai_and_audit_endpoints(client):
    test_client, _ = client
    answer = test_client.post("/api/v1/ai/ask", headers=headers(), json={"question": "What needs attention?"}).json()
    assert answer["source"] in ("deterministic", "ollama")
    assert test_client.get("/api/v1/audit/verify", headers=headers()).json()["valid"] is True
    assert test_client.get("/api/v1/reports", headers=headers()).status_code == 200


def test_permission_change_requires_approval(client):
    test_client, _ = client
    response = test_client.post(
        "/api/v1/settings/permission-level", headers=headers(), json={"level": 3}
    )
    assert response.status_code == 403
    assert test_client.get("/api/v1/settings", headers=headers()).json()["permission_level"] == 1
