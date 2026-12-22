"""Passport MRZ (ICAO 9303 TD3, 2 x 44 chars) reading and validation.

- read_mrz_from_image(): OCR with PassportEye (open source, uses Tesseract).
- parse_td3(): pure-Python parser with check-digit validation. Works on OCR
  output or on MRZ text typed in by hand (manual correction path).
"""
from __future__ import annotations

import datetime as _dt
import re

_WEIGHTS = (7, 3, 1)


def _char_value(c: str) -> int:
    if c.isdigit():
        return int(c)
    if "A" <= c <= "Z":
        return ord(c) - 55
    if c == "<":
        return 0
    raise ValueError(f"invalid MRZ char {c!r}")


def check_digit(data: str) -> str:
    return str(sum(_char_value(c) * _WEIGHTS[i % 3] for i, c in enumerate(data)) % 10)


def _yymmdd(s: str, *, future: bool) -> str | None:
    """YYMMDD -> ISO date. Birth dates go to the past century if needed; expiry dates forward."""
    if not re.fullmatch(r"\d{6}", s):
        return None
    yy, mm, dd = int(s[:2]), int(s[2:4]), int(s[4:])
    this = _dt.date.today().year % 100
    if future:
        year = 2000 + yy if yy < 70 else 1900 + yy
    else:
        year = 2000 + yy if yy <= this else 1900 + yy
    try:
        return _dt.date(year, mm, dd).isoformat()
    except ValueError:
        return None


def normalise_lines(text: str) -> list[str]:
    lines = [re.sub(r"\s+", "", ln).upper() for ln in text.splitlines()]
    lines = [ln for ln in lines if len(ln) >= 30]
    # Common OCR confusions in filler areas
    lines = [ln.replace("«", "<").replace("‹", "<") for ln in lines]
    return lines[-2:] if len(lines) >= 2 else lines


def parse_td3(text: str) -> dict:
    """Parse a TD3 passport MRZ. Returns dict with fields + 'checks' + 'valid'."""
    lines = normalise_lines(text)
    if len(lines) != 2:
        raise ValueError("Expected 2 MRZ lines, got %d" % len(lines))
    l1, l2 = (ln.ljust(44, "<")[:44] for ln in lines)
    if l1[0] != "P":
        raise ValueError("Line 1 does not start with 'P' (not a passport TD3 MRZ)")

    names = l1[5:44].split("<<", 1)
    surname = names[0].replace("<", " ").strip()
    given = names[1].replace("<", " ").strip() if len(names) > 1 else ""
    given = re.sub(r"\s+", " ", given)

    number, number_cd = l2[0:9], l2[9]
    nationality = l2[10:13].replace("<", "")
    dob, dob_cd = l2[13:19], l2[19]
    sex = l2[20]
    exp, exp_cd = l2[21:27], l2[27]
    personal, personal_cd = l2[28:42], l2[42]
    final_cd = l2[43]

    checks = {
        "passport_number": check_digit(number) == number_cd,
        "birth_date": check_digit(dob) == dob_cd,
        "expiry_date": check_digit(exp) == exp_cd,
        "personal_number": (personal_cd in "<0" and personal.strip("<") == "")
        or check_digit(personal) == personal_cd,
        "final": check_digit(number + number_cd + dob + dob_cd + exp + exp_cd + personal + personal_cd) == final_cd,
    }
    return {
        "document_type": l1[0:2].replace("<", ""),
        "issuing_country": l1[2:5].replace("<", ""),
        "surname": surname,
        "given_names": given,
        "passport_number": number.replace("<", ""),
        "nationality": nationality,
        "birth_date": _yymmdd(dob, future=False),
        "sex": {"M": "M", "F": "F"}.get(sex, "X"),
        "expiry_date": _yymmdd(exp, future=True),
        "personal_number": personal.replace("<", ""),
        "mrz_lines": [l1, l2],
        "checks": checks,
        "valid": all(checks.values()),
    }


def _windows_tesseract_hint():
    """Use the standard Windows install folder if tesseract is not on PATH."""
    import os, shutil
    if shutil.which("tesseract"):
        return
    for cand in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
        if os.path.exists(cand):
            from pytesseract import pytesseract as _pt
            _pt.tesseract_cmd = cand
            return


def read_mrz_from_image(path: str) -> dict:
    """OCR the MRZ from a passport photo/scan using PassportEye, then validate it."""
    try:
        from passporteye import read_mrz
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("PassportEye not installed: pip install passporteye") from e
    _windows_tesseract_hint()
    mrz = read_mrz(path, save_roi=False)
    if mrz is None:
        raise ValueError(
            "No MRZ found in image. Use a sharper, flat, well-lit photo of the photo page, "
            "or type the two MRZ lines manually (cli.py new --mrz-text)."
        )
    raw = mrz.aux.get("text", "") if hasattr(mrz, "aux") else ""
    try:
        result = parse_td3(raw)
    except ValueError:
        # Fall back to PassportEye's own field split
        d = mrz.to_dict()
        result = {
            "document_type": d.get("type", "").replace("<", ""),
            "issuing_country": d.get("country", ""),
            "surname": d.get("surname", "").strip(),
            "given_names": d.get("names", "").strip(),
            "passport_number": d.get("number", "").replace("<", ""),
            "nationality": d.get("nationality", ""),
            "birth_date": _yymmdd(d.get("date_of_birth", ""), future=False),
            "sex": d.get("sex", "X"),
            "expiry_date": _yymmdd(d.get("expiration_date", ""), future=True),
            "personal_number": d.get("personal_number", "").replace("<", ""),
            "mrz_lines": raw.splitlines(),
            "checks": {"passporteye_valid_score": d.get("valid_score")},
            "valid": bool(d.get("valid_score", 0) == 100),
        }
    result["ocr_raw"] = raw
    return result
