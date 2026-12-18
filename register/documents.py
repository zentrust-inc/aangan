"""Papers added to a patient's record (Abhilekh-style): photos or PDFs, several pages = one document.

Files are stored once, named by their SHA-256, under <data_dir>/documents/. Nothing is deleted: a re-shot
paper is a new document that replaces the old one (the old one stays, marked replaced); removing hides a
document with a reason.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import os
import re
import sqlite3

# A photo of the patient is kept the same way, one picture to a document dated the day it was taken, so a patient can
# have many (before and after); the newest is shown at the top of their page. It is not a paper.
PHOTO = "Patient photo"
TYPES = ["Prescription / OPD note", "Lab report", "Discharge summary", "Imaging report", "Referral letter",
         "Signed assessment form", "Other", PHOTO]
MAX_PAGE_BYTES = 25 * 1024 * 1024
SIGNATURES = [(b"%PDF", "application/pdf", ".pdf"), (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
              (b"\x89PNG\r\n\x1a\n", "image/png", ".png"), (b"RIFF", "image/webp", ".webp")]


def _kind(data: bytes):
    for sig, mime, ext in SIGNATURES:
        if data.startswith(sig) and (sig != b"RIFF" or data[8:12] == b"WEBP"):
            return mime, ext
    return None, None


def page_path(docs_dir: str, sha: str, mime: str) -> str:
    ext = next(e for _, m, e in SIGNATURES if m == mime)
    return os.path.join(docs_dir, sha[:2], sha + ext)


def add(con: sqlite3.Connection, docs_dir: str, payload: dict) -> dict:
    """payload: patient_key, doc_type, date_written (YYYY-MM-DD or ''), note, entered_by, replaces (id or None),
    pages: [{name, data (base64)}]"""
    errors = []
    who = (payload.get("entered_by") or "").strip()
    key = payload.get("patient_key") or ""
    if not who:
        errors.append("please choose who is entering this")
    if not con.execute("SELECT 1 FROM patients WHERE key=?", (key,)).fetchone():
        errors.append("patient not found")
    if payload.get("doc_type") not in TYPES:
        errors.append("please choose what kind of paper this is")
    date = (payload.get("date_written") or "").strip()
    if date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        errors.append("date must be a full date")
    pages = []
    for i, pg in enumerate(payload.get("pages") or [], 1):
        try:
            data = base64.b64decode(pg.get("data") or "", validate=True)
        except Exception:
            errors.append(f"page {i} could not be read")
            continue
        mime, _ = _kind(data)
        if not mime:
            errors.append(f"page {i}: only photos (JPG, PNG, WebP) and PDF files can be added")
        elif payload.get("doc_type") == PHOTO and not mime.startswith("image/"):
            errors.append("a patient photo must be a picture (JPG, PNG or WebP)")
        elif len(data) > MAX_PAGE_BYTES:
            errors.append(f"page {i} is larger than 25 MB")
        else:
            pages.append((data, mime, str(pg.get("name") or "")[:200]))
    if not pages and not errors:
        errors.append("add at least one page")
    replaces = payload.get("replaces")
    if replaces and not con.execute("SELECT 1 FROM documents WHERE id=? AND patient_key=? AND replaced_by IS NULL AND voided=0",
                                    (replaces, key)).fetchone():
        errors.append("the paper to replace was not found")
    if errors:
        return {"errors": errors}
    ts = dt.datetime.now().isoformat(timespec="seconds")
    did = con.execute("INSERT INTO documents(patient_key, doc_type, date_written, note, entered_by, created_at, replaces) "
                      "VALUES (?,?,?,?,?,?,?)", (key, payload["doc_type"], date or None,
                                                 (payload.get("note") or "").strip()[:2000], who, ts, replaces)).lastrowid
    for n, (data, mime, name) in enumerate(pages, 1):
        sha = hashlib.sha256(data).hexdigest()
        path = page_path(docs_dir, sha, mime)
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        con.execute("INSERT INTO document_pages(document_id, page_no, sha256, mime, original_name, bytes) VALUES (?,?,?,?,?,?)",
                    (did, n, sha, mime, name, len(data)))
    if replaces:
        con.execute("UPDATE documents SET replaced_by=? WHERE id=?", (did, replaces))
    return {"document_id": did}


def void(con: sqlite3.Connection, doc_id: int, who: str, reason: str) -> dict:
    if not (who or "").strip() or not (reason or "").strip():
        return {"errors": ["please give your name and a reason"]}
    r = con.execute("SELECT patient_key FROM documents WHERE id=? AND voided=0", (doc_id,)).fetchone()
    if not r:
        return {"errors": ["document not found"]}
    con.execute("UPDATE documents SET voided=1, void_reason=? WHERE id=?", (f"{who.strip()}: {reason.strip()}"[:300], doc_id))
    return {"patient_key": r["patient_key"]}


def for_patient(con: sqlite3.Connection, key: str) -> list[dict]:
    out = []
    for d in con.execute("SELECT * FROM documents WHERE patient_key=? AND voided=0 ORDER BY COALESCE(date_written, created_at) DESC, id DESC",
                         (key,)):
        pages = [dict(id=p["id"], mime=p["mime"], name=p["original_name"]) for p in
                 con.execute("SELECT id, mime, original_name FROM document_pages WHERE document_id=? ORDER BY page_no", (d["id"],))]
        out.append({"id": d["id"], "type": d["doc_type"], "date": d["date_written"], "note": d["note"], "entered_by": d["entered_by"],
                    "created_at": d["created_at"], "replaces": d["replaces"], "replaced_by": d["replaced_by"], "pages": pages})
    return out


def search_rows(con: sqlite3.Connection, key: str) -> list[str]:
    return [" ".join(x for x in (d["doc_type"], d["date_written"] or "", d["note"] or "") if x)
            for d in con.execute("SELECT doc_type, date_written, note FROM documents WHERE patient_key=? AND voided=0 "
                                 "AND replaced_by IS NULL AND doc_type<>?", (key, PHOTO))]
