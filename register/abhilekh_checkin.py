"""QR check-in at the clinic desk (R4.3). Only when someone at the desk asks.

How it works, and why it is safe:
- The desk asks Abhilekh for a check-in. Only the clinic's name is sent. Abhilekh returns an id for the QR and a secret.
- The secret stays in this program's memory only, for the 10 minutes the check-in waits. It is never shown, stored or
  sent to a browser. Only this PC can ask Abhilekh whether the patient answered.
- The patient scans the QR on their own phone, sees which clinic is asking, picks the papers and confirms. That makes an
  ordinary 15-minute Abhilekh share named to this clinic, which the patient can stop at any time.
- When the patient has shared, the desk sees the name the patient typed and the share link. The share opens in the
  existing "Open an Abhilekh share" panel, under the same rules (a doctor or owner opens it; a copy is kept only when
  both the patient and the doctor agree).
- Nothing in the clinic record changes. The audit log notes that a check-in was started and that a patient shared.
"""
from __future__ import annotations

import json
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from . import accounts, clinic
from .abhilekh_share import NoRedirect

ORIGIN = "https://app.abhilekh.org"  # where the desk asks
APP = "https://app.abhilekh.org"  # what the patient's phone opens
WAIT_SECONDS = 10 * 60
KEEP_SECONDS = 60 * 60
STARTED = "abhilekh_checkin.started"
SHARED = "abhilekh_checkin.shared"
ID_RE = re.compile(r"[a-z2-9]{20}")
SECRET_RE = re.compile(r"[A-Za-z0-9_-]{43}")
SHARE_RE = re.compile(re.escape(APP) + r"/s/[a-z0-9]{14}")
STATES = {"waiting", "declined", "shared", "stopped", "ended"}

_held: dict[str, dict] = {}  # id -> {"secret", "made", "audited"}; in memory only
_held_lock = threading.Lock()


def _opener():
    return build_opener(NoRedirect())


def _call(req) -> dict:
    try:
        with _opener().open(req, timeout=15) as response:
            raw = response.read(10_000)
    except HTTPError as error:
        if error.code == 429:
            raise ValueError("Abhilekh has had many check-ins from this clinic in the last hour. Try again later.") from None
        if error.code == 404:
            raise ValueError("This check-in has ended. Make a new QR.") from None
        raise ValueError("Abhilekh could not answer just now. Try again in a minute.") from None
    except (URLError, OSError):
        raise ValueError("Could not reach Abhilekh. Check-in needs internet access.") from None
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        data = None
    if not isinstance(data, dict):
        raise ValueError("Abhilekh did not answer as expected.")
    return data


def _start_remote() -> dict:
    body = json.dumps({"clinic": clinic.NAME or "Clinic"}).encode("utf-8")
    req = Request(ORIGIN + "/api/checkin", data=body, method="POST",
                  headers={"Content-Type": "application/json", "X-Abhilekh-Checkin": "1", "Accept": "application/json"})
    return _call(req)


def _ask_remote(checkin_id: str, secret: str) -> dict:
    req = Request(f"{ORIGIN}/api/checkin/{checkin_id}/desk", method="GET",
                  headers={"X-Abhilekh-Checkin": "1", "X-Abhilekh-Checkin-Secret": secret, "Accept": "application/json"})
    return _call(req)


def _sweep(now: float) -> None:
    for key in [k for k, v in _held.items() if now - v["made"] > KEEP_SECONDS]:
        del _held[key]


def start(con, actor, post=None, guard=None) -> dict:
    """Ask Abhilekh for a check-in and return the QR for the desk screen. Raises ValueError with a plain message."""
    data = (post or _start_remote)()
    checkin_id, secret = str(data.get("id") or ""), str(data.get("secret") or "")
    if not ID_RE.fullmatch(checkin_id) or not SECRET_RE.fullmatch(secret):
        raise ValueError("Abhilekh did not answer as expected. No QR was made.")
    with _held_lock:
        _sweep(time.monotonic())
        _held[checkin_id] = {"secret": secret, "made": time.monotonic(), "audited": False}
    if guard is not None:
        with guard, con:
            accounts.audit(con, actor, STARTED, "", "Check-in QR made for a patient's Abhilekh")
    link = f"{APP}/?c={checkin_id}"
    from .snap import qr_svg

    return {"ok": True, "id": checkin_id, "link": link, "qr": qr_svg(link, small=True),
            "expires_at": data.get("expires_at"), "wait_seconds": WAIT_SECONDS}


def status(con, actor, checkin_id, ask=None, guard=None) -> dict:
    """Whether the patient answered. Only for a check-in made on this PC since it started."""
    if not isinstance(checkin_id, str) or not ID_RE.fullmatch(checkin_id):
        raise ValueError("No such check-in.")
    with _held_lock:
        held = _held.get(checkin_id)
        secret = held and held["secret"]
    if not held:
        raise ValueError("This check-in was made before Aangan restarted. Make a new QR.")
    data = (ask or _ask_remote)(checkin_id, secret)
    state = data.get("state")
    if state not in STATES:
        raise ValueError("Abhilekh did not answer as expected.")
    out = {"ok": True, "state": state}
    if state in {"shared", "stopped", "ended"} and "name" in data:
        out["name"] = str(data.get("name") or "").strip()[:80]
    if state == "shared":
        url = str(data.get("share_url") or "")
        if not SHARE_RE.fullmatch(url):
            raise ValueError("Abhilekh did not answer as expected.")
        out["share_url"], out["share_expires"] = url, data.get("share_expires")
        with _held_lock:
            first = not held["audited"]
            held["audited"] = True
        if first and guard is not None:
            with guard, con:
                accounts.audit(con, actor, SHARED, "", "A patient shared papers from Abhilekh at check-in")
    elif state == "waiting":
        out["expires_at"] = data.get("expires_at")
    return out
