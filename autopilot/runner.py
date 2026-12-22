"""Run one application's adapter:  python -m autopilot.runner --app-id 3 [--resume-link URL] [--step]

Launched by the dashboard's "Start application" button (or by hand). Decrypted documents are copied to a
temp folder only for the upload and deleted afterwards.
"""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
import tempfile
from pathlib import Path

from .adapters import get_adapter
from .adapters.base import RunContext
from .config import DATA_DIR, open_store, setup_logging

log = logging.getLogger("autopilot.runner")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-id", type=int, required=True)
    ap.add_argument("--resume-link")
    ap.add_argument("--step", action="store_true")
    ap.add_argument("--force", action="store_true", help="run even if validation finds problems")
    ap.add_argument("--channel", help="browser channel, e.g. msedge or chrome")
    a = ap.parse_args(argv)
    setup_logging(DATA_DIR)
    store, cfg = open_store(DATA_DIR)
    app = store.application(a.app_id)
    if not app:
        sys.exit(f"application {a.app_id} not found")
    adapter = get_adapter(app["destination"])
    rec = store.get_client(app["client_id"])
    probs = adapter.validate(rec)
    if probs and not a.force:
        store.set_status(a.app_id, "error", "Validation: " + "; ".join(probs), actor="runner")
        print("Fix these first:\n  - " + "\n  - ".join(probs))
        input("Press Enter to close...")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="va_upload_"))
    try:
        d = rec["documents"]
        files = {"supporting": []}
        if d.get("facial_photo"):
            files["facial_photo"] = str(store.vault.export_document(rec["id"], d["facial_photo"], tmp))
        if d.get("passport_scan"):
            files["passport_scan"] = str(store.vault.export_document(rec["id"], d["passport_scan"], tmp))
        for s in d.get("supporting", []):
            files["supporting"].append({"type": s["type"],
                                        "path": str(store.vault.export_document(rec["id"], s["file"], tmp))})
        store.audit("adapter.start", rec["id"], f"#{a.app_id} {adapter.id}", actor="runner")
        store.set_status(a.app_id, "in_progress", f"{adapter.name} started", actor="runner")
        ctx = RunContext(profile_dir=DATA_DIR / "browser-profile" / adapter.id,
                         screenshots_dir=DATA_DIR / "screenshots", files=files, resume_link=a.resume_link,
                         step_mode=a.step, browser_channel=a.channel,
                         on_status=lambda st, note: store.set_status(a.app_id, st, note, actor="adapter"))
        ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        result = adapter.run(rec, ctx)
        store.audit("adapter.end", rec["id"], f"#{a.app_id} {adapter.id} -> {result}", actor="runner")
    except Exception as e:
        log.exception("runner failed")
        store.set_status(a.app_id, "error", f"runner crashed: {e}", actor="runner")
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
