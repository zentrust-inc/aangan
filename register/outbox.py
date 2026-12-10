"""Taking in what was saved on a phone or notebook.

A phone cannot write into the register: it lives only on the clinic PC. So a save on the phone is locked with the
clinic key and left as a note in the folder "Aangan mirror/outbox" in Google Drive. When someone clicks Sync,
the PC takes the notes in, oldest first, through the same code that saves on the PC
(saving.apply), and removes them from Drive.

Rules:
  * each note is applied once (its id is kept in the outbox table, so a note seen again is only removed);
  * a new patient from the phone gets the clinic number here, on the PC; later notes about that patient are mapped
    to the new record;
  * the PC wins: a correction or removal of something that was changed on the PC after the sync the phone was
    looking at is not applied. It waits in Review on that patient's page, where it can be applied or set aside;
  * a note the PC cannot save (for example a paper that was already replaced) waits in Review the same way, with
    the reason.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import re
import sqlite3

from . import accounts, entries, mirror, remote_access, saving

LABEL = "outbox/"


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _later(a: str | None, base: str | None) -> bool:
    return bool(a and base and a[:19] > base[:19])


def _clash(con: sqlite3.Connection, path: str, base: str | None) -> str | None:
    """Why a correction or removal from the phone may not be applied, or None."""
    m = re.match(r"^/api/encounter/(\d+)(?:/void|/sign)?$", path)
    if m:
        eid = int(m.group(1))
        enc = con.execute("SELECT voided FROM encounters WHERE id=?", (eid,)).fetchone()
        if not enc:
            return "this visit is not on the clinic PC"
        if enc["voided"]:
            return "this visit was removed on the clinic PC"
        r = con.execute("SELECT MAX(MAX(created_at), COALESCE(MAX(voided_at), '')) FROM entries WHERE encounter_id=?",
                        (eid,)).fetchone()
        if _later(r[0], base):
            return "this visit was changed on the clinic PC after the phone's copy was made"
    m = re.match(r"^/api/document/(\d+)/void$", path)
    if m:
        d = con.execute("SELECT voided, replaced_by FROM documents WHERE id=?", (int(m.group(1)),)).fetchone()
        if not d:
            return "this paper is not on the clinic PC"
        if d["voided"] or d["replaced_by"]:
            return "this paper was already removed or replaced on the clinic PC"
    return None


def _patient_key_of(con: sqlite3.Connection, path: str, body: dict) -> str | None:
    if body.get("patient_key"):
        return body["patient_key"]
    m = re.match(r"^/api/encounter/(\d+)", path)
    if m:
        r = con.execute("SELECT patient_key FROM encounters WHERE id=?", (int(m.group(1)),)).fetchone()
        return r[0] if r else None
    m = re.match(r"^/api/document/(\d+)", path)
    if m:
        r = con.execute("SELECT patient_key FROM documents WHERE id=?", (int(m.group(1)),)).fetchone()
        return r[0] if r else None
    return None


def apply_note(con: sqlite3.Connection, note: dict, docs_dir: str | None, force: bool = False, actor=None) -> dict:
    """Apply one note. Returns {"status": "applied"|"held", "reason", "result", "patient_key"}."""
    path, body = note.get("path") or "", dict(note.get("body") or {})
    if not (remote_access.WRITE.fullmatch(path) or
            (not accounts.configured(con) and saving.PHONE_PATHS.fullmatch(path))):
        return {"status": "held", "reason": "this is done on the clinic PC only", "patient_key": None}
    # a patient made on the phone: the key the phone gave it ("pending:<id>") becomes the real one
    pk = body.get("patient_key") or ""
    if pk.startswith("pending:"):
        r = con.execute("SELECT patient_key FROM outbox WHERE id=? AND status='applied'", (pk[8:],)).fetchone()
        if not r or not r[0]:
            return {"status": "held", "reason": "the new patient this belongs to was not saved", "patient_key": None}
        body["patient_key"] = r[0]
    key = _patient_key_of(con, path, body)
    if not actor and accounts.configured(con):
        return {"status": "held", "reason": "A signed-in clinician must review this device’s change.", "patient_key": key}
    why = None if force else _clash(con, path, note.get("base"))
    if why:
        return {"status": "held", "reason": why, "patient_key": key}
    if path.endswith("/sign"):
        res = entries.sign(con, int(path.split("/")[-2]), actor)
    elif actor and not accounts.can_save(con, actor, path, body):
        return {"status": "held", "reason": "The clinic account cannot use this form.", "patient_key": key}
    else:
        res = saving.apply(con, path, body, docs_dir, actor=actor)
    if res is None:
        return {"status": "held", "reason": "this cannot be saved here", "patient_key": key}
    if res.get("errors"):
        return {"status": "held", "reason": "; ".join(res["errors"]), "patient_key": key, "result": res}
    return {"status": "applied", "reason": None, "result": res, "patient_key": res.get("patient_key") or key}


def record(con: sqlite3.Connection, note: dict, out: dict) -> None:
    body = note.get("body") or {}
    con.execute("INSERT OR REPLACE INTO outbox(id, made_at, base, device, entered_by, path, body, patient_key, status, reason, "
                "result, taken_at, done_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (note["id"], note.get("made_at"), note.get("base"), (note.get("device") or "")[:60],
                 (body.get("entered_by") or "")[:60], note.get("path") or "", json.dumps(body, ensure_ascii=False),
                 out.get("patient_key"), out["status"], out.get("reason"), json.dumps(out.get("result"), default=str),
                 _now(), _now() if out["status"] == "applied" else None))
    con.commit()


def take_in(con: sqlite3.Connection, drive, key: bytes, folder: str, docs_dir: str | None, lock=None) -> dict:
    """Take in every note waiting in the outbox folder. Returns counts for the Sync page."""
    listed = drive.list(folder)
    notes, seen = [], []
    for fid, name in listed:
        nid = name[:-4] if name.endswith(".aan") else None
        if not nid or not re.fullmatch(r"[0-9a-f]{32}", nid):
            continue
        if con.execute("SELECT 1 FROM outbox WHERE id=?", (nid,)).fetchone():
            seen.append(fid)  # applied before; only its copy in Drive is left
            continue
        try:
            note = json.loads(gzip.decompress(mirror.unseal(key, drive.get(fid), LABEL + nid)))
        except Exception:  # not locked with this clinic's key: left alone
            continue
        if not isinstance(note, dict) or note.get("id") != nid:
            continue
        notes.append((fid, note))
    applied = held = 0
    def import_one(envelope):
        actor = None
        note = envelope
        if "signed" in envelope:
            proof = remote_access.verified_note(con, envelope)
            if proof is None:
                return None
            note, actor = proof
        result = apply_note(con, note, docs_dir, actor=actor)
        record(con, note, result)
        return result

    for fid, note in sorted(notes, key=lambda x: (x[1].get("made_at") or "", x[1]["id"])):
        if lock:
            with lock:
                out = import_one(note)
        else:
            out = import_one(note)
        if out is None:
            continue
        applied += out["status"] == "applied"
        held += out["status"] == "held"
        seen.append(fid)
    for fid in seen:
        drive.delete(fid)
    return {"applied": applied, "held": held}


def resolve(con: sqlite3.Connection, nid: str, action: str, docs_dir: str | None, actor=None) -> dict:
    """From Review on the clinic PC: apply a held change anyway, or set it aside."""
    r = con.execute("SELECT * FROM outbox WHERE id=? AND status='held'", (nid,)).fetchone()
    if not r:
        return {"errors": ["this change is no longer waiting"]}
    if action == "dismiss":
        con.execute("UPDATE outbox SET status='dismissed', done_at=? WHERE id=?", (_now(), nid))
        accounts.audit(con, actor, "outbox.dismissed", nid)
        con.commit()
        return {"ok": True}
    note = {"id": nid, "path": r["path"], "body": json.loads(r["body"]), "base": r["base"], "made_at": r["made_at"],
            "device": r["device"]}
    out = apply_note(con, note, docs_dir, force=True, actor=actor)
    if out["status"] != "applied":
        return {"errors": [out["reason"]]}
    con.execute("UPDATE outbox SET status='applied', reason=NULL, result=?, patient_key=?, done_at=? WHERE id=?",
                (json.dumps(out.get("result"), default=str), out.get("patient_key"), _now(), nid))
    accounts.audit(con, actor, "outbox.applied", nid)
    con.commit()
    return {"ok": True}


def held_for(con: sqlite3.Connection, key: str) -> list[dict]:
    return [{"id": r["id"], "path": r["path"], "made_at": r["made_at"], "device": r["device"], "entered_by": r["entered_by"],
             "reason": r["reason"]}
            for r in con.execute("SELECT * FROM outbox WHERE status='held' AND patient_key=? ORDER BY made_at", (key,))]


def taken_ids(con: sqlite3.Connection, days: int = 60) -> list[str]:
    """Notes the PC has dealt with (applied, held or set aside), so the phone stops showing them as waiting."""
    since = (dt.datetime.now() - dt.timedelta(days=days)).isoformat(timespec="seconds")
    return [r[0] for r in con.execute("SELECT id FROM outbox WHERE taken_at >= ?", (since,))]
