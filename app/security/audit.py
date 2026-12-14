"""Tamper-evident audit logging with before/after change records."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database.database import Database

_SECRET_KEY = re.compile(r"(?i)(pass(word)?|token|secret|cookie|authorization|api[_-]?key|session)")
_SECRET_VALUE = re.compile(r"(?i)bearer\s+[\w\-._~+/]+=*")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def redact_data(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: ("***REDACTED***" if _SECRET_KEY.search(str(k)) else redact_data(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_data(v) for v in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub("Bearer ***REDACTED***", value)
    return value


class AuditLogger:
    def __init__(self, db: Database) -> None:
        self.db = db

    def _anchor(self) -> str:
        """Checksum of the last pruned entry; keeps the chain verifiable after retention pruning."""
        row = self.db.fetchone(
            "SELECT value_json FROM settings_meta WHERE key='audit_chain_anchor'"
        )
        if not row:
            return "0" * 64
        try:
            return json.loads(row["value_json"])
        except (ValueError, TypeError):
            return "0" * 64

    def _set_anchor(self, checksum: str) -> None:
        self.db.execute(
            """INSERT INTO settings_meta(key, value_json) VALUES ('audit_chain_anchor', ?)
               ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
               updated_at=datetime('now')""",
            (json.dumps(checksum),),
        )

    def log(
        self,
        actor: str,
        action: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        permission_level: int | None = None,
        before: Any = None,
        after: Any = None,
        result: str = "success",
        details: Any = None,
    ) -> int:
        previous = self.db.fetchone("SELECT checksum FROM audit_logs ORDER BY id DESC LIMIT 1")
        # If every row was pruned, continue the chain from the retained anchor.
        prev_checksum = previous["checksum"] if previous else self._anchor()
        record = {
            "actor": actor,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "permission_level": permission_level,
            "before": redact_data(before),
            "after": redact_data(after),
            "result": result,
            "details": redact_data(details),
        }
        payload = _canonical(record)
        checksum = hashlib.sha256((prev_checksum + payload).encode("utf-8")).hexdigest()
        cur = self.db.execute(
            """INSERT INTO audit_logs
               (actor, action, resource_type, resource_id, permission_level,
                before_json, after_json, result, details_json, previous_checksum, checksum)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                actor,
                action,
                resource_type,
                resource_id,
                permission_level,
                _canonical(record["before"]),
                _canonical(record["after"]),
                result,
                _canonical(record["details"]),
                prev_checksum,
                checksum,
            ),
        )
        return int(cur.lastrowid)

    def list_logs(
        self,
        limit: int = 100,
        offset: int = 0,
        action: str | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        actor: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses, params = [], []
        if action:
            clauses.append("action = ?")
            params.append(action)
        if resource_type:
            clauses.append("resource_type = ?")
            params.append(resource_type)
        if resource_id:
            clauses.append("resource_id = ?")
            params.append(resource_id)
        if actor:
            clauses.append("actor = ?")
            params.append(actor)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.extend([limit, offset])
        rows = self.db.fetchall(
            f"SELECT * FROM audit_logs {where} ORDER BY id DESC LIMIT ? OFFSET ?", params
        )
        for row in rows:
            for key in ("before_json", "after_json", "details_json"):
                try:
                    row[key] = json.loads(row[key]) if row[key] else None
                except (ValueError, TypeError):
                    pass
        return rows

    def change_history(self, resource_type: str, resource_id: str) -> list[dict[str, Any]]:
        return self.list_logs(
            limit=500, resource_type=resource_type, resource_id=resource_id
        )

    def verify_chain(self) -> tuple[bool, int]:
        rows = self.db.fetchall("SELECT * FROM audit_logs ORDER BY id")
        # Anchor lives in settings_meta (outside the tamper-evident table), so
        # editing audit rows alone cannot forge the starting checksum.
        prev = self._anchor()
        for index, row in enumerate(rows, start=1):
            if row["previous_checksum"] != prev:
                return False, index
            record = {
                "actor": row["actor"],
                "action": row["action"],
                "resource_type": row["resource_type"],
                "resource_id": row["resource_id"],
                "permission_level": row["permission_level"],
                "before": json.loads(row["before_json"]),
                "after": json.loads(row["after_json"]),
                "result": row["result"],
                "details": json.loads(row["details_json"]),
            }
            expected = hashlib.sha256((prev + _canonical(record)).encode("utf-8")).hexdigest()
            if expected != row["checksum"]:
                return False, index
            prev = row["checksum"]
        return True, len(rows)

    def prune(self, retention_days: int) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
        # The first surviving row links to the last deleted row's checksum.
        # Persist that value as the new chain anchor so verify_chain still works.
        last = self.db.fetchone(
            "SELECT checksum FROM audit_logs WHERE ts < ? ORDER BY id DESC LIMIT 1", (cutoff,)
        )
        cur = self.db.execute("DELETE FROM audit_logs WHERE ts < ?", (cutoff,))
        if cur.rowcount and last:
            self._set_anchor(last["checksum"])
        return cur.rowcount
