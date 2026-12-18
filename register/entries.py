"""What is typed into the app: new patients, visits and corrections.

Nothing here is ever deleted. A correction voids the old entry (keeping who,
when and what replaced it) and adds a new one. `materialize` turns
them into the patient row, lab-table values and search lines the screens read.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3

from . import accounts, builder, clinic
from . import dictionary as dic
from .textnorm import roman_text, skeleton_text

TABLE_CLASSES = ("Vital", "Lab")  # numbers that go into the lab table on the patient page


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------- clinic numbers
def _next_clinic_number(con: sqlite3.Connection) -> int:
    """One more than the highest number given so far, whatever prefix it was given with."""
    top = 0
    for (cid,) in con.execute("SELECT clinic_id FROM registry"):
        m = re.search(r"(\d+)$", cid or "")
        if m:
            top = max(top, int(m.group(1)))
    return top + 1


def new_clinic_id(con: sqlite3.Connection) -> str:
    return f"{clinic.PREFIX}{_next_clinic_number(con):05d}"


# ---------------------------------------------------------------- saving
def _flatten(payload: dict) -> list[tuple[str, int, object]]:
    """values {concept: v | {value, unit}} and rows {set: [{concept: v}]} -> (concept, row, raw, unit)"""
    out = []
    for cid, v in (payload.get("values") or {}).items():
        unit = None
        if isinstance(v, dict):
            v, unit = v.get("value"), v.get("unit")
        out.append((cid, 0, v, unit))
    for _set, rows in (payload.get("rows") or {}).items():
        for i, row in enumerate(rows, 1):
            if not any(str(x).strip() for x in row.values() if x is not None):
                continue
            for cid, v in row.items():
                out.append((cid, i, v, None))
    return out


def check_values(definition: dict, payload: dict, permitted=None, concepts: dict | None = None):
    """What save() checks in what was typed, before it writes anything: the answers the form requires, and each value
    (a number, a choice, a date, a National ID number, a likely typing mistake).
    -> (payload, clean [(concept, row, value)], hidden, errors)

    The phone copy makes the same checks before it keeps a visit for the clinic PC (check_visit, run by
    register/static/remote/report-worker.js), with the clinic's own items from the copy in `concepts`."""
    clean, errors, hidden, fields = [], [], set(), {}
    if definition.get("managed"):
        values, rows, hidden, errors = builder.visit_values(definition["sections"], payload.get("values") or {},
                                                            payload.get("rows") or {}, permitted)
        if errors:
            return payload, [], hidden, errors
        payload = {**payload, "values": values, "rows": rows}
        fields = {q["id"]: q for section in definition["sections"] for q in section["concepts"]}
    for cid, row, raw, unit in _flatten(payload):
        if cid in fields:
            v, err = builder.validate_answer(fields[cid], raw, unit)
        elif concepts is not None:
            v, err = dic.validate(cid, raw, unit, concept=concepts[cid]) if cid in concepts else (None, f"unknown item {cid}")
        else:
            v, err = dic.validate(cid, raw, unit)
        if err:
            errors.append(err)
        elif v is not None:
            clean.append((cid, row, v))
    return payload, clean, hidden, errors


def check_visit(payload: dict, definition: dict | None, concepts: dict, saved_schema: dict | None = None,
                editing: bool = False) -> list[str]:
    """The phone copy's check of a visit before it is kept for the clinic PC: the errors save() would give, so the
    person sees them at once, as on the PC, and not at the next Sync. `definition` is the copy's /api/form/<name>,
    `concepts` its /api/concepts and `saved_schema` the form a visit being changed was saved with."""
    if editing:  # a saved visit is changed only as a correction, with its reason (corrections.request)
        from . import corrections
        err = corrections.check(payload)[1]
        if err:
            return [err]
    if not definition:
        return [f"unknown form {payload.get('form') or ''}"]
    if saved_schema and (saved_schema.get("managed") or definition.get("managed")):
        definition = saved_schema
    elif not editing and definition.get("managed"):
        if definition.get("retired"):
            return ["This form is no longer in use."]
        if payload.get("form_version") != definition["version"]:
            return ["The form has changed. Reopen the visit form and try again."]
    try:
        dt.date.fromisoformat(payload.get("date") or dt.date.today().isoformat())
    except ValueError:
        return ["visit date must be YYYY-MM-DD"]
    return check_values(definition, payload, None, concepts)[3]


