"""Key management for the encrypted vault.

Two modes (set in data/config.json -> "key_mode"):
  * "dpapi"      - Windows only. A random 256-bit key is generated once and stored in data/key.dpapi,
                   protected by Windows DPAPI (CryptProtectData, current user). No passphrase to type;
                   the file is useless on another PC or another Windows account.
  * "passphrase" - key derived from a passphrase with scrypt (salt in data/vault.salt). Works everywhere.
"""
from __future__ import annotations

import base64
import ctypes
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


def passphrase_key(root: Path, passphrase: str) -> bytes:
    if not passphrase or len(passphrase) < 8:
        raise ValueError("Vault passphrase must be at least 8 characters")
    root.mkdir(parents=True, exist_ok=True)
    salt_file = root / "vault.salt"
    if not salt_file.exists():
        salt_file.write_bytes(os.urandom(16))
    raw = Scrypt(salt=salt_file.read_bytes(), length=32, n=2**15, r=8, p=1).derive(passphrase.encode())
    return base64.urlsafe_b64encode(raw)


# ---------------- Windows DPAPI via ctypes (no extra packages) ----------------
class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise RuntimeError("DPAPI is only available on Windows - use key_mode 'passphrase'")
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _BLOB()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(blob_in), None if not protect else "GlobalVisaAutopilot", None, None, None, 0x1,
            ctypes.byref(blob_out))
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def dpapi_key(root: Path) -> bytes:
    root.mkdir(parents=True, exist_ok=True)
    f = root / "key.dpapi"
    if not f.exists():
        f.write_bytes(_dpapi(Fernet.generate_key(), protect=True))
    return _dpapi(f.read_bytes(), protect=False)


def check_or_create_canary(root: Path, key: bytes) -> None:
    canary = root / "vault.check"
    fer = Fernet(key)
    if canary.exists():
        try:
            fer.decrypt(canary.read_bytes())
        except InvalidToken:
            raise ValueError("Wrong vault passphrase / key") from None
    else:
        canary.write_bytes(fer.encrypt(b"ok"))


def get_key(root: Path, mode: str = "passphrase", passphrase: str | None = None) -> bytes:
    root = Path(root)
    if mode == "dpapi":
        key = dpapi_key(root)
    else:
        if passphrase is None:
            passphrase = os.environ.get("VA_PASSPHRASE")
        if passphrase is None:
            import getpass
            passphrase = getpass.getpass("Vault passphrase: ")
        key = passphrase_key(root, passphrase)
    check_or_create_canary(root, key)
    return key
