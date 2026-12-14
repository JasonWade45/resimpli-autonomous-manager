"""Verified endpoint registry. Unverified endpoints are never called."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.config import Settings


class EndpointNotVerified(Exception):
    """Raised when a request targets an endpoint that has not been verified."""


@dataclass(frozen=True)
class EndpointSpec:
    name: str
    method: str
    path: str | None
    verified: bool
    notes: str = ""
    records_key: str | None = None
    pagination: dict[str, Any] | None = None

    @property
    def callable(self) -> bool:
        return bool(self.verified and self.path)


class EndpointRegistry:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._specs: dict[str, EndpointSpec] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        raw = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            return
        for name, cfg in raw.items():
            if not isinstance(cfg, dict):
                continue
            self._specs[name] = EndpointSpec(
                name=name,
                method=str(cfg.get("method") or "GET").upper(),
                path=cfg.get("path"),
                verified=bool(cfg.get("verified", False)),
                notes=str(cfg.get("notes") or ""),
                records_key=cfg.get("records_key"),
                pagination=cfg.get("pagination"),
            )

    def get(self, name: str) -> EndpointSpec:
        spec = self._specs.get(name)
        if spec is None:
            raise EndpointNotVerified(f"Endpoint '{name}' is not present in the registry")
        if not spec.callable:
            raise EndpointNotVerified(
                f"Endpoint '{name}' is UNVERIFIED. {spec.notes} "
                "Refusing to call an assumed endpoint."
            )
        return spec

    def status(self) -> dict[str, dict[str, Any]]:
        return {
            name: {
                "verified": spec.verified,
                "callable": spec.callable,
                "notes": spec.notes,
            }
            for name, spec in self._specs.items()
        }


def build_registry(settings: Settings) -> EndpointRegistry:
    packaged_template = Path(__file__).resolve().parents[2] / "config" / "resimpli_endpoints.example.yaml"
    candidates = [
        settings.root_dir / "config" / "resimpli_endpoints.yaml",
        settings.root_dir / "config" / "resimpli_endpoints.example.yaml",
        packaged_template,
    ]
    for candidate in candidates:
        if candidate.exists():
            return EndpointRegistry(candidate)
    return EndpointRegistry(packaged_template)