def save(con: sqlite3.Connection, payload: dict, encounter_id: int | None = None, actor=None) -> dict:
    enc = con.execute("SELECT * FROM encounters WHERE id=? AND voided=0", (encounter_id,)).fetchone() if encounter_id else None
    if encounter_id and not enc:
        return {"errors": ["visit not found"]}
    form_name = enc["form"] if enc else payload.get("form") or ""
    definition = dic.form(form_name)
    if not definition:
        return {"errors": [f"unknown form {form_name}"]}
    if enc and enc["form_schema"]:
        saved_definition = json.loads(enc["form_schema"])
        # The older editor still uses its current section list when editing an unmanaged visit.
        # The snapshot separately keeps its original wording and standard codes for reading.
        if saved_definition.get("managed") or definition.get("managed"):
            definition = saved_definition
    elif enc and definition.get("managed"):
        # Records from the earlier editor predate immutable snapshots.
        version = enc["form_version"] or 0
        row = con.execute("SELECT data FROM dict_versions WHERE kind='form' AND key=? AND version=?", (form_name, version)).fetchone()
        items = json.loads(row["data"])["items"] if row else dic._base_form_items(form_name)
        definition = dic.build_form(form_name, items)
    elif definition.get("managed"):
        if definition.get("retired"):
            return {"errors": ["This form is no longer in use."]}
        seen_version = payload.get("form_version")
        if seen_version != definition["version"]:
            return {"errors": ["The form has changed. Reopen the visit form and try again."]}
    date = payload.get("date") or dt.date.today().isoformat()
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        return {"errors": ["visit date must be YYYY-MM-DD"]}
    who = accounts.name(actor) if actor else (payload.get("entered_by") or "").strip()[:60]
    if not who:
        return {"errors": ["please choose who is entering this"]}

    permitted = accounts.staff_fields(definition, form_name) if definition.get("managed") and accounts.registers_only(
        actor, form_name) else None
    payload, clean, hidden, errors = check_values(definition, payload, permitted)
    if errors:
        return {"errors": errors}

    key = payload.get("patient_key")
    if enc:
        key = enc["patient_key"]
    elif not key:
        if not any(c == "name" for c, _r, _v in clean):
            return {"errors": ["a new patient needs a name"]}
        n = con.execute("SELECT COUNT(*) FROM registry WHERE origin='app'").fetchone()[0] + 1
        key = f"app:{n}"
        while con.execute("SELECT 1 FROM registry WHERE key=?", (key,)).fetchone():
            n += 1
            key = f"app:{n}"
        con.execute("INSERT INTO registry(key, clinic_id, origin, created_at) VALUES (?,?,?,?)",
                    (key, new_clinic_id(con), "app", _now()))
    elif not con.execute("SELECT 1 FROM patients WHERE key=?", (key,)).fetchone():
        return {"errors": ["patient not found"]}

    ts = _now()
    if encounter_id:
        con.execute("UPDATE encounters SET date=?, entered_by=?, signed_at=NULL, signed_by=NULL WHERE id=?", (date, who, encounter_id))
        old = {(r["concept"], r["row"]): r for r in con.execute(
            "SELECT * FROM entries WHERE encounter_id=? AND voided=0", (encounter_id,))}
        seen = set()
        for cid, row, v in clean:
            seen.add((cid, row))
            o = old.get((cid, row))
            if o is not None and o["value"] == str(v):
                continue
            new_id = _insert(con, encounter_id, cid, row, v, who, ts)
            if o is not None:
                con.execute("UPDATE entries SET voided=1, voided_at=?, voided_by=?, replaced_by=? WHERE id=?",
                            (ts, who, new_id, o["id"]))
        # only items this form still asks are cleared when left empty; an old visit keeps answers to items the form
        # no longer has (e.g. a section taken off in the Forms screen)
        asked = {c["id"] for sec in definition["sections"] for c in sec["concepts"] if not c.get("retired")}
        # questions taken off the form since this visit are shown under "Answered on this visit" and can be cleared too
        asked |= {str(x) for x in payload.get("shown") or [] if str(x) in dic.concepts()}
        for k, o in old.items():
            if k not in seen and k[0] in asked and k[0] not in hidden:
                con.execute("UPDATE entries SET voided=1, voided_at=?, voided_by=? WHERE id=?", (ts, who, o["id"]))
    else:
        coded = any(q.get("loinc") or q.get("icd10") or q.get("icd11") for s in definition["sections"] for q in s["concepts"])
        encounter_id = con.execute(
            "INSERT INTO encounters(patient_key, form, date, entered_by, created_at, form_version, form_schema) VALUES (?,?,?,?,?,?,?)",
            (key, form_name, date, who, ts, definition.get("version", 0),
             json.dumps(definition, ensure_ascii=False) if definition.get("managed") or coded else None)).lastrowid
        for cid, row, v in clean:
            _insert(con, encounter_id, cid, row, v, who, ts)
    pid = materialize(con, key)
    accounts.audit(con, actor, "visit.edited" if enc else "visit.created", encounter_id, form_name)
    nin = next((v for c, _r, v in clean if c == "national_id"), None)
    same = national_id_owners(con, nin, except_key=key) if nin else []
    if same:  # saved, as asked; the clash is kept in the audit trail for the owner to sort out
        accounts.audit(con, actor, "patient.same_national_id", encounter_id,
                       "also on clinic no. " + ", ".join(p["clinic_id"] or "?" for p in same))
    con.commit()
    out = {"patient_key": key, "patient_id": pid, "encounter_id": encounter_id}
    if same:
        out["same_national_id"] = same
    return out


