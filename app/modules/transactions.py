"""Transaction monitoring, deadline tracking and document checks."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.ai.config import Finding
from app.modules.base import BaseModule, as_json, parse_iso


class TransactionsModule(BaseModule):
    entity = "transactions"
    table = "transactions"
    category = "transactions"

    def analyze(self) -> list[Finding]:
        deals = self.rows()
        findings: list[Finding] = []
        now = datetime.now(timezone.utc)

        for deal in deals:
            tid = deal["external_id"]
            address = deal["property_address"] or tid
            status = (deal["status"] or "").upper()
            missing_docs = as_json(deal["missing_documents_json"], [])

            if missing_docs:
                findings.append(self.fact(
                    self.category, "Transaction missing documents",
                    f"{address} is missing: {', '.join(str(d) for d in missing_docs)}.",
                    "transaction", tid, documents=missing_docs,
                ))

            closing = parse_iso(deal["closing_date"])
            if closing:
                days_left = (closing - now).total_seconds() / 86400.0
                if days_left < 0 and "CLOSE" not in status:
                    findings.append(self.fact(
                        self.category, "Closing deadline passed",
                        f"{address} had a closing date {abs(days_left):.1f} days ago and is still {status or 'open'}.",
                        "transaction", tid, days_overdue=round(-days_left, 1),
                    ))
                elif 0 <= days_left <= 7:
                    findings.append(self.fact(
                        self.category, "Closing deadline approaching",
                        f"{address} closes in {days_left:.1f} days.",
                        "transaction", tid, days_remaining=round(days_left, 1),
                    ))

            contracted = parse_iso(deal["contract_date"])
            if contracted and closing and contracted > closing:
                findings.append(self.fact(
                    self.category, "Invalid contract dates",
                    f"{address} contract date is after its closing date.",
                    "transaction", tid,
                ))

            has_financial = self.db.fetchone(
                "SELECT 1 FROM financial_records WHERE deal_external_id=? LIMIT 1", (tid,)
            )
            if not has_financial:
                findings.append(self.fact(
                    self.category, "Transaction has no financial record",
                    f"No verified financial record found for {address}.",
                    "transaction", tid,
                ))

            if missing_docs and closing and 0 <= (closing - now).total_seconds() / 86400.0 <= 7:
                findings.append(self.recommendation(
                    self.category, "Resolve documents before closing",
                    f"Obtain outstanding documents for {address} before the closing date.",
                    "transaction", tid, confidence=0.85,
                ))

        self.replace_findings(findings)
        return findings

    def summary(self) -> dict[str, Any]:
        rows = self.rows()
        by_status: dict[str, int] = defaultdict(int)
        total_fees = 0.0
        for row in rows:
            by_status[str(row["status"] or "UNKNOWN")] += 1
            total_fees += row["assignment_fee"] or 0
        return {
            "total": len(rows),
            "by_status": dict(by_status),
            "total_assignment_fees": round(total_fees, 2),
            "with_missing_documents": sum(
                1 for r in rows if as_json(r["missing_documents_json"], [])
            ),
        }
