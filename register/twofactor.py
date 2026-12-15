"""Two-step sign-in for the owner's sensitive actions (Nepal's EMR directive 2081, §46(10): "use Two Factor
Authentication for sensitive matters").

The second step is a 6-digit code from an authenticator app on the owner's phone (TOTP, RFC 6238). It works with
no internet and no SMS, like the rest of Aangan.

  - The owner sets it up on the Account screen: Aangan shows a QR, the app reads it, and the owner types one code to
    prove it works. Aangan then shows 8 one-time recovery codes, once, to print or write down.
  - Once set up, the sensitive actions below ask for a code. A good code opens them for this sign-in for
    STEP_UP_MINUTES, so the owner is not asked at every click.
  - A recovery code works once, in place of an app code (lost phone).
  - Lost phone and lost recovery codes: the local owner recovery on the PC (`python -m register reset-owner-pin --user <owner>`)
    resets the PIN and turns two-step sign-in off, audited. Someone at the PC with that tool can already reset the
    PIN, so this adds no new way in.
  - Not set up yet: nothing is blocked, but the owner's screens say plainly that §46(10) asks for it.

The secret is kept in the register (it is protected like the register: disk encryption on the PC, and the clinic key
in the cloud copy). Recovery codes are kept only as hashes. A code is never accepted twice.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import struct
import time
import urllib.parse

from . import accounts

STEP = 30            # seconds per code
DIGITS = 6
WINDOW = 1           # one step either side, for a phone clock a little off
STEP_UP_MINUTES = 15
RECOVERY_CODES = 8
ISSUER = "Aangan"


def code_at(secret_b32: str, step: int) -> str:
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** DIGITS).zfill(DIGITS)


def _row(con, user_id):
    return con.execute("SELECT * FROM clinic_users WHERE id=?", (user_id,)).fetchone()


def enabled(con, user_id) -> bool:
    row = _row(con, user_id)
    return bool(row and row["totp_secret"])


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _clean(code) -> str:
    return re.sub(r"[\s-]", "", str(code or "")).lower()


def start(con, actor) -> dict:
    """A new secret, waiting for the owner to prove the app reads it. Shown once, as a QR and as text."""
    if actor.get("role") != "owner":
        raise ValueError("Two-step sign-in is for the clinic owner.")
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    with con:
        con.execute("UPDATE clinic_users SET totp_pending=? WHERE id=?", (secret, actor["id"]))
    label = urllib.parse.quote(f"{ISSUER}:{actor['username']}")
    uri = f"otpauth://totp/{label}?secret={secret}&issuer={ISSUER}&digits={DIGITS}&period={STEP}"
    from .snap import qr_svg
    return {"secret": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)), "uri": uri, "qr": qr_svg(uri)}


def _match(secret: str, code: str, last_step: int, now: float) -> int | None:
    """The step this code belongs to, if it is right, current and not used before."""
    if not re.fullmatch(r"\d{%d}" % DIGITS, code):
        return None
    current = int(now // STEP)
    for step in range(current - WINDOW, current + WINDOW + 1):
        if step > last_step and hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def confirm(con, actor, code, token, now: float | None = None) -> dict:
    """The owner's first code proves the app works: two-step sign-in is on. Returns the recovery codes, once."""
    row = _row(con, actor["id"])
    if not row or not row["totp_pending"]:
        raise ValueError("Start setting up two-step sign-in first.")
    step = _match(row["totp_pending"], _clean(code), 0, time.time() if now is None else now)
    if step is None:
        raise ValueError("That code is not right. Type the 6 digits the app shows now.")
    codes = ["-".join((secrets.token_hex(3)[:5], secrets.token_hex(3)[:5])) for _ in range(RECOVERY_CODES)]
    with con:
        con.execute("UPDATE clinic_users SET totp_secret=totp_pending, totp_pending='', totp_last_step=?, "
                    "totp_recovery=? WHERE id=?", (step, json.dumps([_hash(_clean(c)) for c in codes]), actor["id"]))
        _step_up(con, token, now)
        accounts.audit(con, actor, "twofactor.on", actor["id"])
    return {"recovery_codes": codes}