def national_id_owners(con: sqlite3.Connection, raw, except_key: str | None = None) -> list[dict]:
    """Other patients whose latest National ID number (NIN) is this one: the same person registered twice, or a
    typing mistake. Uses the search index, which holds each patient's latest NIN."""
    nin, err = dic.validate("national_id", raw)
    if err or not nin:
        return []
    rows = con.execute(
        "SELECT p.id, p.key, p.name, r.clinic_id FROM search s JOIN patients p ON p.id = s.patient_id "
        "LEFT JOIN registry r ON r.key = p.key WHERE search MATCH ? AND s.field = 'National ID' AND s.display = ?",
        (f'raw:"{nin}"', nin)).fetchall()
    return [{"patient_id": r["id"], "name": r["name"], "clinic_id": r["clinic_id"]}
            for r in rows if r["key"] != except_key]


def _insert(con, eid, cid, row, v, who, ts) -> int:
    return con.execute(
        "INSERT INTO entries(encounter_id, concept, row, value, value_num, entered_by, created_at) VALUES (?,?,?,?,?,?,?)",
        (eid, cid, row, str(v), v if isinstance(v, (int, float)) else None, who, ts)).lastrowid


def void_encounter(con: sqlite3.Connection, encounter_id: int, who: str, reason: str, actor=None) -> dict:
    enc = con.execute("SELECT patient_key FROM encounters WHERE id=? AND voided=0", (encounter_id,)).fetchone()
    if not enc:
        return {"errors": ["visit not found"]}
    con.execute("UPDATE encounters SET voided=1, void_reason=? WHERE id=?", (f"{who}: {reason}"[:300], encounter_id))
    pid = materialize(con, enc["patient_key"])
    accounts.audit(con, actor, "visit.withdrawn", encounter_id, reason)
    con.commit()
    return {"patient_id": pid}


def sign(con, encounter_id, actor):
    if not actor or actor["role"] not in {"owner", "doctor"}:
        return {"errors": ["A doctor or owner must sign this note."]}
    stamp = accounts.now()
    with con:
        result = con.execute("UPDATE encounters SET signed_by=?,signed_at=? WHERE id=? AND voided=0 AND signed_at IS NULL",
                             (accounts.signature(actor), stamp, encounter_id))
        if not result.rowcount:
            return {"errors": ["The visit was already signed or is no longer in use."]}
        accounts.audit(con, actor, "visit.signed", encounter_id)
    return {"ok": True, "signed_by": accounts.signature(actor), "signed_at": stamp}


