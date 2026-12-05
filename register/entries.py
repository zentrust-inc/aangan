"""What is typed into the app: new patients, visits and corrections.

Nothing here is ever deleted. A correction voids the old entry (keeping who,
when and what replaced it) and adds a new one. These tables survive a
re-import from Excel; `materialize` turns them into the same patient rows,
lab-table values and search lines that the importer makes.
"""
from __future__ import annotations

import datetime as dt
import re
import sqlite3

from . import dictionary as dic
from . import pillars
from .textnorm import roman_text, skeleton_text

ENTRY_FIELDS = ("medicine", "symptom", "diagnosis", "visit note", "document", "allergy")
IDENTITY_FIELDS = ("name", "phone", "address", "referred_by", "accompanied_by", "profession", "email", "dob")
TABLE_CLASSES = ("Vital", "Lab", "Self-rating")  # numbers that go into the lab table on the patient page


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---------------------------------------------------------------- clinic numbers
def _next_clinic_number(con: sqlite3.Connection) -> int:
    row = con.execute("SELECT MAX(CAST(SUBSTR(clinic_id, 3) AS INTEGER)) FROM registry").fetchone()
    return (row[0] or 0) + 1


def assign_clinic_ids(con: sqlite3.Connection) -> int:
    """Give every patient without one a permanent number. Returns how many were new."""
    missing = con.execute(
        "SELECT key FROM patients WHERE key NOT IN (SELECT key FROM registry) "
        "ORDER BY COALESCE(first_visit, '9999'), name").fetchall()
    n = _next_clinic_number(con)
    for i, r in enumerate(missing):
        con.execute("INSERT INTO registry(key, clinic_id, origin, created_at) VALUES (?,?,?,?)",
                    (r["key"], f"Z-{n + i:05d}", "app" if r["key"].startswith("app:") else "excel", _now()))
    return len(missing)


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


def save(con: sqlite3.Connection, payload: dict, encounter_id: int | None = None) -> dict:
    form_name = payload.get("form") or ""
    if not dic.form(form_name):
        return {"errors": [f"unknown form {form_name}"]}
    date = payload.get("date") or dt.date.today().isoformat()
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        return {"errors": ["visit date must be YYYY-MM-DD"]}
    who = (payload.get("entered_by") or "").strip()[:60]
    if not who:
        return {"errors": ["please choose who is entering this"]}

    clean, errors = [], []
    for cid, row, raw, unit in _flatten(payload):
        v, err = dic.validate(cid, raw, unit)
        if err:
            errors.append(err)
        elif v is not None:
            clean.append((cid, row, v))
    errors += pillars.check({cid: v for cid, row, v in clean if row == 0})
    if errors:
        return {"errors": errors}

    key = payload.get("patient_key")
    if encounter_id:
        enc = con.execute("SELECT * FROM encounters WHERE id=? AND voided=0", (encounter_id,)).fetchone()
        if not enc:
            return {"errors": ["visit not found"]}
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
                    (key, f"Z-{_next_clinic_number(con):05d}", "app", _now()))
    elif not con.execute("SELECT 1 FROM patients WHERE key=?", (key,)).fetchone():
        return {"errors": ["patient not found"]}

    ts = _now()
    if encounter_id:
        con.execute("UPDATE encounters SET date=?, entered_by=? WHERE id=?", (date, who, encounter_id))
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
        # no longer has (the 61 signs, replaced by the Four Pillars on 5 Dec 2026)
        asked = {c["id"] for sec in dic.form(form_name)["sections"] for c in sec["concepts"]}
        # questions taken off the form since this visit are shown under "Answered on this visit" and can be cleared too
        asked |= {str(x) for x in payload.get("shown") or [] if str(x) in dic.concepts()}
        for k, o in old.items():
            if k not in seen and k[0] in asked:
                con.execute("UPDATE entries SET voided=1, voided_at=?, voided_by=? WHERE id=?", (ts, who, o["id"]))
    else:
        encounter_id = con.execute(
            "INSERT INTO encounters(patient_key, form, date, entered_by, created_at, form_version) VALUES (?,?,?,?,?,?)",
            (key, form_name, date, who, ts, dic.form(form_name).get("version", 0))).lastrowid
        for cid, row, v in clean:
            _insert(con, encounter_id, cid, row, v, who, ts)
    pid = materialize(con, key)
    con.commit()
    return {"patient_key": key, "patient_id": pid, "encounter_id": encounter_id}


