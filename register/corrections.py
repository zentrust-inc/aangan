"""Corrections to a saved visit (Nepal's EMR directive 2081, §35).

§35 says a record made in the system may not be amended, with two exceptions: the patient's own details change,
on the patient's application with evidence; or a doctor, nurse or other user entered something by mistake. In both,
the head of the health institution (in Aangan: the clinic owner) permits the correction, on the recommendation of
the person concerned.

So in Aangan:
  - Changing or removing a saved visit always needs a kind (patient's details with evidence, or a mistake when it
    was entered) and a reason in words.
  - The owner's own correction is applied at once: the owner is the head who permits it.
  - Anyone else's correction waits. The visit stays exactly as it was until the owner approves; declining changes
    nothing. One correction waits per visit at a time.
  - Every request and decision is kept, never deleted, and shown on the visit. The old values stay in the record as
    before (entries are voided and replaced, never overwritten), so a correction can always be traced.
  - With no accounts set up (a single-user install) there is no owner to ask: the correction applies at once and
    keeps its kind and reason.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

from . import accounts

KINDS = {
    "patient_details": "The patient's own details changed (evidence shown)",
    "entry_mistake": "A mistake when it was entered",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY,
    encounter_id INTEGER NOT NULL,
    action TEXT NOT NULL,              -- 'edit' or 'void'
    kind TEXT NOT NULL,                -- a key of KINDS
    reason TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '', -- what the patient showed, for patient_details
    body TEXT NOT NULL,                -- the change asked for, as the save request
    requested_by TEXT NOT NULL, requested_by_id INTEGER, requested_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending, approved, declined, applied (no owner to ask)
    decided_by TEXT, decided_at TEXT, decision_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS corrections_encounter ON corrections(encounter_id);
"""


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def check(body: dict) -> tuple[dict | None, str | None]:
    """The kind, reason and evidence a correction must carry, or the plain-words reason it is refused."""
    c = body.get("correction")
    if not isinstance(c, dict):
        return None, "A saved visit can be corrected only with a reason. Choose why it is changed and write the reason."
    kind = c.get("kind")
    reason = " ".join(str(c.get("reason") or "").split())[:500]
    evidence = " ".join(str(c.get("evidence") or "").split())[:300]
    if kind not in KINDS:
        return None, "Choose why the saved visit is changed: the patient's own details, or a mistake when it was entered."
    if len(reason) < 3:
        return None, "Write the reason for the correction."
    if kind == "patient_details" and not evidence:
        return None, "Write what the patient showed as evidence (for example: citizenship certificate)."
    return {"kind": kind, "reason": reason, "evidence": evidence}, None


def waiting(con: sqlite3.Connection, encounter_id: int):
    return con.execute("SELECT * FROM corrections WHERE encounter_id=? AND status='pending'", (encounter_id,)).fetchone()