# ---------------------------------------------------------------- reading back
def encounters_for(con: sqlite3.Connection, key: str) -> list[dict]:
    cs = dic.concepts()
    out = []
    for e in con.execute("SELECT * FROM encounters WHERE patient_key=? AND voided=0 ORDER BY date DESC, id DESC", (key,)):
        vals, rows = {}, {}
        schema = json.loads(e["form_schema"]) if e["form_schema"] else None
        fields = {q["id"]: (s["set"], q) for s in schema["sections"] for q in s["concepts"]} if schema else {}
        for r in con.execute("SELECT concept, row, value FROM entries WHERE encounter_id=? AND voided=0 ORDER BY row, id",
                             (e["id"],)):
            section, c = fields.get(r["concept"], (None, cs.get(r["concept"])))
            value = json.loads(r["value"]) if c and c["datatype"] == "Multi" and schema else r["value"]
            if r["row"]:
                rows.setdefault(section or (c["set"] if c else "other"), {}).setdefault(r["row"], {})[r["concept"]] = value
            else:
                vals[r["concept"]] = value
        out.append({"id": e["id"], "form": e["form"], "form_version": e["form_version"], "date": e["date"], "entered_by": e["entered_by"],
                    "values": vals, "rows": {s: [rows[s][i] for i in sorted(rows[s])] for s in rows},
                    "signed_by": e["signed_by"], "signed_at": e["signed_at"],
                    **({"form_schema": schema} if schema else {})})
    return out


DOSE_KEYS = ("dose_pattern", "dose_unit", "frequency", "food_timing", "dose_note", "route")


def _med_key(row: dict) -> str:
    gen = row.get("medicine_generic") or dic.drug_info(row.get("medicine", ""))["generic"]
    return re.sub(r"[^a-z0-9+]", "", (gen or row.get("medicine", "")).lower())


def _dose_text(row: dict) -> str:
    old = [row.get(k) for k in ("dose_morning", "dose_noon", "dose_evening", "dose_night", "dose_bedtime")]
    pattern = row.get("dose_pattern") or ("-".join(x or "0" for x in old) if any(old) else "")
    bits = [f"{pattern} {row.get('dose_unit') or ''}".strip(), row.get("frequency"), row.get("food_timing"), row.get("dose_note")]
    return " · ".join(b for b in bits if b and b != "Every day")


def medicine_timeline(con: sqlite3.Connection, key: str) -> dict:
    """Bahmni-style: the medicines going on now, and every start, change and stop over time.
    Now = the medicine rows of the most recent visit that recorded medicines, minus the ones marked stopped."""
    encs = sorted(encounters_for(con, key), key=lambda e: (e["date"], e["id"]))
    history: dict[str, dict] = {}
    cur: dict[str, dict] = {}  # taking now = the last entry of each medicine is not a stop
    for e in encs:
        rows = (e["rows"] or {}).get("medicines") or []
        for r in rows:
            if not r.get("medicine"):
                continue
            k = _med_key(r)
            info = dic.drug_info(r.get("medicine", ""), r.get("medicine_generic", ""))
            h = history.setdefault(k, {"name": r["medicine"], "generic": info["generic"], "class": info["class"],
                                       "intent": info["intent"], "form": r.get("medicine_form") or "", "events": [],
                                       "atc": info.get("atc") or ""})  # WHO ATC code, from the medicine list
            dose = _dose_text(r)
            last = h["events"][-1] if h["events"] else None
            src = r.get("medicine_source") or ""
            if r.get("medicine_stop"):
                if r.get("medicine_start") and (not last or last["kind"] == "stopped"):  # a past medicine: started and stopped
                    h["events"].append({"date": r["medicine_start"], "kind": "started", "dose": dose,
                                        "note": " · ".join(x for x in (r.get("medicine_for"), src) if x), "source": "app"})
                    last = h["events"][-1]
                if not last or last["kind"] != "stopped":
                    h["events"].append({"date": r["medicine_stop"], "kind": "stopped", "dose": dose,
                                        "note": r.get("medicine_stop_reason") or "", "source": "app"})
                cur.pop(k, None)
                continue
            if not last or last["kind"] == "stopped":
                h["events"].append({"date": r.get("medicine_start") or e["date"], "kind": "started", "dose": dose,
                                    "note": " · ".join(x for x in (r.get("medicine_for"), src) if x), "source": "app"})
            elif dose and dose != last["dose"]:
                h["events"].append({"date": r.get("medicine_start") or e["date"], "kind": "changed", "dose": dose, "note": "", "source": "app"})
            h["name"] = r["medicine"]
            h["form"] = r.get("medicine_form") or ""
            cur[k] = {**r, "generic": info["generic"], "class": info["class"], "intent": info["intent"], "dose": dose,
                      "atc": info.get("atc") or "",
                      "since": next((x["date"] for x in reversed(h["events"]) if x["kind"] == "started"), "")}
    for h in history.values():
        h["events"].sort(key=lambda e: e["date"] or "9999")
    allergies, seen = [], set()
    for e in reversed(encs):
        for r in (e["rows"] or {}).get("allergies") or []:
            if r.get("allergen") and r["allergen"].lower() not in seen:
                seen.add(r["allergen"].lower())
                allergies.append({"allergen": r["allergen"], "reaction": r.get("allergy_reaction") or "", "date": e["date"]})
    now = list(cur.values())
    return {"now": now, "allergies": allergies,
            "history": sorted(history.values(), key=lambda h: min((e["date"] for e in h["events"] if e["date"]), default="9999"))}


