"""Phase 5 AI engine tests: graceful degradation and fact separation."""
from __future__ import annotations

import pytest

from app.ai.config import Finding
from app.ai.engine import AIEngine, sanitize
from app.ai.ollama import OllamaClient
from app.config import Settings
from app.modules.leads import LeadsModule
from app.runtime import Runtime


@pytest.fixture
def runtime(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True, ollama_enabled=True))
    rt.initialize()
    leads = LeadsModule(rt)
    leads.sync()
    leads.analyze()
    yield rt
    rt.shutdown()


def test_graceful_degradation_without_ollama(runtime):
    engine = AIEngine(runtime)
    status = engine.status()
    assert status["deterministic_fallback_active"] is True
    assert status["available"] is False
    assert engine.enhance([]) == []
    answer = engine.answer("What needs attention?")
    assert answer["source"] == "deterministic"
    assert engine.summarize({"summaries": {}}).startswith("Deterministic")


def test_ai_recommendations_are_labelled_and_persisted(runtime, monkeypatch):
    monkeypatch.setattr(OllamaClient, "check", lambda self, force=False: (True, ""))
    monkeypatch.setattr(
        OllamaClient, "generate",
        lambda self, prompt, system=None: "Confirm the lead's consent before any outreach.",
    )
    engine = AIEngine(runtime)
    source = [
        Finding(kind="fact", category="leads", title="verified fact", detail="real data"),
        Finding(kind="recommendation", category="leads", title="draft", detail="do something",
                entity_type="lead", entity_id="L-1"),
    ]
    enhanced = engine.refresh_enhancements(source)
    assert len(enhanced) == 1
    assert enhanced[0].kind == "recommendation"
    assert enhanced[0].source == "ollama"
    row = runtime.db.fetchone("SELECT * FROM ai_recommendations WHERE source='ollama'")
    assert row["category"] == "ai_enhanced"
    assert engine.answer("help")["source"] == "ollama"


def test_sanitize_removes_personal_and_secret_data():
    text = "Contact a.b@example.com at +15551234567 token=abc123 password: hunter2"
    cleaned = sanitize(text)
    assert "a.b@example.com" not in cleaned
    assert "15551234567" not in cleaned
    assert "hunter2" not in cleaned
    assert "[email]" in cleaned
