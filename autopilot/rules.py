"""Eligibility + price lookup from data/rules.json.

check_eligibility("PAK", "SAU") -> list of results with status:
  eligible        - official source says this nationality can apply online
  exempt          - no visa/eTA needed per official source
  not_eligible    - official source says this nationality cannot use the e-visa
  check_portal    - nationality not covered by our checked data; run the portal's own checker
  unverified      - we have no verified rules for this destination yet
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

RULES_PATH = Path(__file__).parent / "data" / "rules.json"
STALE_DAYS = 45


def load_rules(path: Path | str = RULES_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _status(dest: dict, nat: str) -> tuple[str, str]:
    e = dest["eligibility"]
    mode = e.get("mode")
    if dest.get("confidence") == "unverified":
        return "unverified", "Rules not verified yet - do not quote"
    if nat in e.get("not_allowed", []):
        return "not_eligible", "Official source: not eligible for this e-visa"
    if mode == "all":
        return "eligible", "Open to all nationalities (per source)"
    if mode == "all_except_exempt":
        if nat in e.get("exempt", []):
            return "exempt", "No eTA/visa needed per official list"
        return "eligible", "Needs this eTA (not on exempt list)"
    if mode == "list":
        if nat in e.get("allowed", []):
            return "eligible", "Nationality confirmed eligible on official source"
        if nat in e.get("checked_against", []):
            return "not_eligible", "Checked on official source: not eligible"
        return "check_portal", "Nationality not in our checked list - run the portal checker"
    if nat in e.get("free_for", []):
        return "eligible", "Reported free for this nationality - re-check"
    return "check_portal", "Rules incomplete - check on the portal"


def check_eligibility(nationality: str, residence: str | None = None, rules: dict | None = None,
                      include_unverified: bool = False) -> list[dict]:
    rules = rules or load_rules()
    nat = (nationality or "").upper().strip()
    res = (residence or "").upper().strip() or None
    out = []
    today = dt.date.today()
    for d in rules["destinations"]:
        need = d.get("requires_residence_in")
        if need and res not in need:
            continue
        status, why = _status(d, nat)
        if status == "unverified" and not include_unverified:
            continue
        checked = d.get("checked_on")
        stale = True
        if checked:
            try:
                stale = (today - dt.date.fromisoformat(checked)).days > STALE_DAYS
            except ValueError:
                pass
        out.append({
            "id": d["id"], "name": d["name"], "name_ar": d.get("name_ar"), "status": status, "reason": why,
            "visa_types": d["visa_types"], "processing": d.get("processing"), "portal": d["portal"],
            "adapter": d.get("adapter"), "adapter_status": d.get("adapter_status"),
            "confidence": d.get("confidence"), "checked_on": checked, "stale": stale,
            "notes": d["eligibility"].get("notes", ""), "sources": d.get("sources", []),
        })
    order = {"eligible": 0, "exempt": 1, "check_portal": 2, "not_eligible": 3, "unverified": 4}
    out.sort(key=lambda x: (order[x["status"]], x["name"]))
    return out


def quote(gov_fee: float | None, gov_currency: str | None, service_fee: float, service_currency: str = "SAR") -> dict:
    """Transparent quote: government fee (paid to the government at cost) shown separately from Veo's service fee."""
    return {
        "government_fee": {"amount": gov_fee, "currency": gov_currency,
                           "note": "Paid directly to the official portal at cost. Non-refundable if refused."},
        "service_fee": {"amount": service_fee, "currency": service_currency,
                        "note": "Our fee for preparing and tracking the application. Approval is decided by the government and is never guaranteed."},
    }
