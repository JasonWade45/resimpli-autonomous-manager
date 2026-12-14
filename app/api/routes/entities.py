"""Generic CRUD/sync/analysis routes for the six management domains."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import AuthDep, RuntimeDep, verify_auth
from app.modules.automations import AutomationsModule
from app.modules.buyers import BuyersModule
from app.modules.financials import FinancialModule
from app.modules.leads import LeadsModule
from app.modules.marketing import MarketingModule
from app.modules.transactions import TransactionsModule


def make_entity_router(entity: str, module_cls, table: str) -> APIRouter:
    router = APIRouter(
        prefix=f"/api/v1/{entity}",
        tags=[entity],
        dependencies=[Depends(verify_auth)],
    )

    @router.get("")
    def list_records(
        runtime: RuntimeDep,
        q: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        params: list[Any] = []
        if q:
            clauses.append("(payload_json LIKE ? OR external_id LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%"])
        # Not every entity has a status column (financial_records does not).
        # Filter on it only when present so the dashboard never 500s.
        has_status = any(
            row["name"] == "status"
            for row in runtime.db.fetchall(f"PRAGMA table_info({table})")
        )
        if status and has_status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = runtime.db.fetchone(f"SELECT COUNT(*) AS n FROM {table} {where}", params)["n"]
        rows = runtime.db.fetchall(
            f"SELECT * FROM {table} {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            params + [min(limit, 500), offset],
        )
        for row in rows:
            for key in ("payload_json", "tags_json", "criteria_json", "preferences_json",
                        "parties_json", "missing_documents_json", "trigger_json",
                        "actions_json", "conditions_json", "workflow_json", "expenses_json",
                        "missing_fields_json"):
                if key in row:
                    try:
                        row[key] = json.loads(row[key])
                    except (ValueError, TypeError):
                        pass
        return {"items": rows, "total": total, "source": getattr(runtime.client, "source", "unknown")}

    @router.get("/findings")
    def list_findings(runtime: RuntimeDep) -> dict[str, Any]:
        rows = runtime.db.fetchall(
            "SELECT * FROM ai_recommendations WHERE category=? ORDER BY id DESC",
            (module_cls.category,),
        )
        for row in rows:
            row["payload"] = json.loads(row.pop("payload_json") or "{}")
        return {"items": rows}

    @router.get("/{record_id}")
    def get_record(record_id: str, runtime: RuntimeDep) -> dict[str, Any]:
        row = runtime.db.fetchone(
            f"SELECT * FROM {table} WHERE external_id=?", (record_id,)
        )
        if not row:
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="Record not found")
        row["payload"] = json.loads(row.pop("payload_json") or "{}")
        return row

    @router.post("/sync")
    def sync(runtime: RuntimeDep, _: AuthDep) -> dict[str, Any]:
        return module_cls(runtime).sync()

    @router.post("/analyze")
    def analyze(runtime: RuntimeDep, _: AuthDep) -> dict[str, Any]:
        findings = module_cls(runtime).analyze()
        return {"count": len(findings), "findings": [f.to_dict() for f in findings]}

    return router


routers = [
    make_entity_router("leads", LeadsModule, "leads"),
    make_entity_router("buyers", BuyersModule, "buyers"),
    make_entity_router("transactions", TransactionsModule, "transactions"),
    make_entity_router("automations", AutomationsModule, "automations"),
    make_entity_router("marketing", MarketingModule, "marketing_campaigns"),
    make_entity_router("financial", FinancialModule, "financial_records"),
]
