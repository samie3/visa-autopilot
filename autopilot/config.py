"""App configuration (data/config.json) and logging setup."""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("VA_DATA_DIR", APP_DIR / "data"))
DEFAULTS = {"key_mode": "dpapi" if sys.platform == "win32" else "passphrase", "host": "127.0.0.1", "port": 8765}


def load_config(data_dir: Path = DATA_DIR) -> dict:
    data_dir.mkdir(parents=True, exist_ok=True)
    f = data_dir / "config.json"
    cfg = dict(DEFAULTS)
    if f.exists():
        cfg.update(json.loads(f.read_text(encoding="utf-8")))
    else:
        f.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return cfg


def setup_logging(data_dir: Path = DATA_DIR, name: str = "autopilot.log") -> Path:
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / name
    root = logging.getLogger()
    if not any(isinstance(h, logging.handlers.RotatingFileHandler) for h in root.handlers):
        fh = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(fh)
        sh = logging.StreamHandler()
        sh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        root.addHandler(sh)
        root.setLevel(logging.INFO)
    return path


def open_store(data_dir: Path = DATA_DIR, passphrase: str | None = None):
    from .store import Store
    from .vault import Vault
    cfg = load_config(data_dir)
    vault = Vault(data_dir, passphrase=passphrase, key_mode=cfg["key_mode"])
    return Store(vault), cfg