def _insert(con, eid, cid, row, v, who, ts) -> int:
    return con.execute(
        "INSERT INTO entries(encounter_id, concept, row, value, value_num, entered_by, created_at) VALUES (?,?,?,?,?,?,?)",
        (eid, cid, row, str(v), v if isinstance(v, (int, float)) else None, who, ts)).lastrowid


def void_encounter(con: sqlite3.Connection, encounter_id: int, who: str, reason: str) -> dict:
    enc = con.execute("SELECT patient_key FROM encounters WHERE id=? AND voided=0", (encounter_id,)).fetchone()
    if not enc:
        return {"errors": ["visit not found"]}
    con.execute("UPDATE encounters SET voided=1, void_reason=? WHERE id=?", (f"{who}: {reason}"[:300], encounter_id))
    pid = materialize(con, enc["patient_key"])
    con.commit()
    return {"patient_id": pid}


# ---------------------------------------------------------------- reading back
def encounters_for(con: sqlite3.Connection, key: str) -> list[dict]:
    cs = dic.concepts()
    out = []
    for e in con.execute("SELECT * FROM encounters WHERE patient_key=? AND voided=0 ORDER BY date DESC, id DESC", (key,)):
        vals, rows = {}, {}
        for r in con.execute("SELECT concept, row, value FROM entries WHERE encounter_id=? AND voided=0 ORDER BY row, id",
                             (e["id"],)):
            c = cs.get(r["concept"])
            if r["row"]:
                rows.setdefault(c["set"] if c else "other", {}).setdefault(r["row"], {})[r["concept"]] = r["value"]
            else:
                vals[r["concept"]] = r["value"]
        out.append({"id": e["id"], "form": e["form"], "form_version": e["form_version"], "date": e["date"], "entered_by": e["entered_by"],
                    "values": vals, "rows": {s: [rows[s][i] for i in sorted(rows[s])] for s in rows}})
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


