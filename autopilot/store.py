"""SQLite index + audit log + retention, on top of the encrypted Vault.

Personal data (client record, documents) lives ONLY encrypted in the vault.
SQLite keeps: application status/prices, document metadata (names, expiry), audit trail, settings.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import sqlite3
from pathlib import Path

from .vault import Vault

log = logging.getLogger("autopilot.store")

STATUSES = ["draft", "in_progress", "filled_awaiting_payment", "submitted", "approved", "rejected", "error", "cancelled"]
DEFAULT_SETTINGS = {"retention_days": 30, "service_fee_default": 100, "service_currency": "SAR",
                    "key_mode": "passphrase"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients(id TEXT PRIMARY KEY, created TEXT, consent_at TEXT, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY AUTOINCREMENT, client_id TEXT, kind TEXT, name TEXT,
    label TEXT, created TEXT, delete_after TEXT, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY AUTOINCREMENT, client_id TEXT, destination TEXT,
    visa_type TEXT, status TEXT, gov_fee REAL, gov_currency TEXT, service_fee REAL, service_currency TEXT,
    portal_ref TEXT, created TEXT, updated TEXT, notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, action TEXT,
    client_id TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
"""


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, vault: Vault, db_path: Path | None = None):
        self.vault = vault
        self.db_path = Path(db_path or vault.root / "autopilot.db")
        self.db = sqlite3.connect(self.db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    # ---------- settings ----------
    def setting(self, k: str):
        row = self.db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
        return json.loads(row["v"]) if row else DEFAULT_SETTINGS.get(k)

    def set_setting(self, k: str, v, actor="veo"):
        self.db.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (k, json.dumps(v)))
        self.db.commit()
        self.audit("settings.change", detail=f"{k}={v}", actor=actor)

    # ---------- audit ----------
    def audit(self, action: str, client_id: str | None = None, detail: str = "", actor: str = "veo"):
        self.db.execute("INSERT INTO audit(ts,actor,action,client_id,detail) VALUES(?,?,?,?,?)",
                        (now(), actor, action, client_id, detail[:500]))
        self.db.commit()
        log.info("audit %s %s %s", action, client_id or "", detail[:120])

    def audit_log(self, limit=300):
        return self.db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    # ---------- clients ----------
    def save_client(self, record: dict, actor="veo") -> str:
        new = self.db.execute("SELECT 1 FROM clients WHERE id=?", (record["id"],)).fetchone() is None
        self.vault.save_record(record)        # enforces consent + no card data
        self.db.execute("INSERT OR REPLACE INTO clients(id,created,consent_at,deleted) VALUES(?,?,?,0)",
                        (record["id"], record.get("created") or now(), record["consent"].get("at")))
        self.db.commit()
        self.audit("client.create" if new else "client.update", record["id"], actor=actor)
        return record["id"]

    def get_client(self, cid: str) -> dict:
        from .client import ensure_schema
        return ensure_schema(self.vault.load_record(cid))

    def list_clients(self):
        out = []
        for row in self.db.execute("SELECT * FROM clients WHERE deleted=0 ORDER BY created DESC"):
            try:
                r = self.vault.load_record(row["id"])
                out.append({"id": row["id"], "name": f'{r["passport"]["given_names"]} {r["passport"]["surname"]}',
                            "nationality": r["passport"]["nationality"], "created": row["created"]})
            except Exception as e:
                out.append({"id": row["id"], "name": f"(unreadable: {e.__class__.__name__})", "nationality": "",
                            "created": row["created"]})
        return out

    def delete_client(self, cid: str, actor="veo"):
        self.vault.purge_client(cid)
        self.db.execute("UPDATE clients SET deleted=1 WHERE id=?", (cid,))
        self.db.execute("UPDATE documents SET deleted=1 WHERE client_id=?", (cid,))
        self.db.commit()
        self.audit("client.delete_all_data", cid, actor=actor)

    # ---------- documents ----------
    def add_document(self, cid: str, kind: str, src: Path, label: str = "", actor="veo") -> str:
        kind = kind if kind in ("photo", "passport", "supporting", "visa") else "supporting"
        n = self.db.execute("SELECT COUNT(*) c FROM documents WHERE client_id=?", (cid,)).fetchone()["c"] + 1
        name = f"{kind}_{n}{Path(src).suffix.lower() or '.bin'}"
        self.vault.add_document(cid, src, name)
        days = int(self.setting("retention_days"))
        delete_after = (dt.date.today() + dt.timedelta(days=days)).isoformat()
        self.db.execute("INSERT INTO documents(client_id,kind,name,label,created,delete_after) VALUES(?,?,?,?,?,?)",
                        (cid, kind, name, label, now(), delete_after))
        self.db.commit()
        rec = self.get_client(cid)
        if kind == "photo":
            rec["documents"]["facial_photo"] = name
        elif kind == "passport":
            rec["documents"]["passport_scan"] = name
        elif kind == "supporting":
            rec["documents"]["supporting"].append({"type": label or "Other", "file": name})
        self.vault.save_record(rec)
        self.audit("document.add", cid, f"{kind} {name} delete_after={delete_after}", actor=actor)
        return name

    def documents(self, cid: str):
        return self.db.execute("SELECT * FROM documents WHERE client_id=? AND deleted=0 ORDER BY id", (cid,)).fetchall()

    def read_document(self, cid: str, name: str, actor="veo") -> bytes:
        self.audit("document.read", cid, name, actor=actor)
        return self.vault.read_document(cid, name)

    def purge_expired(self, today: dt.date | None = None, actor="retention") -> int:
        today = (today or dt.date.today()).isoformat()
        rows = self.db.execute("SELECT * FROM documents WHERE deleted=0 AND delete_after < ?", (today,)).fetchall()
        for d in rows:
            self.vault.delete_document(d["client_id"], d["name"])
            self.db.execute("UPDATE documents SET deleted=1 WHERE id=?", (d["id"],))
            try:
                rec = self.get_client(d["client_id"])
                docs = rec["documents"]
                for k in ("facial_photo", "passport_scan"):
                    if docs.get(k) == d["name"]:
                        docs[k] = ""
                docs["supporting"] = [s for s in docs["supporting"] if s["file"] != d["name"]]
                self.vault.save_record(rec)
            except Exception:
                pass
            self.audit("document.auto_delete", d["client_id"], d["name"], actor=actor)
        self.db.commit()
        return len(rows)

    # ---------- applications ----------
    def create_application(self, cid, destination, visa_type, gov_fee, gov_currency, service_fee, service_currency,
                           actor="veo") -> int:
        cur = self.db.execute(
            "INSERT INTO applications(client_id,destination,visa_type,status,gov_fee,gov_currency,service_fee,"
            "service_currency,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (cid, destination, visa_type, "draft", gov_fee, gov_currency, service_fee, service_currency, now(), now()))
        self.db.commit()
        self.audit("application.create", cid, f"#{cur.lastrowid} {destination} {visa_type}", actor=actor)
        return cur.lastrowid

    def set_status(self, app_id: int, status: str, note: str = "", actor="veo"):
        if status not in STATUSES:
            raise ValueError(f"bad status {status}")
        row = self.application(app_id)
        notes = (row["notes"] or "") + (f"\n{now()} [{status}] {note}" if note or status else "")
        self.db.execute("UPDATE applications SET status=?, updated=?, notes=? WHERE id=?", (status, now(), notes, app_id))
        self.db.commit()
        self.audit("application.status", row["client_id"], f"#{app_id} -> {status} {note}", actor=actor)

    def set_portal_ref(self, app_id: int, ref: str, actor="veo"):
        self.db.execute("UPDATE applications SET portal_ref=?, updated=? WHERE id=?", (ref, now(), app_id))
        self.db.commit()
        self.audit("application.portal_ref", self.application(app_id)["client_id"], f"#{app_id} {ref}", actor=actor)

    def application(self, app_id: int):
        return self.db.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone()

    def applications(self, cid: str | None = None):
        if cid:
            return self.db.execute("SELECT * FROM applications WHERE client_id=? ORDER BY id DESC", (cid,)).fetchall()
        return self.db.execute("SELECT * FROM applications ORDER BY updated DESC").fetchall()
