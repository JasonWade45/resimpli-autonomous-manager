"""Ollama HTTP runtime client. Fully optional; no paid API is ever called."""
from __future__ import annotations

import time
from typing import Any

import httpx

from app.ai.config import AIConfig
from app.logging_config import get_logger

logger = get_logger("ai.ollama")


class OllamaClient:
    def __init__(self, config: AIConfig) -> None:
        self.config = config
        self._cached: tuple[float, bool, str] | None = None
        self._ttl = 60.0

    def check(self, force: bool = False) -> tuple[bool, str]:
        now = time.monotonic()
        if not force and self._cached and now - self._cached[0] < self._ttl:
            return self._cached[1], self._cached[2]
        if not self.config.enabled:
            result = (False, "Ollama disabled in configuration")
        else:
            try:
                with httpx.Client(timeout=2.0) as client:
                    response = client.get(f"{self.config.base_url}/api/tags")
                if response.status_code == 200:
                    result = (True, "")
                else:
                    result = (False, f"Ollama returned HTTP {response.status_code}")
            except Exception as exc:
                result = (False, f"Ollama unavailable: {type(exc).__name__}")
        self._cached = (now, result[0], result[1])
        return result

    def generate(self, prompt: str, system: str | None = None) -> str | None:
        ok, reason = self.check()
        if not ok:
            logger.info("Skipping AI generation: %s", reason)
            return None
        payload: dict[str, Any] = {
            "model": self.config.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2},
        }
        if system:
            payload["system"] = system
        try:
            with httpx.Client(timeout=self.config.timeout_seconds) as client:
                response = client.post(f"{self.config.base_url}/api/generate", json=payload)
                response.raise_for_status()
                return str(response.json().get("response", "")).strip() or None
        except Exception as exc:
            logger.warning("Ollama generation failed: %s", type(exc).__name__)
            return None
