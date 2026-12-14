"""AI analysis engine with strict fact/recommendation separation.

Deterministic analysis always works. Ollama only *adds* clearly labelled
recommendations and never replaces verified facts.
"""
from __future__ import annotations

import re
from typing import Any

from app.ai.config import Finding
from app.ai.ollama import OllamaClient
from app.logging_config import get_logger

logger = get_logger("ai.engine")

_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\-\s()]{7,}\d(?!\w)")
_SECRET = re.compile(r"(?i)(api[_-]?key|token|password|secret)\s*[:=]\s*\S+")

SYSTEM_PROMPT = (
    "You are an assistant for a locally hosted real-estate CRM manager. "
    "Only use the provided local findings. Never invent data, never claim an action was performed, "
    "and never request credentials. Return a concise, actionable answer."
)


def sanitize(text: str) -> str:
    text = _EMAIL.sub("[email]", text)
    text = _PHONE.sub("[phone]", text)
    return _SECRET.sub(r"\1=[redacted]", text)


class AIEngine:
    def __init__(self, runtime) -> None:
        self.rt = runtime
        self.db = runtime.db
        self.client = OllamaClient(runtime.ai_config)

    def status(self) -> dict[str, Any]:
        available, reason = self.client.check(force=True)
        return {
            "available": available,
            "model": self.rt.ai_config.model if available else None,
            "reason": reason,
            "deterministic_fallback_active": not available,
        }

    def _local_context(self, limit: int = 12) -> str:
        counts = {}
        for table in ("leads", "buyers", "transactions", "automations", "marketing_campaigns", "financial_records"):
            row = self.db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")
            counts[table] = row["n"] if row else 0
        facts = self.db.fetchall(
            "SELECT title, detail FROM ai_recommendations WHERE kind='fact' ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        lines = [f"Local record counts: {counts}"]
        lines.extend(f"- {r['title']}: {r['detail']}" for r in facts)
        return sanitize("\n".join(lines))

    # ---- enhancement ---------------------------------------------------
    def enhance(self, findings: list[Finding]) -> list[Finding]:
        """Add AI-generated recommendations. Never rewrites verified facts."""
        ok, _ = self.client.check()
        if not ok:
            return []
        enhanced: list[Finding] = []
        for finding in findings:
            if finding.kind != "recommendation":
                continue
            prompt = (
                f"Verified local finding: {sanitize(finding.title)} - {sanitize(finding.detail)}\n"
                "Give one concise, safe next action. Do not claim any action was performed."
            )
            text = self.client.generate(prompt, system=SYSTEM_PROMPT)
            if text:
                enhanced.append(Finding(
                    kind="recommendation",
                    category="ai_enhanced",
                    title=f"AI suggestion for {finding.entity_id or finding.category}",
                    detail=sanitize(text),
                    entity_type=finding.entity_type,
                    entity_id=finding.entity_id,
                    confidence=0.5,
                    source="ollama",
                    payload={"based_on": finding.title},
                ))
        return enhanced

    def refresh_enhancements(self, findings: list[Finding]) -> list[Finding]:
        enhanced = self.enhance(findings)
        self.db.execute("DELETE FROM ai_recommendations WHERE category='ai_enhanced'")
        for finding in enhanced:
            row = finding.to_row()
            self.db.execute(
                """INSERT INTO ai_recommendations
                   (kind, category, entity_type, entity_id, title, detail, confidence,
                    source, payload_json, status)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (row["kind"], row["category"], row["entity_type"], row["entity_id"],
                 row["title"], row["detail"], row["confidence"], row["source"],
                 row["payload_json"], "new"),
            )
        return enhanced

    # ---- assistant -----------------------------------------------------
    def answer(self, question: str) -> dict[str, Any]:
        clean_question = sanitize(str(question))[:1000]
        ok, reason = self.client.check()
        if ok:
            prompt = f"Local context:\n{self._local_context()}\n\nQuestion: {clean_question}"
            text = self.client.generate(prompt, system=SYSTEM_PROMPT)
            if text:
                return {"source": "ollama", "label": "AI-generated — verify against source data", "answer": text}
        facts = self.db.fetchall(
            "SELECT title, detail FROM ai_recommendations WHERE kind='fact' ORDER BY id DESC LIMIT 8"
        )
        lines = [f"Deterministic local analysis (Ollama unavailable: {reason or 'not running'})."]
        if facts:
            lines.append("Recent verified findings from local data:")
            lines.extend(f"- {f['title']}: {f['detail']}" for f in facts)
        else:
            lines.append("No synchronized findings yet. Run a sync and analysis first.")
        return {"source": "deterministic", "label": "Verified local analysis", "answer": "\n".join(lines)}

    def summarize(self, report: dict[str, Any]) -> str:
        ok, _ = self.client.check()
        if ok:
            text = self.client.generate(
                f"Summarize this local report in three bullets:\n{sanitize(str(report.get('summaries'))[:3000])}",
                system=SYSTEM_PROMPT,
            )
            if text:
                return text
        summaries = report.get("summaries", {})
        parts = [f"{name}: {data.get('total', 'n/a')} records" for name, data in summaries.items()]
        return "Deterministic summary — " + "; ".join(parts)
