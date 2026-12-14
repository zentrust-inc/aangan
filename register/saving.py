"""The saves a phone or notebook may make, and the one place they are carried out.

The clinic PC's screens and the phone's copy of them send the same requests. On the PC they are saved at once; from
a phone they wait in the locked outbox until the PC takes them in (outbox.py), and then go through this same code,
with the same checks. So a change to how something is saved reaches both by itself.
"""
from __future__ import annotations

import re
import sqlite3

from . import accounts, corrections, documents, entries

# what a phone may ask; everything else (Forms, Sync) is done on the clinic PC
PHONE_PATHS = re.compile(r"^/api/(encounter|encounter/\d+|encounter/\d+/void|document|document/\d+/void)$")


def apply(con: sqlite3.Connection, path: str, body: dict, docs_dir: str | None, actor=None) -> dict | None:
    """Carry out one save. None when the path is not one of these."""
    parts = [p for p in path.split("/") if p]
    if actor:
        if not accounts.can_save(con, actor, path, body):
            return {"errors": ["Your role cannot make this change."]}
        body = {**body, "entered_by": accounts.name(actor)}
    if parts == ["api", "encounter"]:
        return entries.save(con, body, actor=actor)
    # A saved visit is changed or removed only as a correction (directive 2081, §35): with a kind and a reason, and
    # applied only with the owner's permission. Anyone else's waits for the owner; see corrections.py.
    if len(parts) == 3 and parts[:2] == ["api", "encounter"] and parts[2].isdigit():
        eid = int(parts[2])
        return corrections.request(con, eid, "edit", body, actor, lambda b: carry_out(con, "edit", eid, b, actor))
    if len(parts) == 4 and parts[:2] == ["api", "encounter"] and parts[3] == "void" and parts[2].isdigit():
        eid = int(parts[2])
        return corrections.request(con, eid, "void", body, actor, lambda b: carry_out(con, "void", eid, b, actor))
    if parts == ["api", "document"] and docs_dir:
        res = documents.add(con, docs_dir, body)
        if not res.get("errors"):
            entries.materialize(con, body["patient_key"])
            accounts.audit(con, actor, "document.added", res.get("id") or body["patient_key"])
            con.commit()
        return res
    if len(parts) == 4 and parts[:2] == ["api", "document"] and parts[3] == "void" and parts[2].isdigit():
        res = documents.void(con, int(parts[2]), body.get("entered_by") or "", body.get("reason") or "")
        if not res.get("errors"):
            entries.materialize(con, res["patient_key"])
            accounts.audit(con, actor, "document.withdrawn", parts[2], body.get("reason") or "")
            con.commit()
        return res
    return None


def carry_out(con: sqlite3.Connection, action: str, encounter_id: int, body: dict, actor=None) -> dict:
    """Make a correction the owner permitted: the same save as ever, so old values are voided and kept, not lost."""
    if action == "void":
        reason = body.get("reason") or (body.get("correction") or {}).get("reason") or ""
        return entries.void_encounter(con, encounter_id, body.get("entered_by") or "", reason, actor=actor)
    return entries.save(con, body, encounter_id=encounter_id, actor=actor)