def request(con: sqlite3.Connection, encounter_id: int, action: str, body: dict, actor, apply_now) -> dict:
    """Record a correction. The owner's (or a no-accounts install's) is applied at once through apply_now(body);
    anyone else's waits for the owner. Returns the save result, or {"pending_correction": id, ...}."""
    enc = con.execute("SELECT patient_key, voided FROM encounters WHERE id=?", (encounter_id,)).fetchone()
    if not enc or enc["voided"]:
        return {"errors": ["visit not found"]}
    info, err = check(body)
    if err:
        return {"errors": [err]}
    if waiting(con, encounter_id):
        return {"errors": ["A correction to this visit is already waiting for the owner. Ask the owner to decide it first."]}
    clean = {k: v for k, v in body.items() if k != "correction"}
    if action == "void":
        clean["reason"] = f"{KINDS[info['kind']]}: {info['reason']}"  # the void keeps who, when and why
    who = accounts.name(actor) if actor else (body.get("entered_by") or "")
    owner = not actor or actor.get("role") == "owner"
    cid = con.execute(
        "INSERT INTO corrections(encounter_id, action, kind, reason, evidence, body, requested_by, requested_by_id, "
        "requested_at, status) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (encounter_id, action, info["kind"], info["reason"], info["evidence"], json.dumps(clean, ensure_ascii=False),
         who, (actor or {}).get("id"), _now(), "pending")).lastrowid
    accounts.audit(con, actor, "correction.requested", encounter_id, f"{info['kind']}: {info['reason']}")
    if not owner:
        con.commit()
        pid = con.execute("SELECT id FROM patients WHERE key=?", (enc["patient_key"],)).fetchone()
        return {"pending_correction": cid, "patient_id": pid[0] if pid else None, "patient_key": enc["patient_key"],
                "message": "Sent to the clinic owner. The visit stays as it was until the owner approves the correction."}
    res = apply_now(clean)
    if res.get("errors"):
        con.execute("DELETE FROM corrections WHERE id=? AND status='pending'", (cid,))  # nothing was changed
        con.commit()
        return res
    con.execute("UPDATE corrections SET status=?, decided_by=?, decided_at=? WHERE id=?",
                ("approved" if actor else "applied", who, _now(), cid))
    accounts.audit(con, actor, "correction.approved", encounter_id, f"own correction #{cid}")
    con.commit()
    return {**res, "correction": cid}


def decide(con: sqlite3.Connection, correction_id: int, approve: bool, note: str, actor, apply_now) -> dict:
    """The owner approves (the change is made now, as it was asked) or declines (nothing changes)."""
    if not actor or actor.get("role") != "owner":
        return {"errors": ["Only the clinic owner can approve or decline a correction."]}
    row = con.execute("SELECT * FROM corrections WHERE id=?", (correction_id,)).fetchone()
    if not row or row["status"] != "pending":
        return {"errors": ["This correction is no longer waiting."]}
    note = " ".join(str(note or "").split())[:300]
    if approve:
        res = apply_now(row["action"], row["encounter_id"], json.loads(row["body"]))
        if res.get("errors"):
            return res  # e.g. the form changed since: still waiting, the owner may decline it
    elif not note:
        return {"errors": ["Write why the correction is declined, so the person who asked knows."]}
    con.execute("UPDATE corrections SET status=?, decided_by=?, decided_at=?, decision_note=? WHERE id=?",
                ("approved" if approve else "declined", accounts.name(actor), _now(), note, correction_id))
    accounts.audit(con, actor, "correction.approved" if approve else "correction.declined", row["encounter_id"],
                   f"#{correction_id} {note}".strip())
    con.commit()
    return {"ok": True, "status": "approved" if approve else "declined"}


def for_patient(con: sqlite3.Connection, key: str) -> dict[int, list[dict]]:
    """Every correction asked for this patient's visits, newest first, by visit."""
    out: dict[int, list[dict]] = {}
    for r in con.execute("SELECT c.* FROM corrections c JOIN encounters e ON e.id=c.encounter_id "
                         "WHERE e.patient_key=? ORDER BY c.id DESC", (key,)):
        out.setdefault(r["encounter_id"], []).append(public(r))
    return out


def public(r) -> dict:
    return {"id": r["id"], "encounter_id": r["encounter_id"], "action": r["action"], "kind": r["kind"],
            "kind_text": KINDS.get(r["kind"], r["kind"]), "reason": r["reason"], "evidence": r["evidence"],
            "requested_by": r["requested_by"], "requested_at": r["requested_at"], "status": r["status"],
            "decided_by": r["decided_by"], "decided_at": r["decided_at"], "decision_note": r["decision_note"]}


def pending(con: sqlite3.Connection) -> list[dict]:
    """What waits for the owner, with the patient, oldest first."""
    return [{**public(r), "patient_id": r["pid"], "patient_name": r["name"], "visit_date": r["date"]}
            for r in con.execute("SELECT c.*, p.id AS pid, p.name, e.date FROM corrections c "
                                 "JOIN encounters e ON e.id=c.encounter_id LEFT JOIN patients p ON p.key=e.patient_key "
                                 "WHERE c.status='pending' ORDER BY c.id")]
