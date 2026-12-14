"""Phase 8 security, persistence and UI-build tests."""
from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.database.database import Database
from app.modules.leads import LeadsModule
from app.runtime import Runtime
from app.security.permissions import PermissionDenied, PermissionGuard, PermissionLevel

ROOT = Path(__file__).resolve().parents[1]


def test_audit_tampering_is_detected(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path))
    rt.initialize()
    rt.audit.log(actor="a", action="test", details={"value": 1})
    rt.db.execute("UPDATE audit_logs SET details_json='{\"value\":2}' WHERE id=1")
    valid, index = rt.audit.verify_chain()
    assert valid is False and index == 1
    rt.shutdown()


def test_nested_secrets_are_redacted(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path))
    rt.initialize()
    rt.audit.log(actor="a", action="test", before={
        "nested": {"api_token": "super-secret", "safe": "yes"},
        "items": [{"password": "hunter2"}],
    })
    row = rt.db.fetchone("SELECT before_json FROM audit_logs ORDER BY id DESC LIMIT 1")
    assert "super-secret" not in row["before_json"]
    assert "hunter2" not in row["before_json"]
    assert "yes" in row["before_json"]
    rt.shutdown()


def test_permission_decorator(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path))
    rt.initialize()
    guard = PermissionGuard(PermissionLevel.READ_ONLY)

    @guard(PermissionLevel.CONTROLLED_EXECUTION)
    def write():
        return "done"

    try:
        write()
        assert False, "expected denial"
    except PermissionDenied:
        pass
    rt.shutdown()


def test_data_survives_reopen(tmp_path):
    settings = Settings(root_dir=tmp_path)
    first = Database(settings.database_path, settings.migrations_dir)
    first.initialize()
    rt = Runtime(settings)
    rt.initialize()
    LeadsModule(rt).sync()
    count = rt.db.fetchone("SELECT COUNT(*) AS n FROM leads")["n"]
    rt.shutdown()
    second = Database(settings.database_path, settings.migrations_dir)
    second.initialize()
    assert second.fetchone("SELECT COUNT(*) AS n FROM leads")["n"] == count


def test_frontend_build_artifacts_exist():
    dist = ROOT / "frontend" / "dist"
    assert (dist / "index.html").exists()
    assert list((dist / "assets").glob("*.js"))
    assert list((dist / "assets").glob("*.css"))