FAV_KEYS = ("medicine", "medicine_generic", "medicine_strength", "medicine_form", "dose_pattern", "dose_unit",
            "frequency", "food_timing", "route")


def favourites(con: sqlite3.Connection, limit: int = 10) -> list[dict]:
    """The clinic's own most-used prescriptions (Bahmni 'order sets'), learnt from use: none until a prescription
    has been written twice."""
    from collections import Counter

    rows: dict[tuple, dict] = {}
    for r in con.execute("SELECT e.encounter_id, e.row, e.concept, e.value FROM entries e JOIN encounters enc ON enc.id=e.encounter_id "
                         "WHERE e.voided=0 AND enc.voided=0 AND e.row>0 AND e.concept IN (%s)" % ",".join("?" * len(FAV_KEYS)),
                         FAV_KEYS):
        rows.setdefault((r["encounter_id"], r["row"]), {})[r["concept"]] = r["value"]
    c: Counter = Counter()
    keep = {}
    for r in rows.values():
        if r.get("medicine") and r.get("dose_pattern"):
            k = tuple(r.get(x) or "" for x in FAV_KEYS)
            c[k] += 1
            keep[k] = r
    return [{**keep[k], "uses": n} for k, n in c.most_common(limit) if n >= 2]


def history_of_changes(con: sqlite3.Connection, key: str) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT e.concept, e.value, e.voided_at, e.voided_by, n.value AS new_value, enc.date "
        "FROM entries e JOIN encounters enc ON enc.id=e.encounter_id LEFT JOIN entries n ON n.id=e.replaced_by "
        "WHERE enc.patient_key=? AND e.voided=1 ORDER BY e.voided_at DESC", (key,))]


# ---------------------------------------------------------------- materialize
def _latest(con, key: str) -> dict[str, str]:
    """most recent non-voided single value of every concept for this patient"""
    out = {}
    for r in con.execute(
            "SELECT e.concept, e.value FROM entries e JOIN encounters enc ON enc.id=e.encounter_id "
            "WHERE enc.patient_key=? AND enc.voided=0 AND e.voided=0 AND e.row=0 ORDER BY enc.date, e.id", (key,)):
        out[r["concept"]] = r["value"]
    return out


# Search rows made from typed visits and papers. A patient carried over from the Excel import keeps the rest of
# their search rows (name, phones, History note lines, workbook text), which only the import made.
ENTRY_FIELDS = ("medicine", "symptom", "diagnosis", "visit note", "document", "allergy", "lab test",
                "clinic number", "National ID", "Health ID", "ID number")


NOT_VISITS = ("story", "details")  # records kept as encounters that are not visits to the clinic


def imported(key: str) -> bool:
    """A patient carried over from the clinic's Excel workbooks: their name and details live in the patients row
    the import wrote, not in typed visits. Patients registered in Aangan have keys app:<n>."""
    return bool(key) and not key.startswith("app:")


def materialize(con: sqlite3.Connection, key: str) -> int | None:
    if imported(key):
        return _materialize_imported(con, key)
    cs = dic.concepts()
    latest = _latest(con, key)
    muni = latest.get("municipality")
    ward = latest.get("ward")
    if muni and ward:
        muni = f"{muni}-{str(ward).removesuffix('.0')}"
    addr = ", ".join(x for x in (latest.get("tole"), muni, latest.get("district"), latest.get("address_text")) if x)
    fields = dict(name=latest.get("name"), mobile=latest.get("mobile"), phones=latest.get("mobile") or "",
                  dob=latest.get("dob"), sex=latest.get("sex"), address=addr or None,
                  profession=latest.get("profession"), family_history=latest.get("family_history"),
                  accompanied_by=latest.get("accompanied_by"), referred_by=latest.get("referred_by"),
                  email=latest.get("email"))
    if not fields["name"]:
        return None
    if con.execute("SELECT 1 FROM patients WHERE key=?", (key,)).fetchone():
        con.execute(f"UPDATE patients SET {', '.join(k + '=?' for k in fields)} WHERE key=?", (*fields.values(), key))
    else:
        con.execute(f"INSERT INTO patients(key, {', '.join(fields)}) VALUES (?{', ?' * len(fields)})",
                    (key, *fields.values()))
    p = con.execute("SELECT id FROM patients WHERE key=?", (key,)).fetchone()
    if not p:
        return None
    pid = p["id"]

    con.execute("DELETE FROM observations WHERE patient_id=? AND source_id=-1", (pid,))
    con.execute("DELETE FROM search WHERE patient_id=?", (pid,))
    return _derive(con, key, pid, latest, cs, identity=True)


