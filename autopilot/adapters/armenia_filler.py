"""Fill the official Armenia e-Visa form (https://evisa.mfa.am) from a client record.

Flow on the real portal (inspected Nov 2026):
  1. /check-eligibility : purpose, document type, issuing country, email, CAPTCHA  -> NEXT
     The portal then e-mails a confirmation link to the given address.
  2. /request-details/<token> (opened from that e-mail link): passport + personal data, photo, attachments
  3. /purpose-and-duration : purpose, SHORT(21d)/LONG(120d), arrival date
  4. /data-confirmation : review + terms checkbox + "PROCEED TO PAYMENT"
  5. payment on e-payments.am

What this script does:
  * fills step 1 and puts the cursor in the CAPTCHA box -> VEO types the captcha and clicks NEXT
  * waits for VEO to open the e-mail confirmation link in the same browser window
  * fills steps 2 and 3 and advances
  * STOPS on step 4. It never ticks the terms box, never clicks PROCEED TO PAYMENT / SUBMIT,
    never touches the payment page, never solves captchas, never stores card data.
  * leaves the browser open until VEO closes it.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright, TimeoutError as PWTimeout

from ..client import COUNTRIES, PURPOSES, portal_code

BASE = "https://evisa.mfa.am"
FORBIDDEN_CLICK = re.compile(r"PAY|SUBMIT|PROCEED|CONFIRM APPLICATION", re.I)

# Selectors taken from the live portal / its AngularJS templates (Nov 2026)
SEL = {
    "purpose": 'md-select[name="purpose"]',
    "documentType": 'md-select[name="documentType"]',
    "country": 'md-select[name="country"]',
    "email": 'input[name="email"]',
    "captcha": 'input[name="reCaptcha"]',
    "next": 'button[type="submit"]',
    "open_options": ".md-select-menu-container.md-active md-option",
    "passportNr": 'input[name="passportNr"]',
    "sex_group": 'md-radio-group[name="sex"]',
    "issuedOn": 'md-datepicker[name="issuedOn"] input',
    "expiresOn": 'md-datepicker[name="expiresOn"] input',
    "firstName": 'input[name="firstName"]',
    "lastName": 'input[name="lastName"]',
    "middleName": 'input[name="middleName"]',
    "birthDate": 'md-datepicker[name="birthDate"] input',
    "birthCountry": 'md-select[name="birthCountry"]',
    "birthPlace": 'input[name="birthPlace"]',
    "offence_yes": 'md-radio-group[name="offenceOrCrime"] md-radio-button[value="1"]',
    "offence_no": 'md-radio-group[name="offenceOrCrime"] md-radio-button[value="0"]',
    "occupation": 'input[name="occupation"]',
    "currentResidenceAddress": 'input[name="currentResidenceAddress"]',
    "currentPhone": 'input[name="currentPhone"]',
    "localResidenceAddress": 'input[name="localResidenceAddress"]',
    "localPhone": 'input[name="localPhone"]',
    "facial_upload": '[ngf-select^="main.uploadFacialImage"]',
    "attach_upload": '[ngf-select^="main.uploadAttachments"]',
    "supp_type": 'md-select[name="selectedSupportedDocType"]',
    "supp_upload": '[ngf-select^="main.uploadSupportedAttachments"]',
    "duration_group": 'md-radio-group[name="duration"]',
    "arrivalDate": 'md-datepicker[name="arrivalDate"] input',
    "terms": 'md-checkbox[name="terms"]',
}


def log(msg: str):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def ddmmyyyy(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return d.strftime("%d/%m/%Y")


class ArmeniaFiller:
    def __init__(self, page: Page, record: dict, files: dict, step_mode: bool = False):
        self.page, self.r, self.files, self.step_mode = page, record, files, step_mode

    # ---------- low-level helpers ----------
    def safe_click(self, selector: str):
        loc = self.page.locator(selector).first
        text = (loc.inner_text(timeout=5000) or "").strip()
        if FORBIDDEN_CLICK.search(text):
            raise RuntimeError(f"Safety stop: refusing to click '{text}'")
        loc.click()

    def md_select(self, selector: str, option_text: str):
        p = self.page
        p.locator(selector).first.click()
        opts = p.locator(SEL["open_options"])
        opts.first.wait_for(state="visible", timeout=10000)
        target = opts.filter(has_text=re.compile(r"^\s*" + re.escape(option_text) + r"\s*$"))
        if target.count() == 0:
            p.keyboard.press("Escape")
            raise ValueError(f"Option {option_text!r} not found in {selector}")
        target.first.scroll_into_view_if_needed()
        target.first.click()
        p.locator(".md-select-menu-container.md-active").wait_for(state="detached", timeout=5000)

    def fill(self, selector: str, value: str):
        loc = self.page.locator(selector).first
        loc.fill("")
        loc.fill(value)
        loc.blur()

    def date(self, selector: str, iso: str):
        loc = self.page.locator(selector).first
        loc.fill("")
        loc.type(ddmmyyyy(iso), delay=20)
        loc.press("Tab")
        # close any datepicker pane left open
        self.page.keyboard.press("Escape")

    def radio_by_label(self, group_sel: str, label_regex: str):
        self.page.locator(f"{group_sel} md-radio-button").filter(
            has_text=re.compile(label_regex, re.I)).first.click()

    def upload(self, selector: str, path: str):
        with self.page.expect_file_chooser(timeout=10000) as fc:
            self.page.locator(selector).first.click()
        fc.value.set_files(path)

    def pause(self, what: str):
        if self.step_mode:
            input(f"\n>>> {what} - review the browser, then press Enter here to continue... ")

    def wait_until(self, cond, what: str, timeout_s: int = 1800, every_s: float = 1.5):
        log(what)
        t0 = time.time()
        while time.time() - t0 < timeout_s:
            try:
                if cond():
                    return True
            except Exception:
                pass
            time.sleep(every_s)
        raise TimeoutError(f"Timed out waiting: {what}")

    def find_page(self, url_part: str):
        for pg in self.page.context.pages:
            if url_part in pg.url:
                return pg
        return None

    # ---------- steps ----------
    def step1_eligibility(self):
        p, r = self.page, self.r
        log("Step 1/4: opening official eligibility page")
        p.goto(BASE + "/check-eligibility", wait_until="networkidle", timeout=90000)
        p.locator(SEL["purpose"]).wait_for(timeout=30000)
        self.md_select(SEL["purpose"], PURPOSES[r["trip"]["purpose"]])
        self.md_select(SEL["documentType"], r["passport"]["document_type"])
        self.md_select(SEL["country"], COUNTRIES["issuing_countries"][portal_code(r["passport"]["issuing_country"])])
        p.locator(SEL["email"]).wait_for(timeout=20000)
        self.fill(SEL["email"], r["contact"]["email"])
        p.locator(SEL["captcha"]).focus()
        print("\n" + "=" * 70)
        print(" VEO: type the CAPTCHA shown in the browser, then click NEXT.")
        print(f" The portal will e-mail a confirmation link to: {r['contact']['email']}")
        print("=" * 70)

        def done():
            body = p.inner_text("body")
            return ("confirmation email was sent" in body.lower()) or ("not eligible" in body.lower())
        self.wait_until(done, "Waiting for you to solve the captcha and click NEXT ...")
        body = p.inner_text("body").lower()
        if "not eligible" in body and "confirmation email was sent" not in body:
            raise RuntimeError("Portal says: NOT eligible for e-Visa with this passport/country. Stopping.")
        log("Portal accepted step 1 and sent the confirmation e-mail.")

    def wait_for_token_page(self, resume_link: str | None):
        if resume_link:
            self.page.goto(resume_link, wait_until="networkidle", timeout=90000)
        else:
            print("\n" + "=" * 70)
            print(" VEO: open the e-mail from the Armenian e-Visa system, COPY the CONFIRM")
            print(" link, and PASTE it into the address bar of THIS automation browser window.")
            print(" (Or restart later with:  --resume-link \"<the link>\")")
            print("=" * 70)
            self.wait_until(lambda: self.find_page("/request-details/") is not None,
                            "Waiting for the confirmation link to be opened in this browser ...")
            self.page = self.find_page("/request-details/")
            self.page.bring_to_front()
        self.page.locator(SEL["passportNr"]).wait_for(timeout=60000)
        log("Step 2/4: request-details form is open")

    def step2_request_details(self):
        p, r = self.page, self.r
        pp, pr, t = r["passport"], r["profile"], r["trip"]
        self.fill(SEL["passportNr"], pp["passport_number"])
        self.radio_by_label(SEL["sex_group"], r"^\s*male" if pp["sex"] == "M" else r"female")
        self.date(SEL["issuedOn"], pp["issue_date"])
        self.date(SEL["expiresOn"], pp["expiry_date"])
        self.fill(SEL["firstName"], pp["given_names"])
        self.fill(SEL["lastName"], pp["surname"])
        if pp.get("middle_name"):
            self.fill(SEL["middleName"], pp["middle_name"])
        self.date(SEL["birthDate"], pp["birth_date"])
        self.md_select(SEL["birthCountry"], COUNTRIES["birth_countries"][portal_code(pp["birth_country"])])
        self.fill(SEL["birthPlace"], pp["birth_place"])
        p.locator(SEL["offence_yes"] if pr["prior_offence"] == "yes" else SEL["offence_no"]).click()
        self.fill(SEL["occupation"], pr["occupation"])
        self.fill(SEL["currentResidenceAddress"], pr["current_address"])
        self.fill(SEL["currentPhone"], r["contact"]["phone"])
        self.fill(SEL["localResidenceAddress"], t["address_in_armenia"])
        self.fill(SEL["localPhone"], t["phone_in_armenia"])

        if self.files.get("facial_photo"):
            log("Uploading facial photo")
            self.upload(SEL["facial_upload"], self.files["facial_photo"])
            p.wait_for_timeout(2500)
        if self.files.get("passport_scan") and p.locator(SEL["attach_upload"]).count():
            log("Uploading passport scan")
            self.upload(SEL["attach_upload"], self.files["passport_scan"])
            p.wait_for_timeout(2500)
        for doc in self.files.get("supporting", []):
            log(f"Uploading supporting document: {doc['type']}")
            self.md_select(SEL["supp_type"], doc["type"])
            self.upload(SEL["supp_upload"], doc["path"])
            p.wait_for_timeout(2500)

        problems = p.locator("form .ng-invalid[name]").evaluate_all("els=>els.map(e=>e.getAttribute('name'))")
        if problems:
            log(f"Portal still marks these fields invalid: {problems} - fix them in the browser.")
        self.pause("Step 2 filled")
        self.safe_click(SEL["next"])
        try:
            p.wait_for_url(re.compile(r"/purpose-and-duration"), timeout=20000)
        except PWTimeout:
            self.wait_until(lambda: "/purpose-and-duration" in p.url,
                            "Portal did not advance (validation message or notice dialog?). "
                            "Fix it in the browser and click NEXT yourself ...")
        log("Step 3/4: purpose and duration")

    def step3_purpose_duration(self):
        p, t = self.page, self.r["trip"]
        p.locator(SEL["purpose"]).wait_for(timeout=30000)
        p.wait_for_load_state("networkidle")
        current = p.locator(SEL["purpose"]).inner_text().strip()
        if PURPOSES[t["purpose"]] not in current:
            self.md_select(SEL["purpose"], PURPOSES[t["purpose"]])
        self.radio_by_label(SEL["duration_group"], r"short" if t["duration"] == "SHORT" else r"long")
        self.date(SEL["arrivalDate"], t["arrival_date"])
        p.wait_for_timeout(1000)
        self.pause("Step 3 filled")
        self.safe_click(SEL["next"])
        try:
            p.wait_for_url(re.compile(r"/data-confirmation"), timeout=20000)
        except PWTimeout:
            self.wait_until(lambda: "/data-confirmation" in p.url,
                            "Portal did not advance - check the page and click NEXT yourself ...")

    def stop_at_confirmation(self):
        p = self.page
        p.locator(SEL["terms"]).wait_for(timeout=30000)
        p.locator(SEL["terms"]).scroll_into_view_if_needed()
        print("\n" + "=" * 70)
        print(" STOPPED at 'Data confirmation' (last page before payment).")
        print(" VEO: 1) check every value against the passport")
        print("      2) tick the Terms & Conditions box yourself")
        print("      3) click PROCEED TO PAYMENT and pay on e-payments.am yourself")
        print(" Nothing has been paid or submitted by this script.")
        print(" Close the browser window when you are finished.")
        print("=" * 70)


def run(record: dict, files: dict, *, profile_dir: Path, resume_link: str | None = None,
        step_mode: bool = False, browser_channel: str | None = None):
    with sync_playwright() as pw:
        kw = dict(headless=False, viewport={"width": 1280, "height": 900}, accept_downloads=True)
        if browser_channel:
            kw["channel"] = browser_channel
        ctx = pw.chromium.launch_persistent_context(str(profile_dir), **kw)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        f = ArmeniaFiller(page, record, files, step_mode=step_mode)
        try:
            if not resume_link:
                f.step1_eligibility()
            f.wait_for_token_page(resume_link)
            f.step2_request_details()
            f.step3_purpose_duration()
            f.stop_at_confirmation()
        except Exception as e:  # leave the browser open so Veo can finish by hand
            log(f"STOPPED with error: {e}")
            log("The browser stays open - you can continue manually.")
        # keep the browser open until the user closes it
        try:
            while ctx.pages:
                ctx.pages[0].wait_for_timeout(1000)
        except Exception:
            pass
        try:
            ctx.close()
        except Exception:
            pass
