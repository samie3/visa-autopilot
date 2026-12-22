"""Armenia e-Visa adapter (https://evisa.mfa.am) - VERIFIED by dry run on the live portal (Nov 2026)."""
from __future__ import annotations

from playwright.sync_api import sync_playwright

from ..client import validate_armenia
from .armenia_filler import ArmeniaFiller, BASE, log
from .base import Adapter, RunContext


class ArmeniaAdapter(Adapter):
    id = "armenia"
    name = "Armenia e-Visa"
    portal = BASE
    start_url = BASE + "/check-eligibility"
    status = "verified_dry_run"
    human_steps = [
        "Type the CAPTCHA on step 1 and click NEXT",
        "Open the confirmation e-mail and paste its CONFIRM link into the automation browser",
        "On 'Data confirmation': check every value, tick Terms & Conditions, click PROCEED TO PAYMENT, pay",
    ]
    notes = "Arrival date must be within 55 days. USD 8 (21 days) / USD 39 (120 days)."

    def validate(self, record):
        return validate_armenia(record)

    def run(self, record: dict, ctx: RunContext) -> str:
        with sync_playwright() as pw:
            kw = dict(headless=ctx.headless, viewport={"width": 1280, "height": 900}, accept_downloads=True)
            if ctx.browser_channel:
                kw["channel"] = ctx.browser_channel
            bctx = pw.chromium.launch_persistent_context(str(ctx.profile_dir), **kw)
            page = bctx.pages[0] if bctx.pages else bctx.new_page()
            f = ArmeniaFiller(page, record, ctx.files, step_mode=ctx.step_mode)
            result = "error"
            try:
                if not ctx.resume_link:
                    f.step1_eligibility()
                f.wait_for_token_page(ctx.resume_link)
                f.step2_request_details()
                f.step3_purpose_duration()
                f.stop_at_confirmation()
                self.screenshot(f.page, ctx, "stopped_before_payment")
                ctx.on_status("filled_awaiting_payment", "Armenia form filled; stopped at Data confirmation")
                result = "filled_awaiting_payment"
            except Exception as e:
                log(f"STOPPED with error: {e}")
                shot = self.screenshot(f.page, ctx, "error")
                ctx.on_status("error", f"Adapter stopped: {e} (screenshot: {shot})")
                log("The browser stays open - you can continue manually.")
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
            return result
