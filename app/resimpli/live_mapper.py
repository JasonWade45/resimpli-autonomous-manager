"""Map VERIFIED REsimpli Open API v6 payloads into the local flat schema.

Only field names observed in the real API responses (2026-12-14) are used.
Original payloads remain preserved in payload_json by the normalizer, so no
information is lost even if a field mapping is later improved.
"""
from __future__ import annotations

import json
from typing import Any


def _ms_to_iso(value: Any) -> str | None:
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    from datetime import datetime, timezone
    try:
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()
    except (ValueError, OSError, OverflowError):
        return None


def _first_contact(payload: dict[str, Any]) -> dict[str, Any]:
    """Contacts live in contactData/leadData/contactInfo arrays on live records."""
    for key in ("contactData", "leadData", "contactInfo"):
        value = payload.get(key)
        if isinstance(value, list) and value and isinstance(value[0], dict):
            return value[0]
        if isinstance(value, dict):
            return value
    return {}


def map_live(entity: str, payload: dict[str, Any], status_titles: dict[str, str] | None = None) -> dict[str, Any]:
    """Return a flat dict consumable by app.resimpli.normalizer.normalize()."""
    status_titles = status_titles or {}
    out: dict[str, Any] = dict(payload)  # preserve original keys too
    eid = payload.get("_id") or payload.get("id")
    if eid:
        out["id"] = str(eid)

    # Status: live uses mainStatusId -> title via pipelines lookup; also mainStatusTitle on leads.
    sid = payload.get("mainStatusId")
    status = payload.get("mainStatusTitle") or (status_titles.get(str(sid)) if sid else None) or payload.get("status")
    if status:
        out["status"] = status

    # Timestamps: live uses millisecond epoch fields.
    for target, sources in (
        ("updated_at", ("updatedAt", "lastActivityAt")),
        ("last_activity_at", ("lastActivityAt", "updatedAt", "openTime")),
        ("next_follow_up_at", ("nextFollowUpAt", "followUpDate")),
    ):
        for s in sources:
            if payload.get(s) is not None:
                out[target] = _ms_to_iso(payload[s]) or payload[s]
                break

    contact = _first_contact(payload)
    name = payload.get("name")
    if not name:
        parts = [str(contact.get(k, "")) for k in ("firstName", "lastName") if contact.get(k)]
        name = " ".join(parts).strip() or None
    if name:
        out["name"] = name
        out["full_name"] = name

    # Phones / emails appear nested on contacts; surface the first one.
    phones = contact.get("phoneNumbers") or payload.get("phoneNumbers") or []
    emails = contact.get("emails") or payload.get("emails") or []
    if isinstance(phones, list) and phones and isinstance(phones[0], dict):
        out["phone"] = phones[0].get("phoneNumber")
    if isinstance(emails, list) and emails and isinstance(emails[0], dict):
        out["email"] = emails[0].get("email")
    elif isinstance(emails, list) and emails and isinstance(emails[0], str):
        out["email"] = emails[0]
    if payload.get("number") and not out.get("phone"):
        out["phone"] = payload["number"]

    # Address: live leads have a single `address` string; split loosely for city/state.
    address = payload.get("address")
    if address and isinstance(address, str):
        out["address"] = address
        out["street"] = address
        bits = [b.strip() for b in address.split(",")]
        if len(bits) >= 2:
            out["city"] = bits[-2]
        if len(bits) >= 1:
            tail = bits[-1].split()
            if len(tail) >= 1:
                out["postal_code"] = tail[-1]
            if len(tail) >= 2:
                out["state"] = tail[-2]

    if entity == "leads":
        out["source"] = payload.get("marketingTitle") or payload.get("market") or payload.get("source")
        out["tags"] = payload.get("tags") or []
    elif entity == "buyers":
        out["criteria"] = {
            k: payload.get(k) for k in ("targetCities", "targetZip", "targetCounties", "targetStates")
            if payload.get(k) is not None
        }
        out["preferences"] = payload.get("questions", {})
        out["inquiry_count"] = payload.get("openCount", 0)
        out["offer_count"] = payload.get("offerMadeCount", 0)
    elif entity == "marketing_campaigns":
        out["channel"] = payload.get("crmQuestionAnswer") or payload.get("campaignType")
        # No DNC/sent/delivered fields in the verified campaign payload; leave unset (unknown, not zero).
        out.pop("dnc_protection", None)
    elif entity == "financial_records":
        out["record_type"] = payload.get("categoryName") or payload.get("name")
        out["amount"] = payload.get("balance")
        out["description"] = " / ".join(
            str(payload.get(k, "")) for k in ("categoryName", "subcategoryName", "childCategoryName") if payload.get(k)
        ) or None

    return out
