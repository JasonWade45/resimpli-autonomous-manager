"""Shared sync and analysis infrastructure for management modules."""
from __future__ import annotations

import hashlib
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
    @staticmethod
    def fingerprint_rows(rows: list[dict[str, Any]]) -> str:
        """Stable content hash of a dataset, used to skip redundant writes/analysis.

        Volatile bookkeeping fields (synced_at, sync_source) are excluded so the
        hash reflects source data changes only.
        """
        canonical = []
        for row in rows:
            item = {
                key: value for key, value in row.items()
                if key not in {"synced_at", "sync_source", "created_at", "updated_at"}
            }
            canonical.append(item)
        blob = json.dumps(canonical, sort_keys=True, default=str, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def sync(self, since: str | None = None, force: bool = False) -> dict[str, Any]:
        started = now_iso()
        t0 = time.monotonic()
        fetched = written = 0
        status = "SUCCESS"
        error: str | None = None
        unchanged = False
        fingerprint: str | None = None
        try:
            records = self.client.list_records(self.entity, since=since)
            fetched = len(records)
            status_titles = _status_titles(self.rt)
            prepared: list[dict[str, Any]] = []
            for raw in records:
                if getattr(self.client, "source", "") == "resimpli_live":
                    from app.resimpli.live_mapper import map_live
                    raw = map_live(self.entity, raw, status_titles)
                row = normalize(self.entity, raw, self.client.source)
                if row is None:
                    error = "Skipped record without a stable external id"
                    self.log.warning(error)
                    continue
                prepared.append(row)

            fingerprint = self.fingerprint_rows(prepared)
            prior = self.db.fetchone(
                "SELECT fingerprint FROM sync_state WHERE entity=?", (self.entity,)
            )
            # Incremental skip is only safe for a full sync (no `since` filter).
            if prior and prior["fingerprint"] == fingerprint and not since and not force:
                unchanged = True
                self.log.info("Sync of %s unchanged (%d records), skipping writes", self.entity, fetched)
            else:
                for row in prepared:
                    self.db.upsert(self.table, "external_id", row)
                    written += 1
        except Exception as exc:
            status = "FAILED"
            error = f"{type(exc).__name__}: {exc}"
            self.log.exception("Sync of %s failed", self.entity)
        duration = int((time.monotonic() - t0) * 1000)

        if status == "SUCCESS":
            self.db.execute(
                """INSERT INTO sync_state
                   (entity, fingerprint, last_success_at, last_change_at,
                    unchanged_runs, last_fetched, last_written, updated_at)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(entity) DO UPDATE SET
                     fingerprint=excluded.fingerprint,
                     last_success_at=excluded.last_success_at,
                     last_change_at=CASE WHEN excluded.fingerprint != sync_state.fingerprint
                                         THEN excluded.last_change_at ELSE sync_state.last_change_at END,
                     unchanged_runs=CASE WHEN excluded.fingerprint = sync_state.fingerprint
                                         THEN sync_state.unchanged_runs+1 ELSE 0 END,
                     last_fetched=excluded.last_fetched,
                     last_written=excluded.last_written,
                     updated_at=excluded.updated_at""",
                (self.entity, fingerprint, now_iso(), None if unchanged else started,
                 0, fetched, written, now_iso()),
            )

        self.db.execute(
            """INSERT INTO sync_history
               (entity, operation, source, status, records_fetched, records_written,
                error_message, started_at, finished_at, duration_ms)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (self.entity, "sync", getattr(self.client, "source", "unknown"), status,
             fetched, written, error, started, now_iso(), duration),
        )
        event_message = (
            f"Sync {status}: {written}/{fetched} records"
            + (" (unchanged, skipped)" if unchanged else "")
        )
        self.db.execute(
            "INSERT INTO system_events(level, component, message, details_json) VALUES (?,?,?,?)",
            ("ERROR" if status == "FAILED" else "INFO", f"sync.{self.entity}",
             event_message, json.dumps({"error": error, "unchanged": unchanged})),
        )
        if status == "FAILED":
            from app.automation.alerts import AlertCenter
            AlertCenter(self.rt).sync_failed(self.entity, error or "unknown error")
        return {
            "entity": self.entity, "status": status, "fetched": fetched,
            "written": written, "error": error, "duration_ms": duration,
            "unchanged": unchanged, "fingerprint": fingerprint,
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
