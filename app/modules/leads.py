"""Lead synchronization, quality analysis, duplicate detection and follow-ups."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.ai.config import Finding
from app.modules.base import BaseModule, as_json, days_ago, parse_iso

CLOSED = {"CLOSED", "WON", "LOST", "DEAD"}


class LeadsModule(BaseModule):
    entity = "leads"
    table = "leads"
    category = "leads"

    def analyze(self) -> list[Finding]:
        rows = self.rows()
        findings: list[Finding] = []
        by_email: dict[str, list[str]] = defaultdict(list)
        by_phone: dict[str, list[str]] = defaultdict(list)

        for lead in rows:
            lid = lead["external_id"]
            name = lead["full_name"] or "Lead"
            missing = as_json(lead["missing_fields_json"], [])

            if missing:
                findings.append(self.fact(
                    self.category, "Lead has missing information",
                    f"{name} is missing: {', '.join(missing)}",
                    "lead", lid, fields=missing,
                ))
                findings.append(self.recommendation(
                    self.category, "Request missing contact details",
                    f"Ask {name} for the missing fields before outreach continues.",
                    "lead", lid, confidence=0.75, fields=missing,
                ))

            email = (lead["email"] or "").strip().lower()
            phone = "".join(c for c in (lead["phone"] or "") if c.isdigit())
            if email:
                by_email[email].append(lid)
            if phone:
                by_phone[phone].append(lid)

            stale = days_ago(lead["last_activity_at"])
            status = (lead["status"] or "").upper()
            if status == "DEAD" and stale is not None and stale < 7:
                findings.append(self.fact(
                    self.category, "Possible incorrect lead status",
                    f"{name} is marked DEAD but had activity {stale:.1f} days ago.",
                    "lead", lid, status=status,
                ))
            if status == "NEW" and stale is not None and stale > 60:
                findings.append(self.fact(
                    self.category, "Stale lead still marked NEW",
                    f"{name} has had no activity for {stale:.1f} days.",
                    "lead", lid, status=status,
                ))

            due = parse_iso(lead["next_follow_up_at"])
            if due and due <= datetime.now(timezone.utc) and status not in CLOSED:
                findings.append(self.fact(
                    self.category, "Follow-up is overdue",
                    f"{name} had a follow-up scheduled for {lead['next_follow_up_at']}.",
                    "lead", lid, due=lead["next_follow_up_at"],
                ))
                draft = (
                    f"Hi {name.split()[0]},\n\nI wanted to follow up on our conversation "
                    f"and see if you are still interested in the property. "
                    f"Let me know if you would like me to send new options.\n\nThanks."
                )
                findings.append(self.recommendation(
                    self.category, "Suggested follow-up response",
                    f"Review and send a check-in to {name}. No message is sent automatically.",
                    "lead", lid, confidence=0.7, draft=draft,
                ))
            elif not due and status not in CLOSED:
                findings.append(self.fact(
                    self.category, "No follow-up scheduled",
                    f"{name} has no next follow-up date set.", "lead", lid,
                ))

            if stale is not None and stale > 45 and status not in CLOSED:
                findings.append(self.recommendation(
                    self.category, "Review lead for nurture or closure",
                    f"{name} has been inactive for {stale:.1f} days.",
                    "lead", lid, confidence=0.65,
                ))

            score = self._quality_score(lead)
            self.db.execute("UPDATE leads SET quality_score=? WHERE id=?", (score, lead["id"]))

        for field_name, groups in (("email", by_email), ("phone", by_phone)):
            for value, ids in groups.items():
                if len(ids) > 1:
                    findings.append(self.fact(
                        self.category, f"Duplicate leads by {field_name}",
                        f"{len(ids)} records share {field_name} '{value}'.",
                        "lead", None, ids=ids, field=field_name, value=value,
                    ))

        self.replace_findings(findings)
        return findings

    @staticmethod
    def _quality_score(lead: dict[str, Any]) -> float:
        score = 0.0
        score += 20 if lead["email"] else 0
        score += 15 if lead["phone"] else 0
        score += 10 if lead["city"] else 0
        score += 10 if lead["state"] else 0
        score += 10 if lead["next_follow_up_at"] else 0
        stale = days_ago(lead["last_activity_at"])
        score += 20 if stale is not None and stale <= 7 else (10 if stale is not None and stale <= 30 else 0)
        score += 15 if (lead["status"] or "").upper() not in CLOSED else 0
        return min(100.0, score)

    def summary(self) -> dict[str, Any]:
        rows = self.rows()
        return {
            "total": len(rows),
            "by_status": self._count_by(rows, "status"),
            "overdue_followups": sum(
                1 for r in rows
                if parse_iso(r["next_follow_up_at"])
                and parse_iso(r["next_follow_up_at"]) <= datetime.now(timezone.utc)
                and (r["status"] or "").upper() not in CLOSED
            ),
            "missing_contact": sum(
                1 for r in rows if "email" in as_json(r["missing_fields_json"], [])
                or "phone" in as_json(r["missing_fields_json"], [])
            ),
            "average_quality": round(
                sum(r["quality_score"] or 0 for r in rows) / len(rows), 1
            ) if rows else 0,
        }

    @staticmethod
    def _count_by(rows: list[dict[str, Any]], field: str) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for row in rows:
            counts[str(row[field] or "UNKNOWN")] += 1
        return dict(counts)
