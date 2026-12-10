"""Open an Abhilekh share from the clinic PC and keep a copy only when both people agree."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import accounts

ORIGIN = "https://app.abhilekh.org"
FORMAT = "zentrust.exchange.v1"
MAX_BYTES = 2_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _token(url):
    match = re.fullmatch(re.escape(ORIGIN) + r"/s/([a-z0-9]{14})/?", url.strip()) if isinstance(url, str) else None
    if not match:
        raise ValueError("Scan an Abhilekh share QR or paste its link.")
    return match[1]


def _expires(data):
    try:
        expiry = dt.datetime.fromisoformat(data["expires_at"])
        if expiry.tzinfo is not None and dt.datetime.now(dt.timezone.utc) < expiry:
            return data["expires_at"]
    except (KeyError, TypeError, ValueError):
        pass
    raise ValueError("This share has expired or was stopped. Ask the patient for a new share.")


def fetch_share(url, *, check=False):
    token = _token(url)
    endpoint = f"{ORIGIN}/api/s/{token}/exchange" + ("?check=1" if check else "")
    try:
        with build_opener(NoRedirect()).open(Request(endpoint, headers={"Accept": "application/json"}), timeout=6) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as error:
        if error.code == 410:
            raise ValueError("This share has expired or was stopped. Ask the patient for a new share.") from None
        if error.code == 404:
            raise ValueError("Abhilekh could not find this share. Ask the patient to check the link.") from None
        raise ValueError("Abhilekh could not open this share just now.") from None
    except (URLError, OSError):
        raise ValueError("Could not reach Abhilekh. Opening a live share needs internet access.") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("This share is too large for Aangan. Ask the patient to share fewer papers.")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ValueError("Abhilekh did not return a readable share.") from None
    if not isinstance(data, dict):
        raise ValueError("Abhilekh did not return a readable share.")
    expires = _expires(data)
    if check:
        return {"expires_at": expires}
    messages = data.get("messages")
    if not isinstance(messages, list) or any(
        not isinstance(msg, dict) or msg.get("format") != FORMAT or msg.get("from") != "abhilekh"
        or not isinstance(msg.get("link_id"), str)
        or not ((msg.get("kind") == "papers" and isinstance(msg.get("papers"), list))
                or (msg.get("kind") == "told" and isinstance(msg.get("told"), dict)))
        for msg in messages
    ):
        raise ValueError("This share uses a format Aangan could not read.")
    return {"expires_at": expires, "allow_save": data.get("allow_save") is True,
            "other_papers": data.get("other_papers", 0), "messages": messages,
            "fingerprint": _fingerprint(messages), "open_url": f"{ORIGIN}/s/{token}"}


def _encoded(messages):
    return json.dumps(messages, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _fingerprint(messages):
    return hashlib.sha256(_encoded(messages).encode("utf-8")).hexdigest()


def save_to_patient(con, patient_id, share, fingerprint, actor):
    _expires(share)
    if not share["allow_save"]:
        raise ValueError("The patient allowed viewing only.")
    if not share["messages"] or fingerprint != share["fingerprint"]:
        raise ValueError("This share changed. Open it again before saving.")
    if type(patient_id) is not int:
        raise ValueError("Select a patient record before saving.")
    patient = con.execute("SELECT key FROM patients WHERE id=?", (patient_id,)).fetchone()
    if patient is None:
        raise ValueError("The patient record could not be found.")
    with con:
        saved = con.execute(
            "INSERT INTO patient_shares(patient_key, fingerprint, messages, saved_by, saved_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(patient_key, fingerprint) DO NOTHING",
            (patient["key"], fingerprint, _encoded(share["messages"]), accounts.name(actor),
             dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")),
        )
        if saved.rowcount:
            accounts.audit(con, actor, "abhilekh_share.saved", saved.lastrowid, "Shared by the patient · from Abhilekh")
    return {"ok": True, "already_saved": saved.rowcount == 0}


def for_patient(con, patient_key):
    return [{"messages": json.loads(row["messages"]), "saved_by": row["saved_by"], "saved_at": row["saved_at"]}
            for row in con.execute(
                "SELECT messages, saved_by, saved_at FROM patient_shares WHERE patient_key=? ORDER BY id DESC",
                (patient_key,))]
