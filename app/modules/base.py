"""Shared sync and analysis infrastructure for management modules."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Iterable

from app.ai.config import Finding
from app.logging_config import get_logger
from app.resimpli.normalizer import normalize

_STATUS_CACHE: dict[str, dict[str, str]] = {}


def _status_titles(runtime) -> dict[str, str]:
    """Map status ObjectIds -> titles from the verified pipelines endpoint."""
    source = getattr(runtime.client, "source", "")
    if source != "resimpli_live":
        return {}
    if "leads" in _STATUS_CACHE:
        return _STATUS_CACHE["leads"]
    titles: dict[str, str] = {}
    try:
        for pipeline in runtime.client.list_records("pipelines"):
            for status in pipeline.get("mainStatusList", []) or []:
                if isinstance(status, dict) and status.get("_id"):
                    titles[str(status["_id"])] = str(status.get("title", ""))
    except Exception:
        titles = {}
    _STATUS_CACHE["leads"] = titles
    return titles


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def days_ago(value: str | None) -> float | None:
    parsed = parse_iso(value)
    if parsed is None:
        return None
    return (datetime.now(timezone.utc) - parsed).total_seconds() / 86400.0


def as_json(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return fallback


class BaseModule:
    entity: str = ""
    table: str = ""
    category: str = ""

    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.db = runtime.db
        self.client = runtime.client
        self.log = get_logger(f"modules.{self.entity or 'base'}")

    # ---- synchronization (Level 1: local copy only) --------------------
    def sync(self, since: str | None = None) -> dict[str, Any]:
        started = now_iso()
        t0 = time.monotonic()
        fetched = written = 0
        status = "SUCCESS"
        error: str | None = None
        try:
            records = self.client.list_records(self.entity, since=since)
            fetched = len(records)
            status_titles = _status_titles(self.rt)
            for raw in records:
                if getattr(self.client, "source", "") == "resimpli_live":
                    from app.resimpli.live_mapper import map_live
                    raw = map_live(self.entity, raw, status_titles)
                row = normalize(self.entity, raw, self.client.source)
                if row is None:
                    error = "Skipped record without a stable external id"
                    self.log.warning(error)
                    continue
                self.db.upsert(self.table, "external_id", row)
                written += 1
        except Exception as exc:
            status = "FAILED"
            error = f"{type(exc).__name__}: {exc}"
            self.log.exception("Sync of %s failed", self.entity)
        duration = int((time.monotonic() - t0) * 1000)
        self.db.execute(
            """INSERT INTO sync_history
               (entity, operation, source, status, records_fetched, records_written,
                error_message, started_at, finished_at, duration_ms)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (self.entity, "sync", getattr(self.client, "source", "unknown"), status,
             fetched, written, error, started, now_iso(), duration),
        )
        self.db.execute(
            "INSERT INTO system_events(level, component, message, details_json) VALUES (?,?,?,?)",
            ("ERROR" if status == "FAILED" else "INFO", f"sync.{self.entity}",
             f"Sync {status}: {written}/{fetched} records", json.dumps({"error": error})),
        )
        return {
            "entity": self.entity, "status": status, "fetched": fetched,
            "written": written, "error": error, "duration_ms": duration,
        }

    # ---- reads ---------------------------------------------------------
    def rows(self, where: str = "", params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        clause = f"WHERE {where}" if where else ""
        return self.db.fetchall(
            f"SELECT * FROM {self.table} {clause} ORDER BY id", tuple(params)
        )

    # ---- findings ------------------------------------------------------
    def persist(self, findings: list[Finding]) -> None:
        for finding in findings:
            row = finding.to_row()
            self.db.execute(
                """INSERT INTO ai_recommendations
                   (kind, category, entity_type, entity_id, title, detail,
                    confidence, source, payload_json, status)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (row["kind"], row["category"], row["entity_type"], row["entity_id"],
                 row["title"], row["detail"], row["confidence"], row["source"],
                 row["payload_json"], "new"),
            )

    def replace_findings(self, findings: list[Finding]) -> None:
        """Keep one current analysis snapshot per category."""
        self.db.execute(
            "DELETE FROM ai_recommendations WHERE category=?", (self.category,)
        )
        self.persist(findings)

    @staticmethod
    def fact(category: str, title: str, detail: str, entity_type: str,
             entity_id: str | None = None, **payload: Any) -> Finding:
        return Finding(
            kind="fact", category=category, title=title, detail=detail,
            entity_type=entity_type, entity_id=entity_id,
            confidence=1.0, source="deterministic", payload=payload,
        )

    @staticmethod
    def recommendation(category: str, title: str, detail: str, entity_type: str,
                       entity_id: str | None = None, confidence: float = 0.8,
                       **payload: Any) -> Finding:
        return Finding(
            kind="recommendation", category=category, title=title, detail=detail,
            entity_type=entity_type, entity_id=entity_id,
            confidence=confidence, source="deterministic", payload=payload,
        )
