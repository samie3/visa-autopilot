"""Encrypted local storage for client records and documents.

- AES-based Fernet (cryptography) with a key derived from Veo's passphrase via scrypt.
- Nothing is written unencrypted except a random salt file.
- No card numbers / CVV / bank or portal passwords are ever stored: save() rejects them.
- Records are only saved when the client's consent flag is set.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

DEFAULT_DIR = Path(os.environ.get("VA_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))

_FORBIDDEN_KEYS = re.compile(r"card|cvv|cvc|iban|bank|password|passcode|pin\b|otp", re.I)
_CARD_NUMBER = re.compile(r"\b(?:\d[ -]?){13,19}\b")


class ConsentError(RuntimeError):
    pass


class Vault:
    def __init__(self, root: Path | str = DEFAULT_DIR, passphrase: str | None = None, key: bytes | None = None,
                 key_mode: str = "passphrase"):
        from .security import get_key
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        if key is None:
            key = get_key(self.root, key_mode, passphrase)
        self.key = key
        self._f = Fernet(key)

    def encrypt(self, data: bytes) -> bytes:
        return self._f.encrypt(data)

    def decrypt(self, data: bytes) -> bytes:
        return self._f.decrypt(data)

    def client_dir(self, client_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", client_id):
            raise ValueError("bad client id")
        return self.root / "clients" / client_id

    @staticmethod
    def _reject_sensitive(obj, path="record"):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if _FORBIDDEN_KEYS.search(str(k)):
                    raise ValueError(f"Refusing to store sensitive field '{path}.{k}' (cards/passwords/OTP are never stored)")
                Vault._reject_sensitive(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                Vault._reject_sensitive(v, f"{path}[{i}]")
        elif isinstance(obj, str) and _CARD_NUMBER.search(obj.replace("+", "x")):
            digits = re.sub(r"\D", "", obj)
            if 13 <= len(digits) <= 19 and _luhn(digits):
                raise ValueError(f"'{path}' looks like a payment card number - not stored")

    def save_record(self, record: dict) -> Path:
        if not (record.get("consent") or {}).get("given"):
            raise ConsentError("Client consent not recorded - refusing to store personal data")
        self._reject_sensitive(record)
        d = self.client_dir(record["id"])
        (d / "docs").mkdir(parents=True, exist_ok=True)
        p = d / "record.json.enc"
        p.write_bytes(self._f.encrypt(json.dumps(record, ensure_ascii=False, indent=1).encode()))
        return p

    def load_record(self, client_id: str) -> dict:
        p = self.client_dir(client_id) / "record.json.enc"
        return json.loads(self._f.decrypt(p.read_bytes()))

    def list_clients(self) -> list[str]:
        base = self.root / "clients"
        return sorted(x.name for x in base.iterdir() if (x / "record.json.enc").exists()) if base.exists() else []

    def add_document(self, client_id: str, src: str | Path, name: str | None = None) -> str:
        rec = self.load_record(client_id)  # also enforces existence/consent
        if not rec["consent"]["given"]:
            raise ConsentError("no consent")
        src = Path(src)
        name = name or src.name
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            raise ValueError("bad document name")
        out = self.client_dir(client_id) / "docs" / (name + ".enc")
        out.write_bytes(self._f.encrypt(src.read_bytes()))
        return name

    def document_path(self, client_id: str, name: str) -> Path:
        return self.client_dir(client_id) / "docs" / (name + ".enc")

    def read_document(self, client_id: str, name: str) -> bytes:
        return self._f.decrypt(self.document_path(client_id, name).read_bytes())

    def delete_document(self, client_id: str, name: str) -> bool:
        p = self.document_path(client_id, name)
        if p.exists():
            p.unlink()
            return True
        return False

    def export_document(self, client_id: str, name: str, dest_dir: str | Path | None = None) -> Path:
        """Decrypt a document to a temp folder (for uploading). Caller should delete it after use."""
        data = self._f.decrypt((self.client_dir(client_id) / "docs" / (name + ".enc")).read_bytes())
        dest_dir = Path(dest_dir or tempfile.mkdtemp(prefix="va_"))
        out = dest_dir / name
        out.write_bytes(data)
        return out

    def purge_client(self, client_id: str):
        """Delete everything stored for a client (use when the job is done / consent withdrawn)."""
        shutil.rmtree(self.client_dir(client_id), ignore_errors=True)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0
