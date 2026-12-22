"""Local web dashboard: http://127.0.0.1:8765  (bound to this computer only).

Run:  python -m dashboard.app
"""
from __future__ import annotations

import datetime as dt
import io
import logging
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from flask import (Flask, abort, flash, jsonify, redirect, render_template, request, send_file, session,
                   url_for)
from markupsafe import Markup

from autopilot import mrz as mrzmod
from autopilot.adapters import REGISTRY
from autopilot.client import new_record, validate_common
from autopilot.config import APP_DIR, DATA_DIR, load_config, open_store, setup_logging
from autopilot.rules import check_eligibility, load_rules, quote
from autopilot.store import STATUSES

from .i18n import t

log = logging.getLogger("dashboard")
MAX_UPLOAD = 25 * 1024 * 1024
ALLOWED_IMG = {".jpg", ".jpeg", ".png", ".bmp"}
ALLOWED_DOC = ALLOWED_IMG | {".pdf"}


def create_app(store=None, data_dir: Path = DATA_DIR, passphrase: str | None = None, launch_adapters=True):
    app = Flask(__name__)
    app.secret_key = secrets.token_hex(32)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD
    if store is None:
        store, _ = open_store(data_dir, passphrase)
    app.store = store
    app.data_dir = data_dir
    app.passphrase = passphrase
    removed = store.purge_expired()
    if removed:
        log.info("retention: auto-deleted %d expired documents", removed)

    @app.context_processor
    def inject():
        return {"t": lambda k: Markup(t(k)), "csrf": session.setdefault("csrf", secrets.token_hex(16)),
                "STATUSES": STATUSES, "adapters": REGISTRY}

    @app.before_request
    def csrf_check():
        if request.method == "POST" and not app.config.get("TESTING_NO_CSRF"):
            if request.form.get("csrf") != session.get("csrf"):
                abort(400, "CSRF token missing/invalid - reload the page")

    def form_to_record(rec: dict, f) -> dict:
        for section in ("passport", "contact", "residence", "profile", "trip"):
            for k in list(rec[section].keys()):
                key = f"{section}.{k}"
                if key in f:
                    v = f.get(key, "").strip()
                    if section == "passport" and k in ("surname", "given_names", "middle_name", "passport_number",
                                                       "nationality", "issuing_country", "birth_country", "sex",
                                                       "birth_place"):
                        v = v.upper()
                    if section in ("residence",) and k == "country":
                        v = v.upper()
                    if section == "profile" and k == "prior_offence":
                        v = v if v in ("yes", "no") else None
                    rec[section][k] = v
        return rec

    def save_upload(fs, allowed) -> Path | None:
        if not fs or not fs.filename:
            return None
        ext = Path(fs.filename).suffix.lower()
        if ext not in allowed:
            raise ValueError(f"File type {ext} not allowed")
        tmp = Path(tempfile.mkdtemp(prefix="va_in_")) / ("upload" + ext)
        fs.save(tmp)
        return tmp

    def cleanup(p: Path | None):
        if p:
            try:
                p.unlink(); p.parent.rmdir()
            except OSError:
                pass

    # ---------------- pages ----------------
    @app.get("/")
    def home():
        apps = store.applications()
        names = {c["id"]: c["name"] for c in store.list_clients()}
        counts = {s: sum(1 for a in apps if a["status"] == s) for s in STATUSES}
        return render_template("home.html", apps=apps, names=names, counts=counts)

    @app.get("/eligibility")
    def eligibility():
        nat = request.args.get("nat", "").upper()
        res = request.args.get("res", "SAU").upper()
        results = check_eligibility(nat, res, include_unverified=True) if nat else []
        return render_template("eligibility.html", nat=nat, res=res, results=results)

    @app.get("/clients")
    def clients():
        return render_template("clients.html", clients=store.list_clients())

    @app.post("/api/mrz")
    def api_mrz():
        tmp = None
        try:
            if request.form.get("mrz_text"):
                m = mrzmod.parse_td3(request.form["mrz_text"])
            else:
                tmp = save_upload(request.files.get("passport_image"), ALLOWED_IMG)
                if not tmp:
                    return jsonify({"error": "no image"}), 400
                m = mrzmod.read_mrz_from_image(str(tmp))
            m.pop("ocr_raw", None)
            return jsonify(m)
        except Exception as e:
            return jsonify({"error": str(e)}), 422
        finally:
            cleanup(tmp)            # passport image is NOT kept unless the client form is saved with consent

    @app.route("/clients/new", methods=["GET", "POST"])
    def client_new():
        rec = new_record()
        if request.method == "POST":
            rec = form_to_record(rec, request.form)
            if request.form.get("consent") != "yes":
                flash("Consent is required before saving any client data.", "error")
                return render_template("client_form.html", rec=rec, problems=[], new=True)
            rec["consent"] = {"given": True, "at": dt.datetime.now().isoformat(timespec="seconds"),
                              "how": request.form.get("consent_how", "") or "dashboard checkbox"}
            pimg = photo = None
            try:
                pimg = save_upload(request.files.get("passport_image"), ALLOWED_IMG | {".pdf"})
                photo = save_upload(request.files.get("facial_photo"), ALLOWED_IMG)
                store.save_client(rec)
                if pimg:
                    store.add_document(rec["id"], "passport", pimg)
                if photo:
                    store.add_document(rec["id"], "photo", photo)
            except ValueError as e:
                flash(str(e), "error")
                return render_template("client_form.html", rec=rec, problems=[], new=True)
            finally:
                cleanup(pimg); cleanup(photo)
            flash("Client saved (encrypted).", "ok")
            return redirect(url_for("client_view", cid=rec["id"]))
        return render_template("client_form.html", rec=rec, problems=[], new=True)

    @app.get("/clients/<cid>")
    def client_view(cid):
        rec = store.get_client(cid)
        elig = check_eligibility(rec["passport"]["nationality"], rec["residence"]["country"], include_unverified=True)
        return render_template("client_view.html", rec=rec, docs=store.documents(cid), elig=elig,
                               apps=store.applications(cid), problems=validate_common(rec),
                               fee_default=store.setting("service_fee_default"),
                               fee_cur=store.setting("service_currency"))

    @app.post("/clients/<cid>/edit")
    def client_edit(cid):
        rec = form_to_record(store.get_client(cid), request.form)
        try:
            store.save_client(rec)
            flash("Saved.", "ok")
        except ValueError as e:
            flash(str(e), "error")
        return redirect(url_for("client_view", cid=cid))

    @app.post("/clients/<cid>/docs")
    def client_doc(cid):
        tmp = None
        try:
            tmp = save_upload(request.files.get("file"), ALLOWED_DOC)
            if not tmp:
                flash("No file chosen", "error")
            else:
                store.add_document(cid, request.form.get("kind", "supporting"), tmp, request.form.get("label", ""))
                flash("Document stored encrypted.", "ok")
        except ValueError as e:
            flash(str(e), "error")
        finally:
            cleanup(tmp)
        return redirect(request.form.get("back") or url_for("client_view", cid=cid))

    @app.get("/clients/<cid>/docs/<name>")
    def client_doc_get(cid, name):
        if name not in {d["name"] for d in store.documents(cid)}:
            abort(404)
        data = store.read_document(cid, name)
        return send_file(io.BytesIO(data), download_name=name, as_attachment=True)

    @app.post("/clients/<cid>/delete")
    def client_delete(cid):
        if request.form.get("confirm") == "DELETE":
            store.delete_client(cid)
            flash("All data for this client was deleted.", "ok")
            return redirect(url_for("clients"))
        flash("Type DELETE to confirm.", "error")
        return redirect(url_for("client_view", cid=cid))

    @app.post("/clients/<cid>/apps")
    def app_create(cid):
        dest = request.form["destination"]
        rules = {d["id"]: d for d in load_rules()["destinations"]}
        if dest not in rules:
            abort(400)
        vt_idx = int(request.form.get("visa_type", 0))
        vt = rules[dest]["visa_types"][vt_idx]
        adapter = rules[dest].get("adapter") or ""
        app_id = store.create_application(cid, adapter or dest, vt["name"], vt.get("gov_fee"), vt.get("currency"),
                                          float(request.form.get("service_fee") or 0),
                                          request.form.get("service_currency") or "SAR")
        if dest == "armenia":
            rec = store.get_client(cid)
            rec["trip"]["duration"] = "LONG" if "120" in vt["name"] else "SHORT"
            store.save_client(rec)
        return redirect(url_for("app_view", app_id=app_id))

    @app.get("/apps/<int:app_id>")
    def app_view(app_id):
        a = store.application(app_id) or abort(404)
        rec = store.get_client(a["client_id"])
        adapter = REGISTRY.get(a["destination"])
        problems = adapter.validate(rec) if adapter else []
        q = quote(a["gov_fee"], a["gov_currency"], a["service_fee"], a["service_currency"])
        visas = [d for d in store.documents(a["client_id"]) if d["kind"] == "visa"]
        return render_template("app_view.html", a=a, rec=rec, adapter=adapter, problems=problems, q=q, visas=visas)

    @app.get("/apps/<int:app_id>/quote")
    def app_quote(app_id):
        a = store.application(app_id) or abort(404)
        rec = store.get_client(a["client_id"])
        q = quote(a["gov_fee"], a["gov_currency"], a["service_fee"], a["service_currency"])
        return render_template("quote.html", a=a, rec=rec, q=q, today=dt.date.today().isoformat())

    @app.post("/apps/<int:app_id>/status")
    def app_status(app_id):
        store.set_status(app_id, request.form["status"], request.form.get("note", ""))
        if request.form.get("portal_ref"):
            store.set_portal_ref(app_id, request.form["portal_ref"])
        return redirect(url_for("app_view", app_id=app_id))

    @app.post("/apps/<int:app_id>/start")
    def app_start(app_id):
        a = store.application(app_id) or abort(404)
        if a["destination"] not in REGISTRY:
            flash("No adapter for this destination - apply on the official portal by hand.", "error")
            return redirect(url_for("app_view", app_id=app_id))
        cmd = [sys.executable, "-m", "autopilot.runner", "--app-id", str(app_id)]
        if request.form.get("resume_link"):
            cmd += ["--resume-link", request.form["resume_link"]]
        if request.form.get("step"):
            cmd += ["--step"]
        env = dict(os.environ)
        if app.passphrase:
            env["VA_PASSPHRASE"] = app.passphrase     # child process only, never written to disk
        env["VA_DATA_DIR"] = str(app.data_dir)
        if launch_adapters:
            kw = {"creationflags": subprocess.CREATE_NEW_CONSOLE} if sys.platform == "win32" else {}
            subprocess.Popen(cmd, cwd=str(APP_DIR), env=env, **kw)
        store.audit("adapter.launch_requested", a["client_id"], " ".join(cmd[2:]))
        flash("Adapter started in a new window. Follow the instructions there.", "ok")
        return redirect(url_for("app_view", app_id=app_id))

    @app.post("/apps/<int:app_id>/visa")
    def app_visa(app_id):
        a = store.application(app_id) or abort(404)
        tmp = None
        try:
            tmp = save_upload(request.files.get("file"), ALLOWED_DOC)
            if tmp:
                store.add_document(a["client_id"], "visa", tmp, f"visa for application #{app_id}")
                if a["status"] not in ("approved",):
                    store.set_status(app_id, "approved", "issued visa attached")
                flash("Visa stored encrypted.", "ok")
        except ValueError as e:
            flash(str(e), "error")
        finally:
            cleanup(tmp)
        return redirect(url_for("app_view", app_id=app_id))

    @app.get("/audit")
    def audit():
        return render_template("audit.html", rows=store.audit_log())

    @app.route("/settings", methods=["GET", "POST"])
    def settings():
        if request.method == "POST":
            days = int(request.form.get("retention_days", 30))
            if not 1 <= days <= 3650:
                abort(400)
            store.set_setting("retention_days", days)
            store.set_setting("service_fee_default", float(request.form.get("service_fee_default", 0)))
            store.set_setting("service_currency", request.form.get("service_currency", "SAR")[:3].upper())
            n = store.purge_expired()
            flash(f"Saved. {n} expired document(s) deleted.", "ok")
        return render_template("settings.html", s={k: store.setting(k) for k in
                                                   ("retention_days", "service_fee_default", "service_currency")})

    @app.get("/service")
    def service():
        return send_file(APP_DIR / "service_page.html")

    return app


def main():
    setup_logging(DATA_DIR, "dashboard.log")
    cfg = load_config(DATA_DIR)
    passphrase = None
    if cfg["key_mode"] == "passphrase":
        passphrase = os.environ.get("VA_PASSPHRASE")
        if not passphrase:
            import getpass
            passphrase = getpass.getpass("Vault passphrase (min 8 chars; first run sets it): ")
    app = create_app(data_dir=DATA_DIR, passphrase=passphrase)
    url = f"http://{cfg['host']}:{cfg['port']}"
    print(f"\nGlobal Visa Autopilot dashboard: {url}  (only this computer can open it)\n")
    if not os.environ.get("VA_NO_BROWSER"):
        import threading, webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    try:
        from waitress import serve          # production-grade WSGI server (pure Python, works on Windows)
        serve(app, host="127.0.0.1", port=int(cfg["port"]), threads=4)
    except ImportError:
        app.run(host="127.0.0.1", port=int(cfg["port"]), debug=False)


if __name__ == "__main__":
    main()
