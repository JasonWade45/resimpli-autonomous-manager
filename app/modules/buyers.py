"""Buyer synchronization, activity tracking and property matching."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.ai.config import Finding
from app.modules.base import BaseModule, as_json, days_ago


class BuyersModule(BaseModule):
    entity = "buyers"
    table = "buyers"
    category = "buyers"

    def analyze(self) -> list[Finding]:
        buyers = self.rows()
        findings: list[Finding] = []

        for buyer in buyers:
            bid = buyer["external_id"]
            name = buyer["name"] or "Buyer"
            stale = days_ago(buyer["last_activity_at"])
            status = (buyer["status"] or "").upper()

            if not buyer["email"]:
                findings.append(self.fact(
                    self.category, "Buyer missing email",
                    f"{name} has no email address on record.", "buyer", bid,
                ))
            if status == "INACTIVE":
                findings.append(self.fact(
                    self.category, "Inactive buyer",
                    f"{name} is marked INACTIVE.", "buyer", bid,
                ))
            elif stale is not None and stale > 30:
                findings.append(self.fact(
                    self.category, "Buyer inactive by date",
                    f"{name} has had no activity for {stale:.1f} days.", "buyer", bid,
                ))
                findings.append(self.recommendation(
                    self.category, "Re-engage buyer",
                    f"Prepare a short check-in for {name} with matching properties.",
                    "buyer", bid, confidence=0.7,
                ))
            elif buyer["inquiry_count"] > 0 and stale is not None and stale > 14:
                findings.append(self.fact(
                    self.category, "Buyer requires follow-up",
                    f"{name} has {buyer['inquiry_count']} inquiries and no activity for {stale:.1f} days.",
                    "buyer", bid,
                ))
            if buyer["offer_count"] > 0:
                findings.append(self.fact(
                    self.category, "Buyer offers recorded",
                    f"{name} has {buyer['offer_count']} offer(s) recorded.",
                    "buyer", bid, offers=buyer["offer_count"],
                ))

        findings.extend(self._match_properties(buyers))
        self.replace_findings(findings)
        return findings

    def _match_properties(self, buyers: list[dict[str, Any]]) -> list[Finding]:
        findings: list[Finding] = []
        deals = self.db.fetchall("SELECT external_id, property_address, contract_amount FROM transactions")
        for buyer in buyers:
            criteria = as_json(buyer["criteria_json"], {}) or {}
            cities = {str(c).lower() for c in criteria.get("cities", []) if c}
            minimum = criteria.get("min_price")
            maximum = criteria.get("max_price")
            matches: list[dict[str, Any]] = []
            for deal in deals:
                address = (deal["property_address"] or "").lower()
                price = deal["contract_amount"]
                city_ok = any(city in address for city in cities) if cities else True
                price_ok = True
                if price is not None and minimum is not None:
                    price_ok = price >= float(minimum)
                if price is not None and maximum is not None:
                    price_ok = price_ok and price <= float(maximum)
                if city_ok and price_ok:
                    matches.append({"deal_id": deal["external_id"], "price": price, "address": deal["property_address"]})
            if matches:
                findings.append(self.fact(
                    self.category, "Property matches buyer criteria",
                    f"{buyer['name'] or 'Buyer'} matches {len(matches)} transaction(s).",
                    "buyer", buyer["external_id"], matches=matches,
                ))
        return findings

    def summary(self) -> dict[str, Any]:
        rows = self.rows()
        by_status: dict[str, int] = defaultdict(int)
        for row in rows:
            by_status[str(row["status"] or "UNKNOWN")] += 1
        return {
            "total": len(rows),
            "by_status": dict(by_status),
            "with_inquiries": sum(1 for r in rows if r["inquiry_count"] > 0),
            "with_offers": sum(1 for r in rows if r["offer_count"] > 0),
            "inactive_by_date": sum(
                1 for r in rows
                if (days_ago(r["last_activity_at"]) or 0) > 30
            ),
        }
