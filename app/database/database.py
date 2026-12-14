"""Thread-safe SQLite access with versioned migrations and WAL journaling."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

from app.logging_config import get_logger

logger = get_logger("database")


class Database:
    def __init__(self, path: Path, migrations_dir: Path | None = None):
        self.path = Path(path)
        self.migrations_dir = migrations_dir
        self._local = threading.local()
        self._write_lock = threading.RLock()

    # ---- connection management ----------------------------------------
    def connect(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), timeout=30, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=30000")
            self._local.conn = conn
        return conn

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    # ---- query helpers -------------------------------------------------
    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        with self._write_lock:
            cur = self.connect().execute(sql, tuple(params))
            self.connect().commit()
            return cur

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        with self._write_lock:
            conn = self.connect()
            conn.executemany(sql, [tuple(r) for r in rows])
            conn.commit()

    def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        row = self.connect().execute(sql, tuple(params)).fetchone()
        return dict(row) if row is not None else None

    def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.connect().execute(sql, tuple(params)).fetchall()]

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._write_lock:
            conn = self.connect()
            conn.execute("BEGIN")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    # ---- migrations ----------------------------------------------------
    def initialize(self) -> list[str]:
        conn = self.connect()
        conn.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                   version TEXT PRIMARY KEY,
                   applied_at TEXT NOT NULL DEFAULT (datetime('now'))
               )"""
        )
        conn.commit()
        return self.migrate()

    def migrate(self) -> list[str]:
        if not self.migrations_dir or not self.migrations_dir.exists():
            logger.warning("No migrations directory configured")
            return []
        applied: list[str] = []
        conn = self.connect()
        existing = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        for script in sorted(self.migrations_dir.glob("*.sql")):
            version = script.stem
            if version in existing:
                continue
            logger.info("Applying migration %s", version)
            sql = script.read_text(encoding="utf-8")
            try:
                # executescript manages its own transaction boundaries.
                conn.executescript(sql)
                conn.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
                conn.commit()
                applied.append(version)
            except Exception:
                logger.exception("Migration %s failed", version)
                raise
        return applied

    # ---- generic CRUD for module repositories --------------------------
    def upsert(self, table: str, key: str, values: dict[str, Any]) -> None:
        """Insert or update by a single unique key column. Table names are internal."""
        if not values:
            return
        cols = list(values)
        placeholders = ", ".join("?" for _ in cols)
        update_cols = [c for c in cols if c != key]
        if not update_cols:
            sql = (
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders}) "
                f"ON CONFLICT({key}) DO NOTHING"
            )
        else:
            updates = ", ".join(f"{c}=excluded.{c}" for c in update_cols)
            sql = (
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders}) "
                f"ON CONFLICT({key}) DO UPDATE SET {updates}, updated_at=datetime('now')"
            )
        self.execute(sql, [values[c] for c in cols])
