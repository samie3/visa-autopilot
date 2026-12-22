# Global Visa Autopilot

A private, local Windows app for preparing e-Visa applications **on official government portals only**.
It reads the client's passport, stores everything encrypted on your PC, shows which e-Visas the client can get
and the official fee, fills the official form, and **stops before payment**. You check, pay and submit.

> It never pays, never solves CAPTCHAs, never bypasses OTP / logins / identity checks, never stores card
> numbers, CVV, bank or portal passwords, and never promises approval.

---

## Install (one line)

Open **PowerShell** and paste:

```powershell
irm https://raw.githubusercontent.com/samie3/visa-autopilot/main/install.ps1 | iex
```


The installer does everything in one go: installs Python 3.12 and Tesseract OCR if missing (via winget),
downloads the app into `%USERPROFILE%\VisaAutopilot`, sets up its private Python environment and browser,
creates a **Visa Autopilot** Desktop shortcut, schedules the weekly portal check, and starts the app.

No GitHub yet? Unzip the project folder, then right-click inside it and run in PowerShell:
`powershell -ExecutionPolicy Bypass -File .\install.ps1`

**Update:** run the same one-line command again. Your client data is kept.

## Start

Double-click **Visa Autopilot** on the Desktop (or `run.bat` in the app folder).
The dashboard opens at **http://127.0.0.1:8765** (only your PC can open it). Keep the black window open while you work.

## Backup (important)

**Back up the whole `%USERPROFILE%\VisaAutopilot\data` folder regularly** (for example to a USB drive).
It holds the encrypted client records and their key. If it is lost, or your Windows account is lost
(the key is protected by Windows), the data cannot be recovered - by design.

## Daily workflow

1. **New client** - choose the passport photo page image and click **Read passport (MRZ)**. Check every value
   against the passport, fill in the rest (contact, residence/Iqama, trip), tick the **consent** box and save.
2. **Client page** - shows each destination (eligible / exempt / check portal / not eligible), the **government fee**,
   processing time, source link and check date. Pick one, enter **your service fee**, click **Create application + quote**.
3. **Application page** - fix anything listed under "Fix first", then **Start**. A browser opens the official portal.
4. When the visa is issued, download it from the portal and **attach the issued visa**. Update the status any time.

### Armenia (automated up to payment)
1. The script fills step 1 and waits at the CAPTCHA. **You type the CAPTCHA and click NEXT.**
2. The portal e-mails a confirmation link. **Copy the CONFIRM link and paste it into the automation browser's address bar**
   (or paste it in "Resume link" and press Start again).
3. The script fills the rest, uploads the photo and passport scan, and **stops on "Data confirmation"**.
   You check, tick Terms & Conditions, click PROCEED TO PAYMENT and pay.
* Arrival date must be within **55 days** of applying. Fees: US$8 (21 days) / US$39 (120 days).

### Other destinations (assisted mode)
Qatar Hayya A2, Azerbaijan, Ethiopia, Djibouti, Sri Lanka, Kenya, Thailand: the official portal opens with an
**Autopilot panel**. You log in / pass checks yourself; on each form page click **Autofill this page**.
It never clicks buttons and never touches payment, password, OTP or CAPTCHA fields.

## Maintenance

* **Portal re-check:** runs every Monday 09:00 automatically (read-only, submits nothing), or run
  `.venv\Scripts\python cli.py recheck`. Reports are saved in `data\recheck\`. If something is flagged,
  check that portal before using it.
* **Rules and prices:** `autopilot\data\rules.json` (official source, check date, confidence). Entries older than
  45 days are flagged **STALE**.
* **Logs:** `data\logs\`. Screenshots from adapter errors: `data\screenshots\`.
* **Command line:** `.venv\Scripts\python cli.py --help`

## Security and privacy

* Records and documents are encrypted (Fernet) in `data\clients\`; saving requires the client's consent.
* Card numbers, CVV, IBAN, passwords and OTPs are refused.
* Documents auto-delete after the retention period (Settings, default 30 days).
* The dashboard listens on 127.0.0.1 only and uses CSRF tokens on every form.

## Business notes

* Show the government fee and your service fee separately. Never guarantee approval.
* Saudi freelance permits (freelance.sa) are for Saudi nationals; non-Saudis need a MISA licence or a sponsor.
* `service_page.html` is a client-facing page (English + Arabic). Put your contact details in it.

## Troubleshooting

* "No MRZ found" - use a flat, sharp, well-lit photo of the photo page, or type the two MRZ lines.
* Armenia "date out of range" - arrival must be within 55 days.
* Portal layout changed - run the portal re-check; the adapter stops and leaves the browser open so you can finish by hand.
* App does not start - run the install command again; details are in `data\logs\dashboard.log`.