def _materialize_imported(con: sqlite3.Connection, key: str) -> int | None:
    """A visit or paper added in Aangan for a patient carried over from an import. Their earlier visits stay as the import
    wrote them; only what was typed or added in Aangan is made again, so the new visit counts. Their details (name,
    phone, address...) stay as the import wrote them too, except those corrected in Aangan (details_overlay)."""
    p = con.execute("SELECT id FROM patients WHERE key=?", (key,)).fetchone()
    if not p:
        return None
    pid = p["id"]
    con.execute("DELETE FROM observations WHERE patient_id=? AND source_id=-1", (pid,))
    con.execute(f"DELETE FROM search WHERE patient_id=? AND field IN ({','.join('?' * len(ENTRY_FIELDS))})",
                (pid, *ENTRY_FIELDS))
    _apply_details(con, key, pid)
    return _derive(con, key, pid, _latest(con, key), dic.concepts(), identity=False)


# ---------------------------------------------------------------- corrected details of an imported patient
# A patient whose record came from an import has their name, phones, address and other details only in the patients
# row the import wrote. Those are corrected in Aangan like any saved record (directive 2081, §35): through a
# "details" record holding the details as the import gave them, which is then corrected with a kind and a reason,
# by the owner at once or by anyone else with the owner's approval (corrections.py). The patients row is made again
# from it, so the import's own tables and files are never changed, and every old value stays in the record.
DETAILS_FORM = "details"
# patients column <- the concept that corrects it; phones and address are made from several (see details_overlay)
DETAIL_COLUMNS = {"name": "name", "mobile": "mobile", "dob": "dob", "sex": "sex", "email": "email",
                  "profession": "profession", "family_history": "family_history",
                  "accompanied_by": "accompanied_by", "referred_by": "referred_by"}
ADDRESS_CONCEPTS = ("tole", "municipality", "ward", "district", "province", "address_text")
IMPORTED_BY = "Imported record"


def details_encounter(con: sqlite3.Connection, key: str):
    return con.execute("SELECT * FROM encounters WHERE patient_key=? AND form=? AND voided=0 ORDER BY id LIMIT 1",
                       (key, DETAILS_FORM)).fetchone()


def _phones(text) -> list[str]:
    return [x.strip() for x in re.split(r"[,;/]", str(text or "")) if x.strip()]


def details_baseline(con: sqlite3.Connection, key: str) -> int | None:
    """The details record of an imported patient, made the first time one of their details is corrected: the
    details as the import gave them, entered by "Imported record". Returns its encounter id."""
    have = details_encounter(con, key)
    if have:
        return have["id"]
    p = con.execute("SELECT * FROM patients WHERE key=?", (key,)).fetchone()
    if not p or not imported(key):
        return None
    sex = {"M": "Male", "F": "Female", "O": "Other"}.get(str(p["sex"] or "").strip().upper(), p["sex"])
    mobile = (p["mobile"] or "").strip()
    other = [x for x in _phones(p["phones"]) if x != mobile]
    if not mobile and other:
        mobile = other.pop(0)
    raw = {"name": p["name"], "mobile": mobile, "phone_other": ", ".join(other), "dob": p["dob"], "sex": sex,
           "email": p["email"], "address_text": p["address"], "profession": p["profession"],
           "family_history": p["family_history"], "accompanied_by": p["accompanied_by"], "referred_by": p["referred_by"]}
    ts = _now()
    eid = con.execute("INSERT INTO encounters(patient_key, form, date, entered_by, created_at, form_version) "
                      "VALUES (?,?,?,?,?,?)", (key, DETAILS_FORM, dt.date.today().isoformat(), IMPORTED_BY, ts, 0)).lastrowid
    for cid, v in raw.items():
        if v is None or not str(v).strip():
            continue
        clean, err = dic.validate(cid, str(v).strip())
        if err or clean in (None, ""):
            continue  # a value the form cannot hold (e.g. a date of birth not written as a date) stays as imported
        _insert(con, eid, cid, 0, clean, IMPORTED_BY, ts)
    return eid


