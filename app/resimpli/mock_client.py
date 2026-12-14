"""Isolated deterministic test source.

This client exists ONLY for development and testing. Its data is clearly
labelled `test` and must never be presented as live REsimpli data.
"""
from __future__ import annotations

import copy
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from app.logging_config import get_logger

logger = get_logger("resimpli.mock")


def _iso(days: int = 0, hours: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days, hours=hours)).isoformat()


class MockResimpliClient:
    source = "test"

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)
        self._data = self._generate()

    def describe(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "mode": "isolated_test_data",
            "warning": "Not a live REsimpli connection. Configure verified endpoints to sync real data.",
            "entities": {k: len(v) for k, v in self._data.items()},
        }

    def auth_check(self) -> dict[str, Any]:
        return {
            "connected": False,
            "status": "TEST_SOURCE",
            "reason": "Mock client never claims a live connection",
            "source": self.source,
        }

    def list_records(self, entity: str, since: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        rows = copy.deepcopy(self._data.get(entity, []))[:limit]
        if since:
            rows = [r for r in rows if str(r.get("updated_at", "")) >= since]
        return rows

    # ---- data generation ----------------------------------------------
    def _generate(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "leads": self._leads(),
            "buyers": self._buyers(),
            "transactions": self._transactions(),
            "automations": self._automations(),
            "marketing_campaigns": self._campaigns(),
            "financial_records": self._financials(),
        }

    def _leads(self) -> list[dict[str, Any]]:
        rng = self._rng
        statuses = ["NEW", "CONTACTED", "FOLLOW_UP", "NEGOTIATING", "DEAD", "CLOSED"]
        cities = ["Austin", "Dallas", "Houston", "Phoenix", "Atlanta"]
        leads: list[dict[str, Any]] = []
        for i in range(1, 15):
            lead = {
                "id": f"L-{1000+i}",
                "full_name": f"Test Lead {i}",
                "email": f"lead{i}@example.test" if i not in (3, 9) else "",
                "phone": f"+1555123{i:04d}" if i not in (5, 11) else "",
                "status": statuses[i % len(statuses)],
                "source": ["Website", "Referral", "Zillow", "Cold Call"][i % 4],
                "street": f"{100+i} Test Street",
                "city": cities[i % len(cities)],
                "state": "TX" if i % 2 else "AZ",
                "postal_code": f"7{8000+i}",
                "tags": ["investor", "motivated"] if i % 3 == 0 else [],
                "owner": "agent.test",
                "last_activity_at": _iso(days=-rng.randint(0, 30)),
                "next_follow_up_at": _iso(days=rng.randint(-10, 10)) if i % 4 != 0 else None,
                "updated_at": _iso(days=-rng.randint(0, 5)),
            }
            leads.append(lead)
        # deliberate duplicates for detection tests
        leads.append({**copy.deepcopy(leads[0]), "id": "L-2001", "full_name": "Duplicate Of Lead 1"})
        leads.append({**copy.deepcopy(leads[6]), "id": "L-2002"})
        return leads

    def _buyers(self) -> list[dict[str, Any]]:
        rng = self._rng
        buyers = []
        for i in range(1, 9):
            buyers.append(
                {
                    "id": f"B-{200+i}",
                    "name": f"Test Buyer {i}",
                    "email": f"buyer{i}@example.test" if i != 4 else "",
                    "phone": f"+1555765{i:04d}",
                    "city": ["Austin", "Dallas", "Phoenix"][i % 3],
                    "state": "TX",
                    "status": "ACTIVE" if i % 5 else "INACTIVE",
                    "criteria": {
                        "min_price": 100000 + i * 10000,
                        "max_price": 300000 + i * 10000,
                        "beds": 3,
                        "cities": ["Austin", "Dallas"],
                    },
                    "preferences": {"cash": i % 2 == 0, "closing_days": 14},
                    "last_activity_at": _iso(days=-rng.randint(0, 90)),
                    "inquiry_count": rng.randint(0, 8),
                    "offer_count": rng.randint(0, 3),
                    "updated_at": _iso(days=-rng.randint(0, 5)),
                }
            )
        return buyers

    def _transactions(self) -> list[dict[str, Any]]:
        expenses = [
            [],
            ["title_policy"],
            ["inspection", "earnest_money"],
            ["title_policy", "assignment_agreement"],
        ]
        transactions = []
        for i in range(1, 6):
            transactions.append(
                {
                    "id": f"T-{300+i}",
                    "deal_type": ["Wholesale", "Fix & Flip", "Listing"][i % 3],
                    "status": ["Under Contract", "In Escrow", "Closing", "Closed"][i % 4],
                    "property_address": f"{200+i} Test Avenue, Austin, TX",
                    "contract_date": _iso(days=-30 + i),
                    "closing_date": _iso(days=-5 + i * 3),
                    "contract_amount": 150000 + i * 15000,
                    "assignment_fee": 5000 + i * 500,
                    "parties": [{"role": "seller", "name": f"Seller {i}"}, {"role": "buyer", "name": f"Buyer {i}"}],
                    "missing_documents": expenses[i % len(expenses)],
                    "notes": "Isolated test record",
                    "updated_at": _iso(days=-i),
                }
            )
        return transactions

    def _automations(self) -> list[dict[str, Any]]:
        trigger = {"event": "lead_status_changed", "status": "NEW"}
        actions_a = [{"type": "send_sms", "template": "new_lead_greeting"}]
        automations = [
            {"id": "A-401", "name": "New Lead SMS", "status": "ACTIVE", "is_active": True, "channel": "sms",
             "trigger": trigger, "actions": actions_a, "conditions": [], "last_run_at": _iso(days=-1), "run_count": 42, "updated_at": _iso(days=-1)},
            {"id": "A-402", "name": "Duplicate New Lead SMS", "status": "ACTIVE", "is_active": True, "channel": "sms",
             "trigger": trigger, "actions": actions_a, "conditions": [], "last_run_at": _iso(days=-2), "run_count": 38, "updated_at": _iso(days=-2)},
            {"id": "A-403", "name": "Dead Lead Revisit", "status": "PAUSED", "is_active": False, "channel": "email",
             "trigger": {"event": "lead_status_changed", "status": "DEAD"}, "actions": [{"type": "send_email", "template": "revisit"}],
             "conditions": [{"field": "days_since_activity", "op": ">", "value": 30}], "last_run_at": None, "run_count": 0, "updated_at": _iso(days=-9)},
            {"id": "A-404", "name": "Buyer Match Alert", "status": "ACTIVE", "is_active": True, "channel": "email",
             "trigger": {"event": "buyer_created"}, "actions": [{"type": "send_email", "template": "match"}],
             "conditions": [], "last_run_at": _iso(days=-3), "run_count": 15, "updated_at": _iso(days=-3)},
            {"id": "A-405", "name": "Overnight Blast", "status": "ACTIVE", "is_active": True, "channel": "sms",
             "trigger": {"event": "schedule", "cron": "0 2 * * *"}, "actions": [{"type": "send_sms", "template": "blast"}],
             "conditions": [], "last_run_at": _iso(days=-1), "run_count": 7, "updated_at": _iso(days=-1)},
            {"id": "A-406", "name": "Archived Follow-up", "status": "INACTIVE", "is_active": False, "channel": "sms",
             "trigger": {"event": "task_due"}, "actions": [{"type": "create_task"}], "conditions": [], "last_run_at": None, "run_count": 0, "updated_at": _iso(days=-60)},
            {"id": "A-407", "name": "New Lead Email Sequence", "status": "ACTIVE", "is_active": True, "channel": "email",
             "trigger": trigger, "actions": [{"type": "send_email", "template": "new_lead_email"}],
             "conditions": [{"field": "consent", "op": "=", "value": True}],
             "last_run_at": _iso(days=-1), "run_count": 12, "updated_at": _iso(days=-1)},
        ]
        return automations

    def _campaigns(self) -> list[dict[str, Any]]:
        campaigns = []
        for i in range(1, 5):
            campaigns.append(
                {
                    "id": f"M-{500+i}",
                    "name": f"Test Campaign {i}",
                    "channel": "sms" if i % 2 else "email",
                    "status": "ACTIVE" if i != 4 else "PAUSED",
                    "workflow": {"steps": [{"delay_days": 1, "template": f"step_{i}"}]},
                    "dnc_protection": i != 3,
                    "sent_count": 100 * i,
                    "delivered_count": 90 * i,
                    "failed_count": 10 if i != 3 else 75,
                    "updated_at": _iso(days=-i),
                }
            )
        return campaigns

    def _financials(self) -> list[dict[str, Any]]:
        records = []
        for i in range(1, 7):
            records.append(
                {
                    "id": f"F-{600+i}",
                    "record_type": ["assignment_fee", "expense", "revenue"][i % 3],
                    "deal_external_id": f"T-{300 + (i % 5) + 1}",
                    "amount": 1000 * i if i % 3 else None,
                    "assignment_fee": 5000 + i * 250,
                    "expenses": [{"name": "title", "amount": 450}] if i % 2 == 0 else [],
                    "occurred_at": _iso(days=-i * 2),
                    "description": "Isolated test financial record",
                    "updated_at": _iso(days=-i),
                }
            )
        return records
