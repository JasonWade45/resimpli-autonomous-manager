"""Campaign inspection, delivery issue detection and DNC review.

This module never sends messages. Sending requires explicit level-3 approval
and a verified write endpoint, neither of which exists by default.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.ai.config import Finding
from app.logging_config import get_logger
from app.modules.base import BaseModule, as_json
from app.resimpli.registry import EndpointNotVerified, build_registry


class MarketingModule(BaseModule):
    entity = "marketing_campaigns"
    table = "marketing_campaigns"
    category = "marketing"

    def __init__(self, runtime) -> None:
        super().__init__(runtime)
        self.audit = runtime.audit
        self.log = get_logger("modules.marketing")

    def analyze(self) -> list[Finding]:
        campaigns = self.rows()
        findings: list[Finding] = []
        templates: dict[str, list[str]] = defaultdict(list)

        for campaign in campaigns:
            cid = campaign["external_id"]
            name = campaign["name"] or cid
            sent = campaign["sent_count"] or 0
            failed = campaign["failed_count"] or 0
            if sent and failed / sent > 0.1:
                findings.append(self.fact(
                    self.category, "Campaign delivery issue",
                    f"{name} has a {100 * failed / sent:.1f}% failure rate ({failed}/{sent}).",
                    "campaign", cid, sent=sent, failed=failed,
                ))
            if not campaign["dnc_protection"]:
                findings.append(self.fact(
                    self.category, "DNC protection not enabled",
                    f"{name} does not have DNC protection enabled.", "campaign", cid,
                ))
                findings.append(self.recommendation(
                    self.category, "Enable DNC protection before any outreach",
                    f"Review {name} and enable DNC checks. No campaign is activated automatically.",
                    "campaign", cid, confidence=0.9,
                ))

            workflow = as_json(campaign["workflow_json"], {}) or {}
            for step in workflow.get("steps", []) if isinstance(workflow, dict) else []:
                if isinstance(step, dict) and step.get("template"):
                    templates[str(step["template"])].append(cid)
            if campaign["status"] == "ACTIVE" and not sent:
                findings.append(self.fact(
                    self.category, "Active campaign has no delivery data",
                    f"{name} is active but reports no sends.", "campaign", cid,
                ))

        for template, ids in templates.items():
            if len(set(ids)) > 1:
                findings.append(self.fact(
                    self.category, "Potential duplicate outreach",
                    f"Template '{template}' appears in {len(set(ids))} campaigns.",
                    "campaign", None, template=template, ids=sorted(set(ids)),
                ))

        total_sent = sum(c["sent_count"] or 0 for c in campaigns)
        total_delivered = sum(c["delivered_count"] or 0 for c in campaigns)
        findings.append(self.fact(
            self.category, "Campaign performance summary",
            f"Across {len(campaigns)} campaign(s): {total_sent} sent, {total_delivered} delivered.",
            "campaign", None, sent=total_sent, delivered=total_delivered,
        ))
        self.replace_findings(findings)
        return findings

    def summary(self) -> dict[str, Any]:
        rows = self.rows()
        return {
            "total": len(rows),
            "active": sum(1 for r in rows if r["status"] == "ACTIVE"),
            "without_dnc": sum(1 for r in rows if not r["dnc_protection"]),
            "sent": sum(r["sent_count"] or 0 for r in rows),
            "delivered": sum(r["delivered_count"] or 0 for r in rows),
            "failed": sum(r["failed_count"] or 0 for r in rows),
        }

    def send_message(self, payload: dict[str, Any], approval_id: int | None = None,
                     actor: str = "operator") -> dict[str, Any]:
        """Explicitly gated. Never called by any autonomous path."""
        try:
            self.rt.guard.require(
                3, action="message.send", approval_id=approval_id,
                resource_type="message", resource_id=None,
            )
        except Exception as exc:
            self.audit.log(actor=actor, action="message.send.denied", result="denied",
                           details={"reason": str(exc)})
            return {"sent": False, "reason": str(exc)}
        try:
            build_registry(self.rt.settings).get("message_send")
        except EndpointNotVerified as exc:
            self.audit.log(actor=actor, action="message.send.blocked", result="blocked",
                           details={"reason": str(exc)})
            return {"sent": False, "reason": str(exc)}
        return {"sent": False, "reason": "Sending disabled in initial development"}
