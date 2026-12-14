"""Financial monitoring, deal profitability and missing-record detection."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.ai.config import Finding
from app.modules.base import BaseModule, as_json


class FinancialModule(BaseModule):
    entity = "financial_records"
    table = "financial_records"
    category = "financial"

    def analyze(self) -> list[Finding]:
        records = self.rows()
        deals = self.db.fetchall("SELECT external_id, property_address FROM transactions")
        findings: list[Finding] = []
        by_deal: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for record in records:
            by_deal[str(record["deal_external_id"] or "UNLINKED")].append(record)
            if record["amount"] is None:
                findings.append(self.fact(
                    self.category, "Financial record missing amount",
                    f"Record {record['external_id']} ({record['record_type']}) has no verified amount.",
                    "financial_record", record["external_id"],
                ))

        for deal in deals:
            tid = deal["external_id"]
            rows = by_deal.get(tid, [])
            address = deal["property_address"] or tid
            if not rows:
                findings.append(self.fact(
                    self.category, "Deal has no financial records",
                    f"No verified financial data for {address}.", "transaction", tid,
                ))
                continue
            revenue = sum(
                (r["amount"] or 0) for r in rows
                if (r["record_type"] or "").lower() in {"revenue", "assignment_fee"}
            )
            expenses = sum(
                (r["amount"] or 0) for r in rows
                if (r["record_type"] or "").lower() == "expense"
            )
            for row in rows:
                for item in as_json(row["expenses_json"], []):
                    if isinstance(item, dict):
                        try:
                            expenses += float(item.get("amount") or 0)
                        except (TypeError, ValueError):
                            pass
            profit = revenue - expenses
            findings.append(self.fact(
                self.category, "Deal profitability calculated",
                f"{address}: verified revenue {revenue:.2f}, expenses {expenses:.2f}, profit {profit:.2f}.",
                "transaction", tid, revenue=revenue, expenses=expenses, profit=profit,
            ))
            if profit < 0:
                findings.append(self.fact(
                    self.category, "Deal appears unprofitable",
                    f"{address} shows a negative profit using verified data.",
                    "transaction", tid, profit=profit,
                ))

        self.replace_findings(findings)
        return findings

    def summary(self) -> dict[str, Any]:
        rows = self.rows()
        return {
            "total": len(rows),
            "deals_with_financials": len({r["deal_external_id"] for r in rows if r["deal_external_id"]}),
            "total_amount": round(sum(r["amount"] or 0 for r in rows), 2),
            "total_assignment_fees": round(sum(r["assignment_fee"] or 0 for r in rows), 2),
            "missing_amount_records": sum(1 for r in rows if r["amount"] is None),
        }
