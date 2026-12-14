"""Approval queue for level-3 sensitive operations."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database.database import Database
from app.security.audit import AuditLogger


class ApprovalQueue:
    def __init__(self, db: Database, audit: AuditLogger, ttl_hours: int = 24) -> None:
        self.db = db
        self.audit = audit
        self.ttl_hours = ttl_hours

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create(
        self,
        action: str,
        resource_type: str,
        payload: dict[str, Any],
        requested_by: str = "system",
        resource_id: str | None = None,
        permission_level: int = 3,
    ) -> dict[str, Any]:
        expires = (datetime.now(timezone.utc) + timedelta(hours=self.ttl_hours)).isoformat()
        cur = self.db.execute(
            """INSERT INTO approvals
               (requested_by, action, resource_type, resource_id, payload_json,
                permission_level, expires_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                requested_by,
                action,
                resource_type,
                resource_id,
                json.dumps(payload, default=str),
                permission_level,
                expires,
            ),
        )
        approval_id = int(cur.lastrowid)
        self.audit.log(
            actor=requested_by,
            action="approval.requested",
            resource_type="approval",
            resource_id=str(approval_id),
            permission_level=permission_level,
            after={"action": action, "resource_type": resource_type, "expires_at": expires},
        )
        return self.get(approval_id)  # type: ignore[return-value]

    def get(self, approval_id: int) -> dict[str, Any] | None:
        row = self.db.fetchone("SELECT * FROM approvals WHERE id = ?", (approval_id,))
        if row:
            row["payload"] = json.loads(row.pop("payload_json") or "{}")
            # Expiry applies to every non-final state, including APPROVED:
            # a never-used approval must not stay valid forever.
            row["expired"] = row["status"] not in {"EXPIRED", "REJECTED"} and row["expires_at"] < self._now()
        return row

    def list(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if status:
            rows = self.db.fetchall(
                "SELECT * FROM approvals WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            )
        else:
            rows = self.db.fetchall("SELECT * FROM approvals ORDER BY id DESC LIMIT ?", (limit,))
        for row in rows:
            row["payload"] = json.loads(row.pop("payload_json") or "{}")
            # Expiry applies to every non-final state, including APPROVED:
            # a never-used approval must not stay valid forever.
            row["expired"] = row["status"] not in {"EXPIRED", "REJECTED"} and row["expires_at"] < self._now()
        return rows

    def pending(self) -> list[dict[str, Any]]:
        return self.list(status="PENDING")

    def approve(self, approval_id: int, decided_by: str = "operator", note: str = "") -> dict[str, Any] | None:
        approval = self.get(approval_id)
        if not approval:
            raise ValueError(f"Approval {approval_id} not found")
        if approval["status"] != "PENDING" or approval["expired"]:
            raise ValueError("Approval is no longer pending")
        self.db.execute(
            "UPDATE approvals SET status='APPROVED', decided_by=?, decided_at=?, decision_note=? WHERE id=?",
            (decided_by, self._now(), note, approval_id),
        )
        self.audit.log(
            actor=decided_by,
            action="approval.approved",
            resource_type="approval",
            resource_id=str(approval_id),
            permission_level=approval["permission_level"],
            before={"status": "PENDING"},
            after={"status": "APPROVED", "note": note},
        )
        return self.get(approval_id)

    def reject(self, approval_id: int, decided_by: str = "operator", note: str = "") -> dict[str, Any] | None:
        approval = self.get(approval_id)
        if not approval:
            return None
        self.db.execute(
            "UPDATE approvals SET status='REJECTED', decided_by=?, decided_at=?, decision_note=? WHERE id=?",
            (decided_by, self._now(), note, approval_id),
        )
        self.audit.log(
            actor=decided_by,
            action="approval.rejected",
            resource_type="approval",
            resource_id=str(approval_id),
            before={"status": approval["status"]},
            after={"status": "REJECTED", "note": note},
        )
        return self.get(approval_id)

    def consume(self, approval_id: int) -> None:
        """Mark as consumed after a single execution to prevent replay."""
        self.db.execute(
            "UPDATE approvals SET consumed_at=? WHERE id=? AND status='APPROVED'",
            (self._now(), approval_id),
        )

    def expire_stale(self) -> int:
        cur = self.db.execute(
            "UPDATE approvals SET status='EXPIRED' WHERE status='PENDING' AND expires_at < ?",
            (self._now(),),
        )
        return cur.rowcount

    def is_approved(
        self,
        approval_id: int,
        action: str | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
    ) -> bool:
        approval = self.get(approval_id)
        if not approval or approval["status"] != "APPROVED" or approval["expired"] or approval["consumed_at"]:
            return False
        if action and approval["action"] != action:
            return False
        if resource_type and approval["resource_type"] != resource_type:
            return False
        if resource_id and str(approval["resource_id"] or "") != str(resource_id):
            return False
        return True
