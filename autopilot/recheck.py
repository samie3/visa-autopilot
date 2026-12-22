"""Weekly portal re-check. Flags changes instead of letting adapters break silently.

  python cli.py recheck            -> report in data/recheck/report_YYYYMMDD.txt, exit 1 if anything flagged

Armenia (verified adapter):
  * step-1 selectors present on the live page
  * all later-step field names still present in the portal's own form templates (evisa.min.js)
  * home page still shows "USD 8" and "USD 39"; MAX_ALLOWED_DAYS unchanged
  * eligibility pre-check (read-only, no captcha, no application) for key nationalities
Other portals: page reachable, title, and a fingerprint of visible form fields compared with last run.
Nothing is ever submitted.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from autopilot.adapters import REGISTRY
from autopilot.adapters.armenia_filler import SEL
from autopilot.client import ARMENIA_MAX_ARRIVAL_DAYS
from autopilot.config import DATA_DIR

OUT = DATA_DIR / "recheck"
KEY_NATS = {"BGD": "BANGLADESH", "IND": "INDIA", "PAK": "PAKISTAN", "YEM": "YEMEN", "EGY": "EGYPT",
            "SDN": "SUDAN", "PHL": "PHILIPPINES", "AFG": "AFGHANISTAN", "NGA": "NIGERIA"}
LATER_FIELDS = ["passportNr", "issuedOn", "expiresOn", "firstName", "lastName", "middleName", "birthDate",
                "birthCountry", "birthPlace", "offenceOrCrime", "occupation", "currentResidenceAddress",
                "currentPhone", "localResidenceAddress", "localPhone", "uploadFacialImage", "uploadAttachments",
                "duration", "arrivalDate", "termsAndConditions"]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def check_armenia(b, flags: list, info: dict):
    pg = b.new_page(user_agent=UA)
    pg.goto("https://evisa.mfa.am/", wait_until="networkidle", timeout=90000)
    body = pg.inner_text("body")
    for fee in ("USD 8", "USD 39"):
        if fee not in body:
            flags.append(f"armenia: fee text '{fee}' no longer on home page - prices may have changed")
    html = pg.content()
    m = re.search(r"MAX_ALLOWED_DAYS\s*=\s*(\d+)", html)
    if not m or int(m.group(1)) != ARMENIA_MAX_ARRIVAL_DAYS:
        flags.append(f"armenia: MAX_ALLOWED_DAYS is {m.group(1) if m else 'missing'} (code expects {ARMENIA_MAX_ARRIVAL_DAYS})")
    js_url = re.search(r"scripts/evisa\.min\.js\?v=\d+", html)
    if js_url:
        js = pg.request.get("https://evisa.mfa.am/" + js_url.group(0)).text()
        missing = [f for f in LATER_FIELDS if f not in js]
        if missing:
            flags.append(f"armenia: form fields missing from portal code: {missing}")
        info["armenia_js_version"] = js_url.group(0)
    else:
        flags.append("armenia: could not find evisa.min.js reference")
    pg.goto("https://evisa.mfa.am/check-eligibility", wait_until="networkidle", timeout=90000)
    for k in ("purpose", "documentType", "country"):
        if pg.locator(SEL[k]).count() == 0:
            flags.append(f"armenia: selector {k} = {SEL[k]} not found on step 1")
    results = {}
    for code, name in KEY_NATS.items():
        try:
            pg.goto("https://evisa.mfa.am/check-eligibility", wait_until="networkidle", timeout=60000)
            for sel, txt in ((SEL["purpose"], "TOURISM/VISIT RELATIVE/FRIEND"), (SEL["documentType"], "ORDINARY PASSPORT")):
                pg.click(sel); pg.wait_for_timeout(400)
                pg.locator(SEL["open_options"]).filter(has_text=re.compile(r"^\s*" + re.escape(txt) + r"\s*$")).first.click()
                pg.wait_for_timeout(400)
            with pg.expect_response(lambda r: "country-document-type" in r.url, timeout=30000) as ri:
                pg.click(SEL["country"]); pg.wait_for_timeout(400)
                pg.locator(SEL["open_options"]).filter(has_text=re.compile(r"^\s*" + re.escape(name) + r"\s*$")).first.click()
            codes = ri.value.json().get("eligibilityCheckCodes")
            results[code] = codes
            if codes != [11002]:
                flags.append(f"armenia: eligibility for {code} changed: codes {codes} (11002 = e-visa allowed)")
        except Exception as e:
            flags.append(f"armenia: eligibility check failed for {code}: {e.__class__.__name__}")
    info["armenia_eligibility"] = results
    pg.close()


def fingerprint(b, adapter, flags: list, info: dict):
    pg = b.new_page(user_agent=UA)
    try:
        pg.goto(adapter.start_url, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(5000)
        title = pg.title()
        fields = pg.evaluate("""()=>[...document.querySelectorAll('input,select,textarea,button')]
            .filter(e=>e.offsetParent!==null).map(e=>e.tagName+':'+(e.name||e.id||e.type||'')+':'+(e.innerText||'').trim().slice(0,20))""")
        fp = hashlib.sha256(json.dumps(sorted(fields)).encode()).hexdigest()[:16]
        snap = OUT / f"{adapter.id}.json"
        prev = json.loads(snap.read_text()) if snap.exists() else None
        if re.search(r"just a moment|maintenance|access denied|forbidden", title, re.I):
            flags.append(f"{adapter.id}: page title '{title}' (blocked or maintenance)")
        if prev and prev["fingerprint"] != fp:
            flags.append(f"{adapter.id}: start page form changed since {prev['date']} - review the adapter")
        snap.write_text(json.dumps({"date": dt.date.today().isoformat(), "title": title, "fingerprint": fp,
                                    "fields": fields}, indent=1))
        info[adapter.id] = {"title": title, "fingerprint": fp, "url": pg.url}
    except Exception as e:
        flags.append(f"{adapter.id}: could not open {adapter.start_url}: {str(e)[:120]}")
    finally:
        pg.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    flags, info = [], {}
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        try:
            check_armenia(b, flags, info)
        except Exception as e:
            flags.append(f"armenia: check crashed: {e}")
        for a in REGISTRY.values():
            if a.id != "armenia":
                fingerprint(b, a, flags, info)
        b.close()
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    report = OUT / f"report_{stamp}.txt"
    lines = [f"Portal re-check {dt.datetime.now():%Y-%m-%d %H:%M}", ""]
    lines += ["FLAGS (review these):"] + [f"  ! {f}" for f in flags] if flags else ["No changes flagged."]
    lines += ["", json.dumps(info, indent=1)]
    report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:40]))
    print(f"\nReport: {report}")
    return 1 if flags else 0


if __name__ == "__main__":
    sys.exit(main())
