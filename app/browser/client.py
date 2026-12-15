"""Snapshot-backed read client.

`sync()` never drives a browser. A separate capture job writes JSON snapshots to
disk; this client simply serves those snapshots to the normal sync pipeline, so
the ingestion path stays deterministic and testable.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.logging_config import get_logger

logger = get_logger("resimpli.browser_read")


class BrowserSnapshotMissing(Exception):
    """Raised when no captured snapshot exists for an entity yet."""


class BrowserReadClient:
    source = "resimpli_browser_read"

    def __init__(self, settings) -> None:
        self.settings = settings
        self.dir: Path = settings.browser_snapshots_dir

    # ---- introspection -------------------------------------------------
    def snapshot_path(self, entity: str) -> Path:
        return self.dir / f"{entity}.json"

    def has_snapshot(self, entity: str) -> bool:
        return self.snapshot_path(entity).exists()

    def snapshot_meta(self, entity: str) -> dict[str, Any]:
        path = self.snapshot_path(entity)
        if not path.exists():
            return {"entity": entity, "available": False}
        stat = path.stat()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"entity": entity, "available": False, "error": "unreadable snapshot"}
        records = payload.get("records") if isinstance(payload, dict) else payload
        return {
            "entity": entity,
            "available": True,
            "records": len(records) if isinstance(records, list) else 0,
            "captured_at": payload.get("captured_at") if isinstance(payload, dict) else None,
            "source_url": payload.get("source_url") if isinstance(payload, dict) else None,
            "size_bytes": stat.st_size,
        }

    def describe(self) -> dict[str, Any]:
        entities = sorted(p.stem for p in self.dir.glob("*.json")) if self.dir.exists() else []
        return {
            "source": self.source,
            "mode": "read_only_browser_capture",
            "snapshots": entities,
            "writes": "never",
        }

    def auth_check(self) -> dict[str, Any]:
        has_any = bool(list(self.dir.glob("*.json"))) if self.dir.exists() else False
        return {
            "connected": has_any,
            "status": "SNAPSHOTS_PRESENT" if has_any else "NO_SNAPSHOTS",
            "source": self.source,
        }

    # ---- data ----------------------------------------------------------
    def list_records(
        self, entity: str, since: str | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        path = self.snapshot_path(entity)
        if not path.exists():
            raise BrowserSnapshotMissing(
                f"No captured snapshot for '{entity}'. Run the browser capture first."
            )
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = payload.get("records") if isinstance(payload, dict) else payload
        if not isinstance(records, list):
            records = []
        if since:
            records = [
                r for r in records
                if str(r.get("updated_at") or r.get("updatedAt") or "") >= since
            ]
        if limit is not None:
            records = records[:limit]
        return records
