"""Client record: build from MRZ, validate against the Armenia portal's own rules, manual correction."""
from __future__ import annotations

import datetime as dt
import json
import re
import uuid
from pathlib import Path

COUNTRIES = json.loads((Path(__file__).parent / "data" / "armenia_countries.json").read_text(encoding="utf-8"))

# Patterns copied from the portal's own form (evisa.mfa.am request-details template, Nov 2026)
NAME_RE = re.compile(r"^[A-Z]+(('|-|\s)*[A-Z]*)*$")
PASSPORT_RE = re.compile(r"^([0-9A-Z ]){3,100}$")
LATIN_RE = re.compile(r"^[,\s/.#@&*$!%0-9a-zA-Z\u00c0-\u00ff\u0152\u0153\u0178]+$")
PHONE_RE = re.compile(r"^[+\d\-\s()]+$")
PURPOSES = {
    "TOURISM": "TOURISM/VISIT RELATIVE/FRIEND",
    "BUSINESS": "BUSINESS",
    "SPORT_CULTURAL": "SPORT/CULTURAL/EVENTS",
    "OTHER": "OTHER ACTIVITY",
    "MEDICAL": "MEDICAL TREATMENT",
    "FAMILY_REUNION": "FAMILY REUNION",
    "STUDY": "STUDY/EDUCATION",
}
# From the portal page config (var MAX_ALLOWED_DAYS = 55), Nov 2026
ARMENIA_MAX_ARRIVAL_DAYS = 55
DOC_TYPES = ["ORDINARY PASSPORT", "OFFICIAL PASSPORT", "SERVICE PASSPORT", "SPECIAL PASSPORT",
             "DIPLOMATIC PASSPORT", "TRAVEL DOCUMENT"]


def new_record(mrz: dict | None = None) -> dict:
    mrz = mrz or {}
    return {
        "id": "C" + dt.date.today().strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6],
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "consent": {"given": False, "at": None, "how": None},
        "passport": {
            "document_type": "ORDINARY PASSPORT",
            "surname": mrz.get("surname", ""),
            "given_names": mrz.get("given_names", ""),
            "middle_name": "",
            "passport_number": mrz.get("passport_number", ""),
            "nationality": mrz.get("nationality", ""),
            "issuing_country": mrz.get("issuing_country", ""),
            "sex": mrz.get("sex", ""),
            "birth_date": mrz.get("birth_date", ""),
            "expiry_date": mrz.get("expiry_date", ""),
            "issue_date": "",          # not in MRZ - read from passport page
            "birth_country": mrz.get("nationality", ""),  # ICAO code; verify!
            "birth_place": "",         # not in MRZ - read from passport page
            "mrz_valid": mrz.get("valid"),
        },
        "contact": {"email": "", "phone": ""},
        "residence": {"country": "SAU", "permit_number": "", "permit_expiry": "", "job_title": ""},
        "profile": {"occupation": "", "current_address": "", "prior_offence": None},
        "trip": {"destination": "ARMENIA", "purpose": "TOURISM", "duration": "SHORT",
                 "arrival_date": "", "address_in_armenia": "", "phone_in_armenia": ""},
        "documents": {"facial_photo": "", "passport_scan": "", "supporting": []},
        "status": {"stage": "intake", "application_id": None, "notes": []},
    }


def _iso(s):
    try:
        return dt.date.fromisoformat(s)
    except Exception:
        return None


# MRZ code -> code used in the Armenia portal list, where they differ
ICAO_ALIASES = {"SSD": "SSH"}


def portal_code(code: str) -> str:
    return ICAO_ALIASES.get(code, code)


def ensure_schema(r: dict) -> dict:
    """Fill in sections added in later versions so old records keep working."""
    base = new_record()
    for k, v in base.items():
        if k not in r:
            r[k] = v
        elif isinstance(v, dict):
            for kk, vv in v.items():
                r[k].setdefault(kk, vv)
    return r


def validate_common(r: dict) -> list[str]:
    """Checks every destination needs (consent, identity, passport validity, contact)."""
    r = ensure_schema(r)
    e: list[str] = []
    p, c = r["passport"], r["contact"]
    if not r["consent"]["given"]:
        e.append("consent.given is false")
    for k in ("surname", "given_names"):
        if not p[k] or not NAME_RE.match(p[k]):
            e.append(f"passport.{k}: CAPITAL latin letters as in the MRZ ({p[k]!r})")
    if not PASSPORT_RE.match(p["passport_number"] or ""):
        e.append("passport.passport_number invalid")
    if not re.fullmatch(r"[A-Z]{1,3}", p.get("nationality") or ""):
        e.append("passport.nationality must be the 3-letter MRZ code, e.g. PAK")
    today = dt.date.today()
    bd, ex = _iso(p["birth_date"]), _iso(p["expiry_date"])
    if not bd or bd >= today:
        e.append("passport.birth_date missing/invalid (YYYY-MM-DD)")
    if not ex or (ex - today).days < 180:
        e.append("passport.expiry_date missing, or passport valid < 6 months (most portals refuse)")
    if p["sex"] not in ("M", "F"):
        e.append("passport.sex must be M or F")
    if not re.match(r"^.+@.+\..+$", c["email"] or ""):
        e.append("contact.email invalid")
    if not c["phone"] or not PHONE_RE.match(c["phone"]):
        e.append("contact.phone missing/invalid")
    return e


