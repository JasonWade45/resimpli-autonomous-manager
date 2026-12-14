"""Phase 3 integration-layer tests (no network calls)."""
from __future__ import annotations

import pytest

from app.config import Settings
from app.resimpli.client import ResimpliAPIClient
from app.resimpli.factory import build_client, connection_status
from app.resimpli.mock_client import MockResimpliClient
from app.resimpli.normalizer import normalize
from app.resimpli.registry import EndpointNotVerified, build_registry

ENTITIES = [
    "leads", "buyers", "transactions", "automations",
    "marketing_campaigns", "financial_records",
]


def test_default_client_is_isolated_test_source(tmp_path):
    settings = Settings(root_dir=tmp_path, resimpli_use_mock=True)
    client = build_client(settings)
    assert isinstance(client, MockResimpliClient)
    assert client.source == "test"
    status = connection_status(client)
    assert status["connected"] is False
    assert status["status"] == "TEST_SOURCE"


def test_mock_returns_records_for_all_entities(tmp_path):
    client = MockResimpliClient()
    for entity in ENTITIES:
        records = client.list_records(entity)
        assert records, entity
        assert all("id" in r for r in records)


def test_normalizer_preserves_payload_and_detects_missing_fields():
    raw = {"id": "L-1", "full_name": "A", "email": "", "phone": "", "status": "NEW"}
    row = normalize("leads", raw, "test")
    assert row["external_id"] == "L-1"
    assert "email" in row["missing_fields_json"]
    assert "phone" in row["missing_fields_json"]
    assert "A" in row["payload_json"]
    assert normalize("leads", {"full_name": "no id"}, "test") is None


def test_registry_refuses_unverified_endpoints(tmp_path):
    settings = Settings(root_dir=tmp_path, resimpli_use_mock=False)
    registry = build_registry(settings)
    with pytest.raises(EndpointNotVerified):
        registry.get("leads")
    client = ResimpliAPIClient(settings, registry)
    auth = client.auth_check()
    assert auth["connected"] is False
    assert auth["status"] == "BLOCKED"
    assert "UNVERIFIED" in auth["reason"]
    with pytest.raises(EndpointNotVerified):
        client.list_records("leads")


def test_api_client_never_logs_token(tmp_path, capsys):
    settings = Settings(root_dir=tmp_path, resimpli_use_mock=False, resimpli_api_token="TOKEN-XYZ-123")
    client = ResimpliAPIClient(settings, build_registry(settings))
    client.auth_check()
    captured = capsys.readouterr()
    assert "TOKEN-XYZ-123" not in captured.out + captured.err
    assert "TOKEN-XYZ-123" not in str(client.describe())