def details_overlay(con: sqlite3.Connection, key: str) -> dict:
    """The patients columns the details record decides: a column is taken from it once any of its values was
    recorded there (and so may since be corrected or cleared); every other column keeps what the import wrote."""
    enc = details_encounter(con, key)
    if not enc:
        return {}
    ever = {r[0] for r in con.execute("SELECT DISTINCT concept FROM entries WHERE encounter_id=?", (enc["id"],))}
    now = {r["concept"]: r["value"] for r in con.execute(
        "SELECT concept, value FROM entries WHERE encounter_id=? AND voided=0 AND row=0 ORDER BY id", (enc["id"],))}
    out = {col: now.get(cid) or None for col, cid in DETAIL_COLUMNS.items() if cid in ever}
    if ever & {"mobile", "phone_other"}:
        out["phones"] = ", ".join(x for x in (now.get("mobile"), now.get("phone_other")) if x) or None
    if ever & set(ADDRESS_CONCEPTS):
        muni, ward = now.get("municipality"), now.get("ward")
        if muni and ward:
            muni = f"{muni}-{str(ward).removesuffix('.0')}"
        out["address"] = ", ".join(x for x in (now.get("tole"), muni, now.get("district"), now.get("address_text")) if x) or None
    return out


IDENTITY_SEARCH = ("name", "phone", "address", "email", "profession", "referred_by", "accompanied_by", "dob")


def _apply_details(con: sqlite3.Connection, key: str, pid: int) -> None:
    fields = details_overlay(con, key)
    if not fields:
        return
    con.execute(f"UPDATE patients SET {', '.join(k + '=?' for k in fields)} WHERE id=?", (*fields.values(), pid))
    p = con.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    # the corrected details are found by search in place of the imported ones
    con.execute(f"DELETE FROM search WHERE patient_id=? AND field IN ({','.join('?' * len(IDENTITY_SEARCH))})",
                (pid, *IDENTITY_SEARCH))
    rows = []
    for fld, value, weight in [("name", p["name"], 10), *(("phone", x, 10) for x in _phones(p["phones"])),
                               ("address", p["address"], 5), ("email", p["email"], 3), ("profession", p["profession"], 3),
                               ("referred_by", p["referred_by"], 5), ("accompanied_by", p["accompanied_by"], 5),
                               ("dob", p["dob"], 3)]:
        if value and str(value).strip():
            text = str(value).strip()
            rows.append((pid, fld, text, weight, roman_text(text), skeleton_text(text)))
    con.executemany("INSERT INTO search(patient_id, field, display, weight, raw, skel) VALUES (?,?,?,?,?,?)", rows)


def refresh_imported(con: sqlite3.Connection) -> int:
    """Bring the visit count, dates and search up to date for Excel patients who have visits or papers added in
    Aangan (versions before 1.2.3 left them out). Changes nothing that was recorded. Returns how many patients'
    visit count or last visit changed."""
    keys = [r[0] for r in con.execute(
        "SELECT DISTINCT patient_key FROM encounters WHERE voided=0 UNION SELECT DISTINCT patient_key FROM documents")]
    changed = 0
    for key in filter(imported, keys):
        before = con.execute("SELECT n_visits, last_visit FROM patients WHERE key=?", (key,)).fetchone()
        if before and _materialize_imported(con, key) is not None:
            after = con.execute("SELECT n_visits, last_visit FROM patients WHERE key=?", (key,)).fetchone()
            changed += tuple(before) != tuple(after)
    con.commit()
    return changed