def validate_armenia(r: dict) -> list[str]:
    """Return a list of problems (empty == ready to fill)."""
    r = ensure_schema(r)
    e: list[str] = []
    p, c, pr, t = r["passport"], r["contact"], r["profile"], r["trip"]
    if not r["consent"]["given"]:
        e.append("consent.given is false")
    for k in ("surname", "given_names"):
        if not p[k] or not NAME_RE.match(p[k]) or len(p[k]) > 40:
            e.append(f"passport.{k}: must be CAPITAL latin letters, max 40 ({p[k]!r})")
    if p["middle_name"] and not NAME_RE.match(p["middle_name"]):
        e.append("passport.middle_name invalid")
    if not PASSPORT_RE.match(p["passport_number"] or ""):
        e.append("passport.passport_number invalid")
    if portal_code(p["issuing_country"]) not in COUNTRIES["issuing_countries"]:
        e.append(f"passport.issuing_country {p['issuing_country']!r} not in portal list")
    if portal_code(p["birth_country"]) not in COUNTRIES["birth_countries"]:
        e.append(f"passport.birth_country {p['birth_country']!r} not in portal list (use ICAO code e.g. PAK)")
    if p["sex"] not in ("M", "F"):
        e.append("passport.sex must be M or F")
    if p["document_type"] not in DOC_TYPES:
        e.append("passport.document_type invalid")
    today = dt.date.today()
    bd, ex, iss, arr = map(_iso, (p["birth_date"], p["expiry_date"], p["issue_date"], t["arrival_date"]))
    if not bd or bd >= today:
        e.append("passport.birth_date missing/invalid (YYYY-MM-DD)")
    if not iss or iss > today:
        e.append("passport.issue_date missing/invalid (YYYY-MM-DD, from passport page)")
    if not ex or ex <= today:
        e.append("passport.expiry_date missing or passport expired")
    if not p["birth_place"] or not LATIN_RE.match(p["birth_place"]) or len(p["birth_place"]) > 40:
        e.append("passport.birth_place missing/invalid (latin, max 40)")
    if not re.match(r"^.+@.+\..+$", c["email"] or "") or len(c["email"]) < 10:
        e.append("contact.email invalid (portal needs >=10 chars; confirmation link is sent here)")
    for key, val in (("contact.phone", c["phone"]), ("trip.phone_in_armenia", t["phone_in_armenia"])):
        if not val or not PHONE_RE.match(val) or len(val) > 40:
            e.append(f"{key} missing/invalid")
    for key, val in (("profile.occupation", pr["occupation"]), ("profile.current_address", pr["current_address"]),
                     ("trip.address_in_armenia", t["address_in_armenia"])):
        if not val or not LATIN_RE.match(val) or len(val) > 40:
            e.append(f"{key} missing/invalid (latin letters, max 40 chars)")
    if pr["prior_offence"] not in ("yes", "no"):
        e.append("profile.prior_offence must be answered 'yes' or 'no' by the client (declaration)")
    if t["purpose"] not in PURPOSES:
        e.append(f"trip.purpose must be one of {list(PURPOSES)}")
    if t["duration"] not in ("SHORT", "LONG"):
        e.append("trip.duration must be SHORT (21 days, USD 8) or LONG (120 days, USD 39)")
    if not arr or arr <= today:
        e.append("trip.arrival_date must be a future date (YYYY-MM-DD)")
    elif (arr - today).days > ARMENIA_MAX_ARRIVAL_DAYS:
        e.append(f"trip.arrival_date: Armenia portal only accepts arrival within {ARMENIA_MAX_ARRIVAL_DAYS} days from today")
    if not r["documents"]["facial_photo"]:
        e.append("documents.facial_photo missing (add with: cli.py add-doc --kind photo)")
    return e


def interactive_edit(r: dict) -> dict:
    """Walk every editable field; Enter keeps the current value."""
    print("\nManual check - press Enter to keep a value, or type a correction.")
    print("Compare each value against the physical passport!\n")
    r = ensure_schema(r)
    for section in ("passport", "contact", "residence", "profile", "trip"):
        for k, v in r[section].items():
            if k in ("mrz_valid", "destination"):
                continue
            new = input(f"  {section}.{k} [{'' if v is None else v}]: ").strip()
            if new:
                if section == "passport" and k in ("surname", "given_names", "middle_name", "passport_number",
                                                   "nationality", "issuing_country", "birth_country", "sex"):
                    new = new.upper()
                if section == "trip" and k in ("purpose", "duration"):
                    new = new.upper()
                r[section][k] = new
    return r