def medicine_timeline(con: sqlite3.Connection, key: str, pid: int | None = None) -> dict:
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
                                       "intent": info["intent"], "events": []})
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
            cur[k] = {**r, "generic": info["generic"], "class": info["class"], "intent": info["intent"], "dose": dose,
                        "since": next((x["date"] for x in reversed(h["events"]) if x["kind"] == "started"), "")}
    # medicines named in the Excel History note (same categories; kept apart as their own source)
    excel, stopped_all = [], None
    if pid is not None:
        from .story import condition_of
        for r in con.execute("SELECT * FROM history_meds WHERE patient_id=? ORDER BY line_no", (pid,)):
            if r["kind"].startswith("stopped ") and not r["generic"]:  # "No medications": stops what is written above it
                scope = r["kind"].split(" ", 1)[1]
                for x in excel:
                    h = history[x["key"]]
                    ev = [e for e in h["events"] if e["source"] == "excel"]
                    if ev and ev[-1]["kind"] != "stopped" and (scope == "all" or condition_of(h["class"]) == scope):
                        h["events"].append({"date": r["date"] or "", "kind": "stopped", "dose": "", "source": "excel",
                                            "note": {"earlier line": "date from an earlier line · ", "year worked out": "year worked out · "}.get(
                                                r["date_basis"], "") + r["line"]})
                if scope == "all":
                    stopped_all = {"date": r["date"] or "", "line": r["line"]}
                continue
            k = re.sub(r"[^a-z0-9+]", "", (r["generic"] or r["written"]).lower())
            h = history.setdefault(k, {"name": r["written"][:1].upper() + r["written"][1:], "generic": r["generic"], "class": r["class"],
                                       "intent": r["intent"], "events": []})
            h["events"].append({"date": r["date"] or "", "kind": r["kind"], "dose": r["dose"] or "", "source": "excel",
                                "note": {"earlier line": "date from an earlier line · ", "year worked out": "year worked out · "}.get(
                                    r["date_basis"], "") + r["line"]})
            if k not in {x["key"] for x in excel}:
                excel.append({"key": k, "medicine": r["written"][:1].upper() + r["written"][1:], "generic": r["generic"], "class": r["class"],
                              "intent": r["intent"]})
    for h in history.values():  # an Excel line with no date is above the first dated line, so it comes first
        h["events"].sort(key=lambda e: (e["date"] or ("0000" if e["source"] == "excel" else "9999"), e["source"] != "excel"))
    # medicines still going on at the end of the History note (not stopped, not after a "no medications" line)
    excel_now = [x for x in excel if history[x["key"]]["events"] and history[x["key"]]["events"][-1]["kind"] != "stopped"]
    if stopped_all and excel_now:
        stopped_all = None  # something was started again after it
    allergies, seen = [], set()
    for e in reversed(encs):
        for r in (e["rows"] or {}).get("allergies") or []:
            if r.get("allergen") and r["allergen"].lower() not in seen:
                seen.add(r["allergen"].lower())
                allergies.append({"allergen": r["allergen"], "reaction": r.get("allergy_reaction") or "", "date": e["date"]})
    now = list(cur.values())
    return {"now": now, "excel": excel_now, "stopped_all": stopped_all, "allergies": allergies,
            "history": sorted(history.values(), key=lambda h: min((e["date"] for e in h["events"] if e["date"]), default="9999"))}


FAV_KEYS = ("medicine", "medicine_generic", "medicine_strength", "medicine_form", "dose_pattern", "dose_unit",
            "frequency", "food_timing", "route")


def favourites(con: sqlite3.Connection, limit: int = 10) -> list[dict]:
    """The clinic's own most-used prescriptions (Bahmni 'order sets', learnt from use). Until the app has been used,
    the medicines most often named in the History notes are offered without a dose."""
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
    out = [{**keep[k], "uses": n} for k, n in c.most_common(limit) if n >= 2]
    if len(out) < limit:
        have = {o["medicine"].lower() for o in out}
        for m in sorted(dic.medicines(), key=lambda m: -int(m.get("notes mentioning it") or 0)):
            if len(out) >= limit:
                break
            name = m["as written"].title() if m["as written"] != m["generic"] else m["generic"]
            if name.lower() not in have and m.get("status", "") != "please check":
                out.append({"medicine": name, "medicine_generic": m["generic"], "uses": 0})
                have.add(name.lower())
    return out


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