def verify(con, actor, code, token, now: float | None = None) -> dict:
    """A code from the app (or a one-time recovery code) opens the sensitive actions for STEP_UP_MINUTES."""
    row = _row(con, actor["id"])
    if not row or not row["totp_secret"]:
        raise ValueError("Two-step sign-in is not set up.")
    now = time.time() if now is None else now
    clean = _clean(code)
    if row["locked_until"] and now < row["locked_until"]:
        raise ValueError("Too many wrong codes. Try again in five minutes.")
    step = _match(row["totp_secret"], clean, row["totp_last_step"], now)
    used_recovery = False
    if step is None:
        hashes = json.loads(row["totp_recovery"] or "[]")
        if _hash(clean) in hashes:
            hashes.remove(_hash(clean))
            used_recovery = True
            with con:
                con.execute("UPDATE clinic_users SET totp_recovery=? WHERE id=?", (json.dumps(hashes), actor["id"]))
    if step is None and not used_recovery:
        failures = row["failures"] + 1
        with con:
            con.execute("UPDATE clinic_users SET failures=?, locked_until=? WHERE id=?",
                        (failures, now + accounts.LOCK_FOR if failures >= accounts.ATTEMPTS else 0, actor["id"]))
            accounts.audit(con, actor, "twofactor.failed", actor["id"])
        raise ValueError("That code is not right. Type the 6 digits the app shows now.")
    with con:
        if step is not None:
            con.execute("UPDATE clinic_users SET totp_last_step=?, failures=0, locked_until=0 WHERE id=?",
                        (step, actor["id"]))
        else:
            con.execute("UPDATE clinic_users SET failures=0, locked_until=0 WHERE id=?", (actor["id"],))
        _step_up(con, token, now)
        accounts.audit(con, actor, "twofactor.recovery_code_used" if used_recovery else "twofactor.verified", actor["id"],
                       f"{len(json.loads(_row(con, actor['id'])['totp_recovery']))} recovery codes left"
                       if used_recovery else "")
    return {"ok": True, "minutes": STEP_UP_MINUTES}


def turn_off(con, actor, code, token) -> dict:
    """Only with a good code: the same proof the sensitive actions need."""
    verify(con, actor, code, token)
    with con:
        con.execute("UPDATE clinic_users SET totp_secret='', totp_pending='', totp_recovery='[]', totp_last_step=0 "
                    "WHERE id=?", (actor["id"],))
        accounts.audit(con, actor, "twofactor.off", actor["id"])
    return {"ok": True}


def _step_up(con, token, now=None):
    if token:
        con.execute("UPDATE clinic_sessions SET verified_until=? WHERE token_hash=?",
                    ((time.time() if now is None else now) + STEP_UP_MINUTES * 60, accounts._token_hash(token)))


def stepped_up(con, token, now: float | None = None) -> bool:
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return False
    row = con.execute("SELECT verified_until FROM clinic_sessions WHERE token_hash=?",
                      (accounts._token_hash(token),)).fetchone()
    return bool(row and row[0] > (time.time() if now is None else now))


def status(con, actor, token) -> dict:
    row = _row(con, actor["id"])
    return {"on": bool(row and row["totp_secret"]), "verified": stepped_up(con, token),
            "recovery_left": len(json.loads(row["totp_recovery"] or "[]")) if row and row["totp_secret"] else 0}


def sensitive(method: str, parts: list[str]) -> bool:
    """The owner's actions that ask for the second step once it is set up: accounts and PINs, restoring, the Sync key
    and where Sync goes, the recovery key and device enrolment, corrections to saved visits, and whole-register
    downloads, and adding or switching off a plugin. Running Sync, backups and the form builder do not ask."""
    if parts and parts[0] in {"recovery-key", "enrol"}:
        return True
    if parts[:3] in (["api", "fhir", "register"], ["api", "reports", "csv"]):
        return True
    if method != "POST":
        return False
    if parts[:2] in (["api", "accounts"], ["api", "restore"], ["api", "corrections"], ["api", "plugins"]):
        return True
    return parts[:2] == ["api", "mirror"] and parts[2:3] != ["sync"]


def clear_for_recovery(con, user_id):
    """The local owner recovery on the PC turns two-step sign-in off (lost phone and recovery codes)."""
    con.execute("UPDATE clinic_users SET totp_secret='', totp_pending='', totp_recovery='[]', totp_last_step=0 "
                "WHERE id=?", (user_id,))
