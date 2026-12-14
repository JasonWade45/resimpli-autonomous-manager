"""Local AI configuration and the fact/recommendation separation contract."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from app.config import Settings


@dataclass(frozen=True)
class AIConfig:
    enabled: bool = True
    base_url: str = "http://127.0.0.1:11434"
    model: str = "llama3.2"
    timeout_seconds: int = 60

    @classmethod
    def from_settings(cls, settings: Settings) -> "AIConfig":
        return cls(
            enabled=settings.ollama_enabled,
            base_url=settings.ollama_base_url.rstrip("/"),
            model=settings.ollama_model,
            timeout_seconds=settings.ollama_timeout_seconds,
        )


@dataclass
class Finding:
    """A verified fact or an AI-generated recommendation — never mixed."""

    kind: Literal["fact", "recommendation"]
    category: str
    title: str
    detail: str
    entity_type: str | None = None
    entity_id: str | None = None
    confidence: float | None = None
    source: str = "deterministic"  # deterministic | ollama
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "category": self.category,
            "title": self.title,
            "detail": self.detail,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "confidence": self.confidence,
            "source": self.source,
            "payload": self.payload,
        }

    def to_row(self) -> dict[str, Any]:
        import json

        return {
            "kind": self.kind,
            "category": self.category,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "title": self.title,
            "detail": self.detail,
            "confidence": self.confidence,
            "source": self.source,
            "payload_json": json.dumps(self.payload, default=str),
        }
