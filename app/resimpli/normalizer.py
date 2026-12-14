"""Defensive normalization of source payloads into local schema columns.

Response structures are not assumed: alternative key names are tolerated and
the untouched payload is always preserved in payload_json.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any


def _pick(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in data and data[key] is not None:
            return data[key]
    return default


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else [value]
        except ValueError:
            return [value]
    return [value]


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _external_id(payload: dict[str, Any]) -> str | None:
    value = _pick(payload, "id", "external_id", "lead_id", "buyer_id", "deal_id", "automation_id", "campaign_id", "record_id")
    return str(value) if value not in (None, "") else None


def normalize(entity: str, payload: dict[str, Any], source: str) -> dict[str, Any] | None:
    external_id = _external_id(payload)
    if not external_id:
        return None
    common = {
        "external_id": external_id,
        "payload_json": json.dumps(payload, default=str),
        "sync_source": source,
        "synced_at": _now(),
    }

    if entity == "leads":
        missing = [
            field
            for field in ("email", "phone", "city", "state", "next_follow_up_at")
            if not _pick(payload, field, default="")
        ]
        common.update(
            full_name=_pick(payload, "full_name", "name", "display_name"),
            email=_pick(payload, "email", "email_address"),
            phone=_pick(payload, "phone", "mobile", "phone_number"),
            status=_pick(payload, "status", "lead_status"),
            source=_pick(payload, "source", "lead_source"),
            street=_pick(payload, "street", "address", "address1"),
            city=_pick(payload, "city"),
            state=_pick(payload, "state", "state_code"),
            postal_code=_pick(payload, "postal_code", "zip", "zipcode"),
            tags_json=json.dumps(_as_list(_pick(payload, "tags", "labels", default=[]))),
            owner=_pick(payload, "owner", "assigned_to", "agent"),
            last_activity_at=_pick(payload, "last_activity_at", "last_activity", "updated_at"),
            next_follow_up_at=_pick(payload, "next_follow_up_at", "follow_up_date", "next_action_date"),
            missing_fields_json=json.dumps(missing),
        )
    elif entity == "buyers":
        common.update(
            name=_pick(payload, "name", "full_name"),
            email=_pick(payload, "email", "email_address"),
            phone=_pick(payload, "phone", "mobile"),
            city=_pick(payload, "city"),
            state=_pick(payload, "state", "state_code"),
            criteria_json=json.dumps(_pick(payload, "criteria", "buying_criteria", default={})),
            preferences_json=json.dumps(_pick(payload, "preferences", default={})),
            status=_pick(payload, "status", "buyer_status"),
            last_activity_at=_pick(payload, "last_activity_at", "last_activity", "updated_at"),
            inquiry_count=_as_int(_pick(payload, "inquiry_count", "inquiries")),
            offer_count=_as_int(_pick(payload, "offer_count", "offers")),
        )
    elif entity == "transactions":
        common.update(
            deal_type=_pick(payload, "deal_type", "type"),
            status=_pick(payload, "status", "transaction_status"),
            property_address=_pick(payload, "property_address", "address", "property"),
            contract_date=_pick(payload, "contract_date", "contracted_at"),
            closing_date=_pick(payload, "closing_date", "close_date"),
            contract_amount=_as_float(_pick(payload, "contract_amount", "purchase_price", "amount")),
            assignment_fee=_as_float(_pick(payload, "assignment_fee", "fee")),
            parties_json=json.dumps(_as_list(_pick(payload, "parties", default=[]))),
            missing_documents_json=json.dumps(
                _as_list(_pick(payload, "missing_documents", "missing_docs", default=[]))
            ),
            notes=_pick(payload, "notes", "description"),
        )
    elif entity == "automations":
        common.update(
            name=_pick(payload, "name", "title"),
            status=_pick(payload, "status"),
            is_active=int(bool(_pick(payload, "is_active", default=_pick(payload, "status") == "ACTIVE"))),
            channel=_pick(payload, "channel"),
            trigger_json=json.dumps(_pick(payload, "trigger", "triggers", default={})),
            actions_json=json.dumps(_as_list(_pick(payload, "actions", default=[]))),
            conditions_json=json.dumps(_as_list(_pick(payload, "conditions", default=[]))),
            last_run_at=_pick(payload, "last_run_at"),
            run_count=_as_int(_pick(payload, "run_count")),
        )
    elif entity == "marketing_campaigns":
        common.update(
            name=_pick(payload, "name", "title"),
            channel=_pick(payload, "channel"),
            status=_pick(payload, "status"),
            workflow_json=json.dumps(_pick(payload, "workflow", "workflows", default={})),
            dnc_protection=int(bool(_pick(payload, "dnc_protection", "dnc_enabled", default=False))),
            sent_count=_as_int(_pick(payload, "sent_count")),
            delivered_count=_as_int(_pick(payload, "delivered_count")),
            failed_count=_as_int(_pick(payload, "failed_count")),
        )
    elif entity == "financial_records":
        common.update(
            record_type=_pick(payload, "record_type", "type", "kind"),
            deal_external_id=str(_pick(payload, "deal_external_id", "deal_id", default="") or ""),
            amount=_as_float(_pick(payload, "amount")),
            assignment_fee=_as_float(_pick(payload, "assignment_fee", "fee")),
            expenses_json=json.dumps(_as_list(_pick(payload, "expenses", default=[]))),
            occurred_at=_pick(payload, "occurred_at", "date"),
            description=_pick(payload, "description", "notes"),
        )
    else:
        raise ValueError(f"Unknown entity: {entity}")
    return common
