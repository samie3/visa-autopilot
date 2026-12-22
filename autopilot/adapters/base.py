"""Destination adapter contract.

Every adapter:
  * opens the OFFICIAL portal in a visible browser,
  * fills what it can from the shared client record,
  * hands CAPTCHA / OTP / login / identity checks to the human,
  * STOPS before payment. Never clicks pay/submit, never stores card data.
"""
from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

log = logging.getLogger("autopilot.adapters")


@dataclass
class RunContext:
    profile_dir: Path
    screenshots_dir: Path
    files: dict = field(default_factory=dict)       # decrypted temp copies: facial_photo, passport_scan, supporting[]
    resume_link: str | None = None
    step_mode: bool = False
    headless: bool = False                            # only for tests; real runs are always visible
    browser_channel: str | None = None
    on_status: Callable[[str, str], None] = lambda status, note: None   # ("filled_awaiting_payment", note)


class Adapter:
    id: str = ""
    name: str = ""
    portal: str = ""
    start_url: str = ""
    status: str = "assisted_unverified"     # or "verified_dry_run"
    human_steps: list[str] = []
    notes: str = ""

    def validate(self, record: dict) -> list[str]:
        """Return problems that must be fixed before running."""
        from ..client import validate_common
        return validate_common(record)

    def run(self, record: dict, ctx: RunContext) -> str:
        raise NotImplementedError

    # helpers
    def screenshot(self, page, ctx: RunContext, tag: str) -> Path | None:
        try:
            ctx.screenshots_dir.mkdir(parents=True, exist_ok=True)
            p = ctx.screenshots_dir / f"{self.id}_{tag}_{dt.datetime.now():%Y%m%d_%H%M%S}.png"
            page.screenshot(path=str(p), full_page=True)
            log.info("screenshot saved %s", p)
            return p
        except Exception as e:  # pragma: no cover
            log.warning("screenshot failed: %s", e)
            return None

    def info(self) -> dict:
        return {"id": self.id, "name": self.name, "portal": self.portal, "status": self.status,
                "human_steps": self.human_steps, "notes": self.notes}
