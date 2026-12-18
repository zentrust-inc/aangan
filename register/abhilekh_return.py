"""Send a paper the clinic keeps back to the patient's own Abhilekh (R4.2). Only when someone at the clinic asks.

How it works, and why it is safe:
- Aangan packs the paper's pages exactly as kept (same bytes, same SHA-256) with what the clinic wrote about it:
  the kind of paper, the date on it, and the name the patient is registered under, so the patient can tell it is theirs.
- The package is locked here with a new AES-256-GCM key made for this one paper. Only the locked bytes go to Abhilekh,
  which keeps them for 24 hours at most. The key is never sent and never stored: it is only in the QR on this screen,
  after the "#" of the link, which a phone's browser never sends to a server. So Abhilekh cannot open the paper.
- The patient scans the QR with their phone. The paper waits there until they tap "Add to my papers", or "Not mine".
- Nothing in the clinic record changes. The audit log notes that the paper was offered to the patient, and by whom.
"""
from __future__ import annotations

import base64
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from . import accounts, clinic, documents
from .abhilekh_share import NoRedirect

ORIGIN = "https://app.abhilekh.org"
FORMAT = "zentrust.return.v1"
MAX_BYTES = 20 * 1024 * 1024  # what Abhilekh takes for one locked paper
MAX_PAGES = 20
SENT = "abhilekh_return.offered"


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def package(con, docs_dir: str, doc_id: int) -> tuple[dict, dict]:
    """The paper as the patient's phone will see it. Returns (package, the document row)."""
    if type(doc_id) is not int:
        raise ValueError("Choose a paper to send.")
    d = con.execute("SELECT d.*, p.name AS patient_name FROM documents d JOIN patients p ON p.key=d.patient_key "
                    "WHERE d.id=? AND d.voided=0", (doc_id,)).fetchone()
    if d is None:
        raise ValueError("This paper could not be found.")
    if d["replaced_by"]:
        raise ValueError("This copy was replaced. Send the newer copy.")
    rows = con.execute("SELECT sha256, mime FROM document_pages WHERE document_id=? ORDER BY page_no", (doc_id,)).fetchall()
    if not rows:
        raise ValueError("This paper has no pages.")
    if len(rows) > MAX_PAGES:
        raise ValueError(f"This paper has more than {MAX_PAGES} pages. Abhilekh takes {MAX_PAGES} pages at most.")
    pages = []
    for r in rows:
        path = documents.page_path(docs_dir, r["sha256"], r["mime"])
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            raise ValueError("A page of this paper is missing from this PC. Restore the clinic's papers first.") from None
        if hashlib.sha256(data).hexdigest() != r["sha256"]:
            raise ValueError("A page of this paper does not match what was kept. It was not sent.")
        pages.append({"mime": r["mime"], "sha256": r["sha256"], "data": base64.b64encode(data).decode("ascii")})
    pkg = {"format": FORMAT, "clinic": clinic.NAME or "Clinic", "via": "Aangan",
           "sent_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "kind": "paper", "doc_type": d["doc_type"], "date_written": d["date_written"] or None,
           "patient_as_registered": (d["patient_name"] or "").strip()[:120] or None, "pages": pages}
    return pkg, d


def lock(pkg: dict) -> tuple[bytes, bytes]:
    """Returns (12-byte nonce + ciphertext + 16-byte tag, the key). The key is made here and kept only in memory."""
    from Cryptodome.Cipher import AES

    key, nonce = os.urandom(32), os.urandom(12)
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    body, tag = cipher.encrypt_and_digest(json.dumps(pkg, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return nonce + body + tag, key


def _post(body: bytes) -> dict:
    req = Request(ORIGIN + "/api/handover", data=body, method="POST",
                  headers={"Content-Type": "application/octet-stream", "X-Abhilekh-Handover": "1", "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=20) as response:
            raw = response.read(10_000)
    except HTTPError as error:
        if error.code == 413:
            raise ValueError("This paper is too large for Abhilekh. Send fewer pages.") from None
        if error.code == 429:
            raise ValueError("Abhilekh has had many papers from this clinic in the last hour. Try again later.") from None
        raise ValueError("Abhilekh could not take this paper just now. Try again in a minute.") from None
    except (URLError, OSError):
        raise ValueError("Could not reach Abhilekh. Sending a paper to the patient needs internet access.") from None
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        data = None
    if not isinstance(data, dict) or not re.fullmatch(r"[a-z2-9]{20}", str(data.get("id") or "")):
        raise ValueError("Abhilekh did not answer as expected. The paper was not sent.")
    return data


def send(con, docs_dir: str, doc_id, actor, post=None, guard=None) -> dict:
    """Lock the paper, leave it at Abhilekh, and return the QR for the patient. Raises ValueError with a plain message.
    guard: the register's lock, held while reading and writing the register but not while waiting for Abhilekh."""
    guard = guard or contextlib.nullcontext()
    with guard:
        pkg, d = package(con, docs_dir, doc_id)
    body, key = lock(pkg)
    if len(body) > MAX_BYTES:
        raise ValueError("This paper is too large for Abhilekh (20 MB at most). Send fewer pages.")
    left = (post or _post)(body)
    link = f"{ORIGIN}/?r={left['id']}#k={_b64u(key)}"
    del key
    with guard, con:
        accounts.audit(con, actor, SENT, d["patient_key"],
                       f"Paper {doc_id} ({d['doc_type']}, {len(pkg['pages'])} page{'s' if len(pkg['pages']) != 1 else ''}) "
                       "offered to the patient's Abhilekh")
    from .snap import qr_svg

    return {"ok": True, "link": link, "qr": qr_svg(link, small=True), "expires_at": left.get("expires_at"),
            "pages": len(pkg["pages"])}
