"""Automation discovery, analysis, proposals and approval-gated execution.

No real automation is activated, deactivated, modified or published without an
explicit level-3 approval AND a verified write endpoint.
"""
from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from app.ai.config import Finding
from app.logging_config import get_logger
from app.modules.base import BaseModule, as_json, days_ago
from app.resimpli.registry import EndpointNotVerified, build_registry

PROPOSAL_CATEGORY = "automation_proposals"


class AutomationsModule(BaseModule):
    entity = "automations"
    table = "automations"
    category = "automations"

    def __init__(self, runtime) -> None:
        super().__init__(runtime)
        self.audit = runtime.audit
        self.log = get_logger("modules.automations")

    # ---- analysis ------------------------------------------------------
    def analyze(self) -> list[Finding]:
        rows = self.rows()
        findings: list[Finding] = []
        signatures: dict[str, list[str]] = defaultdict(list)
        names: dict[str, list[str]] = defaultdict(list)
        by_trigger: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for row in rows:
            aid = row["external_id"]
            name = row["name"] or aid
            active = bool(row["is_active"])
            trigger = as_json(row["trigger_json"], {})
            actions = as_json(row["actions_json"], [])
            conditions = as_json(row["conditions_json"], [])

            signature = json.dumps(
                {"trigger": trigger, "actions": actions, "conditions": conditions},
                sort_keys=True, default=str,
            )
            signatures[signature].append(aid)
            names[name.strip().lower()].append(aid)
            if trigger:
                by_trigger[json.dumps(trigger, sort_keys=True, default=str)].append(row)

            if not active:
                findings.append(self.fact(
                    self.category, "Automation is inactive",
                    f"{name} is currently inactive.", "automation", aid,
                    status=row["status"],
                ))

            message_actions = [
                a for a in actions if str(a.get("type", "")).startswith("send_")
                if isinstance(a, dict)
            ]
            if active and message_actions and (not conditions or "schedule" in trigger):
                findings.append(self.fact(
                    self.category, "Automation may send unwanted messages",
                    f"{name} sends messages with no conditions or on a schedule. Review before any activation.",
                    "automation", aid, actions=message_actions,
                    trigger=trigger, conditions=conditions,
                ))
                findings.append(self.recommendation(
                    self.category, "Review message automation",
                    f"Add explicit conditions and DNC checks to {name}, or pause it. No change is applied automatically.",
                    "automation", aid, confidence=0.8,
                ))

            if active:
                stale = days_ago(row["last_run_at"])
                if row["last_run_at"] is None or (stale is not None and stale > 30) or row["run_count"] == 0:
                    findings.append(self.fact(
                        self.category, "Active automation appears stale",
                        f"{name} is active but has run {row['run_count']} time(s); last run: {row['last_run_at'] or 'never'}.",
                        "automation", aid,
                    ))

        for ids in signatures.values():
            if len(ids) > 1:
                findings.append(self.fact(
                    self.category, "Duplicate automation configuration",
                    f"{len(ids)} automations share identical trigger, actions and conditions.",
                    "automation", None, ids=ids,
                ))
        for ids in names.values():
            if len(ids) > 1:
                findings.append(self.fact(
                    self.category, "Duplicate automation name",
                    f"{len(ids)} automations share the same name.", "automation", None, ids=ids,
                ))

        for group in by_trigger.values():
            active = [r for r in group if r["is_active"]]
            if len(active) > 1:
                action_sets = {
                    json.dumps(as_json(r["actions_json"], []), sort_keys=True, default=str)
                    for r in active
                }
                if len(action_sets) > 1:
                    findings.append(self.fact(
                        self.category, "Conflicting automation workflows",
                        f"{len(active)} active automations share a trigger but perform different actions.",
                        "automation", None,
                        ids=[r["external_id"] for r in active],
                    ))

        self.replace_findings(findings)
        return findings

    def summary(self) -> dict[str, Any]:
        rows = self.rows()
        return {
            "total": len(rows),
            "active": sum(1 for r in rows if r["is_active"]),
            "inactive": sum(1 for r in rows if not r["is_active"]),
            "message_sending": sum(
                1 for r in rows
                if any(str(a.get("type", "")).startswith("send_") for a in as_json(r["actions_json"], []) if isinstance(a, dict))
            ),
            "proposals": len(self.list_proposals()),
        }

    # ---- proposals (never applied automatically) -----------------------
    @staticmethod
    def validate_proposal(config: dict[str, Any]) -> tuple[bool, list[str]]:
        errors: list[str] = []
        if not config.get("name"):
            errors.append("name is required")
        if not isinstance(config.get("trigger"), dict) or not config["trigger"]:
            errors.append("trigger must be a non-empty object")
        actions = config.get("actions")
        if not isinstance(actions, list) or not actions:
            errors.append("actions must be a non-empty list")
        if not isinstance(config.get("conditions", []), list):
            errors.append("conditions must be a list")
        if config.get("channel") not in (None, "sms", "email", "task"):
            errors.append("channel must be sms, email, task or omitted")
        return not errors, errors

    def propose(self, config: dict[str, Any], requested_by: str = "operator") -> dict[str, Any]:
        ok, errors = self.validate_proposal(config)
        payload = {"proposed_config": config, "validation": {"valid": ok, "errors": errors}, "test": None}
        self.db.execute(
            """INSERT INTO ai_recommendations
               (kind, category, title, detail, confidence, source, payload_json, status)
               VALUES (?,?,?,?,?,?,?,?)""",
            ("recommendation", PROPOSAL_CATEGORY, f"Proposed automation: {config.get('name', 'unnamed')}",
             "Draft configuration — not active, not published.", 0.0, "proposal",
             json.dumps(payload, default=str), "proposed"),
        )
        row = self.db.fetchone("SELECT * FROM ai_recommendations ORDER BY id DESC LIMIT 1")
        self.audit.log(actor=requested_by, action="automation.proposed",
                       resource_type="automation_proposal", resource_id=str(row["id"]),
                       permission_level=self.rt.guard.level.value, after=payload)
        return self._proposal_dict(row)

    def list_proposals(self) -> list[dict[str, Any]]:
        rows = self.db.fetchall(
            "SELECT * FROM ai_recommendations WHERE category=? ORDER BY id DESC",
            (PROPOSAL_CATEGORY,),
        )
        return [self._proposal_dict(r) for r in rows]

    @staticmethod
    def _proposal_dict(row: dict[str, Any]) -> dict[str, Any]:
        payload = as_json(row["payload_json"], {})
        return {
            "id": row["id"], "status": row["status"], "title": row["title"],
            "config": payload.get("proposed_config"),
            "validation": payload.get("validation"),
            "test": payload.get("test"),
        }

    def test_proposal(self, proposal_id: int) -> dict[str, Any]:
        """Dry-run against local test records. Sends nothing; changes nothing live."""
        row = self.db.fetchone(
            "SELECT * FROM ai_recommendations WHERE id=? AND category=?",
            (proposal_id, PROPOSAL_CATEGORY),
        )
        if not row:
            raise ValueError("Proposal not found")
        payload = as_json(row["payload_json"], {})
        config = payload.get("proposed_config") or {}
        ok, errors = self.validate_proposal(config)
        trigger = config.get("trigger") or {}
        leads = self.db.fetchall("SELECT * FROM leads")
        if trigger.get("event") == "lead_status_changed" and trigger.get("status"):
            matched = [l for l in leads if (l["status"] or "").upper() == str(trigger["status"]).upper()]
        else:
            matched = leads
        message_actions = [
            a for a in config.get("actions", [])
            if isinstance(a, dict) and str(a.get("type", "")).startswith("send_")
        ]
        result = {
            "valid": ok, "errors": errors, "dry_run": True,
            "sample_leads": len(matched),
            "would_generate_messages": len(message_actions) * len(matched) if ok else 0,
            "messages_sent": 0,
            "live_automation_changed": False,
            "note": "Simulation against isolated local records only.",
        }
        payload["test"] = result
        status = "tested" if ok else "invalid"
        self.db.execute(
            "UPDATE ai_recommendations SET payload_json=?, status=? WHERE id=?",
            (json.dumps(payload, default=str), status, proposal_id),
        )
        return result

    # ---- execution gate ------------------------------------------------
    def apply_proposal(self, proposal_id: int, approval_id: int | None = None,
                       actor: str = "operator") -> dict[str, Any]:
        """Attempt to publish a tested proposal. Blocked unless fully approved."""
        proposal = next((p for p in self.list_proposals() if p["id"] == proposal_id), None)
        if not proposal:
            raise ValueError("Proposal not found")
        if proposal["status"] != "tested" or not (proposal.get("test") or {}).get("valid"):
            return {"applied": False, "reason": "Proposal must pass validation and testing first"}
        try:
            self.rt.guard.require(
                3, action="automation.publish", approval_id=approval_id,
                resource_type="automation_proposal", resource_id=str(proposal_id),
            )
        except Exception as exc:
            self.audit.log(actor=actor, action="automation.publish.denied",
                           resource_type="automation_proposal", resource_id=str(proposal_id),
                           result="denied", details={"reason": str(exc)})
            return {"applied": False, "reason": str(exc)}

        # A verified write endpoint must exist. None is provided by default.
        try:
            spec = build_registry(self.rt.settings).get("automation_write")
        except EndpointNotVerified as exc:
            self.audit.log(actor=actor, action="automation.publish.blocked",
                           resource_type="automation_proposal", resource_id=str(proposal_id),
                           result="blocked", details={"reason": str(exc)})
            return {"applied": False, "reason": str(exc)}

        # Kept explicit: no real automation is changed in initial development.
        return {"applied": False, "reason": "Write operations disabled in initial development"}
