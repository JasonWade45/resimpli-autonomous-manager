"""Capture profile: which UI pages to open and how to read their JSON payloads.

Nothing in this file guesses REsimpli endpoints. A profile is produced either by
`discover()` (observation of what the UI actually fetches) or written by an
operator from that observation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class EntityCapture:
    entity: str
    url_pattern: str
    records_path: str | None = None
    field_map: dict[str, str] = field(default_factory=dict)


@dataclass
class CaptureProfile:
    path: Path
    base_url: str = ""
    login_url: str = ""
    start_urls: list[str] = field(default_factory=list)
    allowed_post_patterns: list[str] = field(default_factory=list)
    entities: dict[str, EntityCapture] = field(default_factory=dict)
    login_email_selector: str = ""
    login_password_selector: str = ""
    login_submit_selector: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.entities and self.start_urls)

    @classmethod
    def load(cls, path: Path) -> "CaptureProfile":
        profile = cls(path=Path(path))
        if not Path(path).exists():
            return profile
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            return profile
        profile.base_url = str(raw.get("base_url") or "")
        profile.login_url = str(raw.get("login_url") or "")
        profile.start_urls = [str(u) for u in (raw.get("start_urls") or []) if u]
        profile.allowed_post_patterns = [
            str(p) for p in (raw.get("allowed_post_patterns") or []) if p
        ]
        login = raw.get("login") or {}
        if isinstance(login, dict):
            profile.login_email_selector = str(login.get("email_selector") or "")
            profile.login_password_selector = str(login.get("password_selector") or "")
            profile.login_submit_selector = str(login.get("submit_selector") or "")
        for name, cfg in (raw.get("entities") or {}).items():
            if not isinstance(cfg, dict):
                continue
            url_pattern = cfg.get("url_pattern")
            if not url_pattern:
                continue
            profile.entities[str(name)] = EntityCapture(
                entity=str(name),
                url_pattern=str(url_pattern),
                records_path=cfg.get("records_path"),
                field_map={
                    str(k): str(v) for k, v in (cfg.get("field_map") or {}).items()
                },
            )
        return profile

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "configured": self.configured,
            "base_url": self.base_url,
            "start_urls": self.start_urls,
            "entities": {
                name: {
                    "url_pattern": spec.url_pattern,
                    "records_path": spec.records_path,
                    "field_map": spec.field_map,
                }
                for name, spec in self.entities.items()
            },
        }


def extract_records(payload: Any, records_path: str | None) -> list[dict[str, Any]]:
    """Pull a list of records out of a JSON payload using a dotted path."""
    node = payload
    if records_path:
        for part in str(records_path).split("."):
            if not part:
                continue
            if isinstance(node, dict):
                node = node.get(part)
            elif isinstance(node, list) and part.isdigit():
                index = int(part)
                node = node[index] if index < len(node) else None
            else:
                return []
            if node is None:
                return []
    if isinstance(node, dict):
        node = [node]
    if not isinstance(node, list):
        return []
    return [item for item in node if isinstance(item, dict)]


def apply_field_map(records: list[dict[str, Any]], field_map: dict[str, str]) -> list[dict[str, Any]]:
    """Rename UI payload keys to the canonical normalizer field names."""
    if not field_map:
        return records
    mapped: list[dict[str, Any]] = []
    for record in records:
        item = dict(record)
        for canonical, source in field_map.items():
            if source in record and canonical not in item:
                item[canonical] = record[source]
        mapped.append(item)
    return mapped
