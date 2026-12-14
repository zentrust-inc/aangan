"""Settings that belong to one clinic, read from config.ini. Aangan's code names no clinic, no lab and no account:
each clinic's own name, number prefix and Google account are settings."""
from __future__ import annotations

import re

# clinic_name: shown in the title of Aangan's window. Blank: the title is just Aangan.
NAME = ""
# clinic_prefix: put before every clinic number, e.g. "C-" gives C-00001. Letters and digits, then an optional "-".
PREFIX = "C-"
# google_account: the clinic's Google account for Sync (e.g. clinic@example.org). Only used to fill in the Google
# sign-in box and to say on the Sync page which account to use. Blank: Google asks which account.
GOOGLE_ACCOUNT = ""
# criteria_heading: optional heading for previously recorded criteria in the encrypted phone copy.
CRITERIA_HEADING = ""
# facility_code: the clinic's code in the ministry's Health Facility Registry (EMR directive 2081, §22(3)).
# Shown on printed pages and in the Reports CSV. Blank: not shown.
FACILITY_CODE = ""

_FACILITY_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,19}$")

_PREFIX_OK = re.compile(r"^[A-Za-z0-9]{1,6}-?$")


def configure(cfg: dict) -> None:
    global NAME, PREFIX, GOOGLE_ACCOUNT, CRITERIA_HEADING, FACILITY_CODE
    NAME = str(cfg.get("clinic_name") or "").strip()[:80]
    prefix = str(cfg.get("clinic_prefix") or "").strip()
    PREFIX = prefix if _PREFIX_OK.match(prefix) else "C-"
    GOOGLE_ACCOUNT = str(cfg.get("google_account") or "").strip()
    CRITERIA_HEADING = str(cfg.get("criteria_heading") or "").strip()[:100]
    code = str(cfg.get("facility_code") or "").strip()
    FACILITY_CODE = code if _FACILITY_OK.match(code) else ""


def public() -> dict:
    """What the screens (and the phone's copy of them) are told."""
    return {"clinic_name": NAME, "clinic_prefix": PREFIX, "google_account": GOOGLE_ACCOUNT, "facility_code": FACILITY_CODE}
