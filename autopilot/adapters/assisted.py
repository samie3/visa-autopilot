"""Assisted adapter: opens the official portal and injects the Autopilot panel.

Used for portals whose forms we could NOT fully inspect from our server (login walls, bot checks,
maintenance). Veo logs in / passes checks himself; on each form page he clicks "Autofill this page"
and the panel fills every field it can match by its label, highlighted yellow for review.
The panel never clicks buttons and never touches payment, password, OTP or captcha fields.
"""
from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from ..client import COUNTRIES, ensure_schema, portal_code
import logging
from .base import Adapter, RunContext
log = logging.getLogger("autopilot.adapters")

JS = (Path(__file__).with_name("autofill.js")).read_text(encoding="utf-8")


def _cname(code: str) -> str:
    n = COUNTRIES["birth_countries"].get(portal_code(code or ""), "")
    return n.title() if n else ""


def panel_data(r: dict) -> dict:
    r = ensure_schema(r)
    p, c, pr, t, res = r["passport"], r["contact"], r["profile"], r["trip"], r["residence"]
    return {
        "surname": p["surname"], "given_names": p["given_names"], "middle_name": p.get("middle_name", ""),
        "passport_number": p["passport_number"], "nationality": p["nationality"],
        "nationality_name": _cname(p["nationality"]), "issuing_country_name": _cname(p["issuing_country"]),
        "birth_country_name": _cname(p["birth_country"]), "birth_date": p["birth_date"],
        "birth_place": p["birth_place"], "issue_date": p["issue_date"], "expiry_date": p["expiry_date"],
        "sex_word": {"M": "Male", "F": "Female"}.get(p["sex"], ""),
        "email": c["email"], "phone": c["phone"], "occupation": pr["occupation"] or res.get("job_title", ""),
        "current_address": pr["current_address"], "residence_country_name": _cname(res.get("country", "")),
        "permit_number": res.get("permit_number", ""), "arrival_date": t.get("arrival_date", ""),
    }


class AssistedAdapter(Adapter):
    hosts: list[str] = []

    def run(self, record: dict, ctx: RunContext) -> str:
        cfg = {"adapter": self.name, "hosts": self.hosts, "data": panel_data(record)}
        with sync_playwright() as pw:
            kw = dict(headless=ctx.headless, viewport={"width": 1280, "height": 900}, accept_downloads=True)
            if ctx.browser_channel:
                kw["channel"] = ctx.browser_channel
            bctx = pw.chromium.launch_persistent_context(str(ctx.profile_dir), **kw)
            bctx.add_init_script("window.__VA_CFG = " + json.dumps(cfg) + ";\n" + JS)
            page = bctx.pages[0] if bctx.pages else bctx.new_page()
            try:
                page.goto(self.start_url, wait_until="domcontentloaded", timeout=90000)
            except Exception as e:
                self.screenshot(page, ctx, "open_error")
                ctx.on_status("error", f"Could not open {self.start_url}: {e}")
            print("\n" + "=" * 70)
            print(f" {self.name}: official portal opened. ASSISTED mode (selectors not verified).")
            for i, s in enumerate(self.human_steps, 1):
                print(f"  {i}. {s}")
            print(" On each form page click 'Autofill this page' (bottom-right), check the yellow fields.")
            print(" Stop at the payment page and pay yourself. Close the browser when done.")
            print("=" * 70)
            ctx.on_status("in_progress", f"{self.name} opened in assisted mode")
            if not ctx.headless:
                try:
                    while bctx.pages:
                        bctx.pages[0].wait_for_timeout(1000)
                except Exception:
                    pass
            try:
                bctx.close()
            except Exception:
                pass
        return "assisted_session_closed"