def _derive(con, key, pid, latest, cs, identity: bool) -> int:
    rows = []

    def add(fld, display, weight, extra=""):
        if display and str(display).strip():
            text = f"{display} {extra}".strip()
            rows.append((pid, fld, str(display).strip(), weight, roman_text(text), skeleton_text(text)))

    if identity:  # an Excel patient's name, phones and address are searched from what the import wrote
        add("name", latest.get("name"), 10)
        add("phone", latest.get("mobile"), 10)
        add("phone", latest.get("phone_other"), 10)
        for fld, cid in (("referred_by", "referred_by"), ("accompanied_by", "accompanied_by"), ("profession", "profession"),
                         ("email", "email"), ("dob", "dob")):
            add(fld, latest.get(cid), 5 if fld in ("referred_by", "accompanied_by") else 3)
        for cid in ("tole", "municipality", "district", "province", "address_text"):
            add("address", latest.get(cid), 5)
            if cid in ("municipality", "district") and latest.get(cid):
                add("address", dic.place_ne(cid, latest.get(cid)), 5)  # Nepali name finds it too
    cn = con.execute("SELECT clinic_id FROM registry WHERE key=?", (key,)).fetchone()
    if cn:
        add("clinic number", cn["clinic_id"], 10)
    add("National ID", latest.get("national_id"), 10)
    add("Health ID", latest.get("health_id"), 10)
    add("ID number", latest.get("id_document_number"), 10)

    dates = set()
    lab_last: dict[str, tuple[str, float]] = {}  # the latest typed value of each lab test, for the Lab test tab
    for enc in con.execute("SELECT id, date, form FROM encounters WHERE patient_key=? AND voided=0", (key,)):
        if enc["form"] not in NOT_VISITS:  # the Story so far box and corrected details are not visits
            dates.add(enc["date"])
        ents = con.execute("SELECT concept, row, value, value_num FROM entries WHERE encounter_id=? AND voided=0",
                           (enc["id"],)).fetchall()
        row_generic = {e["row"]: e["value"] for e in ents if e["concept"] == "medicine_generic"}
        for e in ents:
            c = cs.get(e["concept"])
            if not c:
                continue
            if c["class"] in TABLE_CLASSES and e["value_num"] is not None:
                con.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?)",
                            (pid, enc["date"], c["id"], e["value_num"], None, c["units"], -1))
                if c["class"] == "Lab" and (c["id"] not in lab_last or enc["date"] >= lab_last[c["id"]][0]):
                    lab_last[c["id"]] = (enc["date"], e["value_num"])
            elif c["id"] == "medicine":
                info = dic.drug_info(e["value"], row_generic.get(e["row"], ""))
                gen = info["generic"] or ""
                if gen.lower().startswith(e["value"].lower()):  # a name the list explains in brackets: say it once
                    gen = gen[len(e["value"]):].strip(" ()")
                add("medicine", e["value"] + (f" ({gen})" if gen and gen.lower() != e["value"].lower() else ""), 4,
                    " ".join(x for x in (info["generic"], info["class"]) if x))
            elif c["id"] == "allergen":
                add("allergy", f"Allergic to {e['value']}", 4)
            elif c["id"] == "condition":
                add("diagnosis", e["value"], 4)
            elif c["id"] == "chief_complaint":
                add("symptom", e["value"], 3)  # the Symptoms tab finds the main complaint
            elif c["id"].startswith("q_") and c["datatype"] != "Text":  # a question added in the Forms screen
                add("visit note", f"{c['name_en']}: {e['value']}{' ' + c['units'] if c.get('units') else ''}", 2, c["name_ne"])
            elif c["datatype"] == "Coded" and c["set"] not in ("identity", "medicines", "conditions", "allergies"):
                add("visit note", f"{c['name_en']}: {e['value']}", 2, c["name_ne"])  # e.g. Smoking / tobacco: Current
            elif c["datatype"] == "Text" and c["set"] not in ("identity", "address", "medicines", "allergies") and c["id"] not in (
                    "referred_by", "accompanied_by", "profession", "medicine_for") and not c["id"].startswith("dose_"):
                add("visit note", f"{c['name_en']}: {e['value']}", 2)
    for cid, (d, v) in lab_last.items():
        c = cs[cid]
        add("lab test", f"{c['name_en']}: {v:g} {c.get('units') or ''}".strip() + f" ({d})", 3,
            f"{cid.replace('_', ' ')} {c.get('synonyms') or ''}")
    from . import documents
    for t in documents.search_rows(con, key):
        add("document", t, 3)
    con.executemany("INSERT INTO search(patient_id, field, display, weight, raw, skel) VALUES (?,?,?,?,?,?)", rows)

    obs_dates = {r[0] for r in con.execute("SELECT DISTINCT date FROM observations WHERE patient_id=?", (pid,))}
    all_dates = sorted(obs_dates | dates)
    if all_dates:
        con.execute("UPDATE patients SET first_visit=?, last_visit=?, n_visits=? WHERE id=?",
                    (all_dates[0], all_dates[-1], len(all_dates), pid))
    return pid
