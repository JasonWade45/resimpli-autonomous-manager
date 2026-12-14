"""Phase 4 core module tests."""
from __future__ import annotations

import pytest

from app.config import Settings
from app.modules.automations import AutomationsModule
from app.modules.buyers import BuyersModule
from app.modules.financials import FinancialModule
from app.modules.leads import LeadsModule
from app.modules.marketing import MarketingModule
from app.modules.transactions import TransactionsModule
from app.reports.generator import ReportGenerator
from app.runtime import Runtime

TABLES = ["leads", "buyers", "transactions", "automations", "marketing_campaigns", "financial_records"]


@pytest.fixture
def runtime(tmp_path):
    rt = Runtime(Settings(root_dir=tmp_path, resimpli_use_mock=True))
    rt.initialize()
    yield rt
    rt.shutdown()


def test_sync_all_entities(runtime):
    for module in (LeadsModule, BuyersModule, TransactionsModule,
                   AutomationsModule, MarketingModule, FinancialModule):
        result = module(runtime).sync()
        assert result["status"] == "SUCCESS", result
        assert result["written"] > 0
    for table in TABLES:
        assert runtime.db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"] > 0
    failed = runtime.db.fetchall("SELECT * FROM sync_history WHERE status!='SUCCESS'")
    assert failed == []


def test_lead_analysis(runtime):
    module = LeadsModule(runtime)
    module.sync()
    findings = module.analyze()
    titles = {f.title for f in findings}
    assert "Lead has missing information" in titles
    assert "Duplicate leads by email" in titles
    assert "No follow-up scheduled" in titles
    assert module.summary()["total"] >= 14
    assert all(f.kind in ("fact", "recommendation") for f in findings)


def test_automation_analysis_and_proposal_gate(runtime):
    module = AutomationsModule(runtime)
    module.sync()
    findings = module.analyze()
    titles = {f.title for f in findings}
    assert "Duplicate automation configuration" in titles
    assert "Conflicting automation workflows" in titles
    assert "Automation may send unwanted messages" in titles

    proposal = module.propose({
        "name": "Test Proposal",
        "trigger": {"event": "lead_status_changed", "status": "NEW"},
        "actions": [{"type": "send_sms", "template": "test"}],
        "conditions": [{"field": "consent", "op": "=", "value": True}],
        "channel": "sms",
    })
    assert proposal["validation"]["valid"] is True
    result = module.test_proposal(proposal["id"])
    assert result["dry_run"] is True and result["messages_sent"] == 0
    denied = module.apply_proposal(proposal["id"])
    assert denied["applied"] is False

    runtime.set_permission_level(3)
    no_approval = module.apply_proposal(proposal["id"])
    assert no_approval["applied"] is False and "approval" in no_approval["reason"].lower()
    approval = runtime.approvals.create(
        "automation.publish", "automation_proposal", {"proposal_id": proposal["id"]},
        requested_by="test", resource_id=str(proposal["id"]),
    )
    runtime.approvals.approve(approval["id"], decided_by="test")
    blocked = module.apply_proposal(proposal["id"], approval_id=approval["id"])
    assert blocked["applied"] is False and "UNVERIFIED" in blocked["reason"]


def test_marketing_and_financial_analysis(runtime):
    marketing = MarketingModule(runtime)
    marketing.sync()
    findings = marketing.analyze()
    titles = {f.title for f in findings}
    assert "DNC protection not enabled" in titles
    assert "Campaign performance summary" in titles
    denied = marketing.send_message({"to": "test@example.test"})
    assert denied["sent"] is False

    financial = FinancialModule(runtime)
    financial.sync()
    financial.analyze()
    assert financial.summary()["total"] > 0
    assert runtime.db.fetchone("SELECT COUNT(*) AS n FROM ai_recommendations")["n"] > 0


def test_transaction_and_buyer_analysis(runtime):
    transactions = TransactionsModule(runtime)
    transactions.sync()
    titles = {f.title for f in transactions.analyze()}
    assert "Transaction missing documents" in titles

    buyers = BuyersModule(runtime)
    buyers.sync()
    titles = {f.title for f in buyers.analyze()}
    assert "Property matches buyer criteria" in titles
    assert "Inactive buyer" in titles


def test_reports_generated(runtime):
    for module in (LeadsModule, AutomationsModule, FinancialModule):
        module(runtime).sync()
        module(runtime).analyze()
    reports = ReportGenerator(runtime).generate_all()
    assert len(reports) == 9
    assert all("summaries" in r for r in reports.values())
    assert list((runtime.settings.data_dir / "reports").glob("daily-*.json"))
