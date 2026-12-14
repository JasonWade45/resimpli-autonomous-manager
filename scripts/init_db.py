"""Initialize the SQLite database and apply all pending migrations.

Called by setup_windows.ps1; also safe to run manually at any time:
    python scripts/init_db.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.runtime import Runtime  # noqa: E402


def main() -> int:
    runtime = Runtime()
    runtime.initialize()
    versions = [r["version"] for r in runtime.db.fetchall(
        "SELECT version FROM schema_migrations ORDER BY version"
    )]
    tables = runtime.db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")
    print(f"Database: {runtime.settings.database_path}")
    print(f"Migration versions applied: {', '.join(versions)}")
    print(f"Tables present: {len(tables)}")
    runtime.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