def materialize(con: sqlite3.Connection, key: str) -> int | None:
    cs = dic.concepts()
    latest = _latest(con, key)
    if key.startswith("app:"):
        muni = latest.get("municipality")
        ward = latest.get("ward")
        if muni and ward:
            muni = f"{muni}-{str(ward).removesuffix('.0')}"
        addr = ", ".join(x for x in (latest.get("tole"), muni, latest.get("district"), latest.get("address_text")) if x)
        fields = dict(name=latest.get("name"), mobile=latest.get("mobile"), phones=latest.get("mobile") or "",
                      dob=latest.get("dob"), sex=latest.get("sex"), address=addr or None,
                      profession=latest.get("profession"), family_history=latest.get("family_diabetes"),
                      accompanied_by=latest.get("accompanied_by"), referred_by=latest.get("referred_by"),
                      email=latest.get("email"), t2d_duration_at_first_visit=latest.get("diabetes_since"))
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
    if key.startswith("app:"):
        con.execute("DELETE FROM search WHERE patient_id=?", (pid,))
    else:
        con.execute(f"DELETE FROM search WHERE patient_id=? AND field IN ({','.join('?' * len(ENTRY_FIELDS))})",
                    (pid, *ENTRY_FIELDS))

    rows = []

    def add(fld, display, weight, extra=""):
        if display and str(display).strip():
            text = f"{display} {extra}".strip()
            rows.append((pid, fld, str(display).strip(), weight, roman_text(text), skeleton_text(text)))

    if key.startswith("app:"):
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

    dates = set()
    for enc in con.execute("SELECT id, date, form FROM encounters WHERE patient_key=? AND voided=0", (key,)):
        if enc["form"] != "story":  # a correction to the Story so far box is not a visit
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
            elif c["id"] == "medicine":
                info = dic.drug_info(e["value"], row_generic.get(e["row"], ""))
                gen = info["generic"] or ""
                if gen.lower().startswith(e["value"].lower()):  # e.g. "Zenmet (Ayurvedic ...)": say it once
                    gen = gen[len(e["value"]):].strip(" ()")
                add("medicine", e["value"] + (f" ({gen})" if gen and gen.lower() != e["value"].lower() else ""), 4,
                    " ".join(x for x in (info["generic"], info["class"]) if x))
            elif c["id"] == "allergen":
                add("allergy", f"Allergic to {e['value']}", 4)
            elif c["id"] == "condition":
                add("diagnosis", e["value"], 4)
            elif c["set"] == "zen_checklist":
                add("symptom", f"{c['name_en']} ({e['value'].lower()})", 3, c["name_ne"])
            elif c["set"] == "four_pillars" and c["datatype"] == "Coded":
                scale = {str(x["value"]): x["en"] for x in pillars.bank()["scale"]}
                add("visit note", f"{c['name_en']}: {scale.get(e['value'], e['value'])}", 2, c["name_ne"])
            elif c["id"].startswith("q_") and c["datatype"] != "Text":  # a question added in the Forms screen
                add("visit note", f"{c['name_en']}: {e['value']}{' ' + c['units'] if c.get('units') else ''}", 2, c["name_ne"])
            elif c["set"] == "yearly_check":
                add("visit note", f"{c['name_en']}: {e['value']}", 2, c["name_ne"])
            elif c["datatype"] == "Text" and c["set"] not in ("identity", "address", "medicines", "allergies") and c["id"] not in (
                    "referred_by", "accompanied_by", "profession", "medicine_for") and not c["id"].startswith("dose_"):
                add("visit note", f"{c['name_en']}: {e['value']}", 2)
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


def materialize_all(con: sqlite3.Connection) -> dict:
    """After an import: bring back app patients, re-apply app entries, number everyone."""
    keys = [r[0] for r in con.execute(
        "SELECT key FROM registry WHERE origin='app' UNION SELECT DISTINCT patient_key FROM encounters WHERE voided=0 "
        "UNION SELECT DISTINCT patient_key FROM documents WHERE voided=0")]
    orphans = 0
    for k in keys:
        if materialize(con, k) is None:
            orphans += 1
            con.execute("INSERT INTO review(kind, detail, patient_ids) VALUES (?,?,?)",
                        ("entries without a patient", f"visits typed for {k} no longer match an Excel file", ""))
    new = assign_clinic_ids(con)
    # clinic numbers are searchable for every patient
    con.execute("DELETE FROM search WHERE field='clinic number'")
    con.executemany("INSERT INTO search(patient_id, field, display, weight, raw, skel) VALUES (?,?,?,?,?,?)",
                    [(r["id"], "clinic number", r["clinic_id"], 10, r["clinic_id"].lower(), r["clinic_id"].lower())
                     for r in con.execute("SELECT p.id, g.clinic_id FROM patients p JOIN registry g ON g.key=p.key")])
    return {"app patients and visits re-applied": len(keys), "new clinic numbers": new, "orphaned entries": orphans}
