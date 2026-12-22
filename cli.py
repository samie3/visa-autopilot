#!/usr/bin/env python3
"""Global Visa Autopilot - command line (same encrypted data as the dashboard).

  python cli.py new --image passport.jpg [--photo me.jpg]   # OCR MRZ -> review -> consent -> save
  python cli.py new --mrz-text "LINE1\\nLINE2"
  python cli.py list | show ID | edit ID | check ID [--dest armenia]
  python cli.py add-doc ID --kind photo|passport|supporting --file X [--type "Resident permit"]
  python cli.py eligible PAK [--res SAU]
  python cli.py apply ID --dest armenia [--service-fee 100] [--resume-link URL] [--step]
  python cli.py purge-expired
  python cli.py recheck                                           # read-only portal change check
  python cli.py delete ID
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from autopilot import mrz as mrzmod
from autopilot.adapters import REGISTRY
from autopilot.client import interactive_edit, new_record, ensure_schema
from autopilot.config import DATA_DIR, open_store, setup_logging
from autopilot.rules import check_eligibility, load_rules


def ask_consent(rec, assume_yes):
    if rec["consent"]["given"]:
        return
    print("\nCONSENT: client agrees their passport data/documents are stored encrypted on this PC,")
    print("used only for their visa application, and deleted after the retention period?")
    if not (assume_yes or input("Type YES to record consent: ").strip().upper() == "YES"):
        sys.exit("No consent - nothing saved.")
    how = "cli --yes" if assume_yes else (input("How was consent given? ").strip() or "verbal")
    rec["consent"] = {"given": True, "at": dt.datetime.now().isoformat(timespec="seconds"), "how": how}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Global Visa Autopilot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("new"); s.add_argument("--image"); s.add_argument("--photo"); s.add_argument("--mrz-text")
    s.add_argument("--json"); s.add_argument("--no-edit", action="store_true"); s.add_argument("--yes", action="store_true")
    for n in ("show", "edit", "delete"):
        sub.add_parser(n).add_argument("client_id")
    s = sub.add_parser("check"); s.add_argument("client_id"); s.add_argument("--dest", default="armenia")
    sub.add_parser("list"); sub.add_parser("purge-expired"); sub.add_parser("recheck")
    s = sub.add_parser("add-doc"); s.add_argument("client_id"); s.add_argument("--kind", required=True,
                                                                               choices=["photo", "passport", "supporting", "visa"])
    s.add_argument("--file", required=True); s.add_argument("--type", default="")
    s = sub.add_parser("eligible"); s.add_argument("nationality"); s.add_argument("--res", default="SAU")
    s = sub.add_parser("apply"); s.add_argument("client_id"); s.add_argument("--dest", required=True)
    s.add_argument("--visa-type", type=int, default=0); s.add_argument("--service-fee", type=float)
    s.add_argument("--resume-link"); s.add_argument("--step", action="store_true"); s.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    setup_logging(DATA_DIR, "cli.log")

    if a.cmd == "recheck":
        from autopilot import recheck
        return recheck.main()

    if a.cmd == "eligible":
        for r in check_eligibility(a.nationality, a.res, include_unverified=True):
            fees = ", ".join(f"{v['gov_fee'] if v['gov_fee'] is not None else '?'} {v['currency'] or ''}" for v in r["visa_types"])
            print(f"{r['status']:13} {r['name']:38} {fees:22} [{r['confidence']} {r['checked_on']}] adapter={r['adapter_status']}")
        return 0

    store, cfg = open_store(DATA_DIR)
    if a.cmd == "new":
        if a.json:
            rec = ensure_schema(json.loads(Path(a.json).read_text(encoding="utf-8")))
            rec.pop("_WARNING", None)
        else:
            m = mrzmod.read_mrz_from_image(a.image) if a.image else mrzmod.parse_td3(a.mrz_text.replace("\\n", "\n"))
            print(json.dumps({k: v for k, v in m.items() if k != "ocr_raw"}, indent=1))
            if not m.get("valid"):
                print("!! MRZ check digits FAILED - correct the values by hand below.")
            rec = new_record(m)
        if not a.no_edit:
            rec = interactive_edit(rec)
        ask_consent(rec, a.yes)
        store.save_client(rec, actor="cli")
        if a.image:
            store.add_document(rec["id"], "passport", Path(a.image), actor="cli")
        if a.photo:
            store.add_document(rec["id"], "photo", Path(a.photo), actor="cli")
        print("Saved", rec["id"])
    elif a.cmd == "list":
        for c in store.list_clients():
            print(c["id"], c["name"], c["nationality"])
    elif a.cmd == "show":
        print(json.dumps(store.get_client(a.client_id), indent=1, ensure_ascii=False))
    elif a.cmd == "edit":
        store.save_client(interactive_edit(store.get_client(a.client_id)), actor="cli")
    elif a.cmd == "check":
        probs = REGISTRY[a.dest].validate(store.get_client(a.client_id))
        print("READY" if not probs else "Fix:\n  - " + "\n  - ".join(probs))
        return 0 if not probs else 1
    elif a.cmd == "add-doc":
        print("added", store.add_document(a.client_id, a.kind, Path(a.file), a.type, actor="cli"))
    elif a.cmd == "purge-expired":
        print("deleted", store.purge_expired(), "expired document(s)")
    elif a.cmd == "delete":
        if input(f"Delete ALL data for {a.client_id}? type DELETE: ").strip() == "DELETE":
            store.delete_client(a.client_id, actor="cli")
    elif a.cmd == "apply":
        d = {x["id"]: x for x in load_rules()["destinations"]}
        key = next((k for k, v in d.items() if v.get("adapter") == a.dest or k == a.dest), None)
        if not key or a.dest not in REGISTRY:
            sys.exit(f"No adapter for {a.dest}. Adapters: {', '.join(REGISTRY)}")
        vt = d[key]["visa_types"][a.visa_type]
        fee = a.service_fee if a.service_fee is not None else store.setting("service_fee_default")
        app_id = store.create_application(a.client_id, a.dest, vt["name"], vt.get("gov_fee"), vt.get("currency"),
                                          fee, store.setting("service_currency"), actor="cli")
        from autopilot import runner
        args = ["--app-id", str(app_id)] + (["--resume-link", a.resume_link] if a.resume_link else []) \
            + (["--step"] if a.step else []) + (["--force"] if a.force else [])
        return runner.main(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
