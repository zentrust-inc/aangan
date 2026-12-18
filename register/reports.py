"""Reports on the clinic's own data (B4): counts for a period, and a list of patients found by their answers.

Everything here is read from the register on this PC. Nothing is sent anywhere, nothing is written, and nothing is
added to what was recorded: counts, and the answers as they were typed. No averages, ranges, flags or words about
what a value means.

A report is asked for as {"from": "YYYY-MM-DD" | "", "to": "YYYY-MM-DD", "where": [{"q", "op", "v"}], "measure": q}:
  - the patients are those seen (any visit or typed lab report) between from and to;
  - each condition looks at the patient's whole record up to the end date; a number uses its latest reading;
  - the measure is one number question, shown as each listed patient's readings in the period.
"""
from __future__ import annotations

from bisect import bisect_left
import csv
import datetime as dt
import io
import json
import sqlite3

from . import bs
from . import dictionary as dic

NUMBER, CHOICE, CHECKLIST, DATE, TEXT = "number", "choice", "checklist", "date", "text"
KINDS = {"Numeric": NUMBER, "Calculated": NUMBER, "Coded": CHOICE, "YesNo": CHOICE,
         "Multi": CHECKLIST, "Date": DATE}
OPS = {NUMBER: ("any", "ge", "le", "eq"), CHOICE: ("any", "is", "contains"), CHECKLIST: ("any", "has"),
       DATE: ("any", "from", "until"), TEXT: ("any", "contains")}
OP_WORDS = {"any": "is recorded", "ge": "is at least", "le": "is at most", "eq": "is", "is": "is", "has": "includes",
            "from": "is on or after", "until": "is on or before", "contains": "contains"}
NOT_ASKABLE = {"name", "mobile", "phone_other", "email"}  # who someone is: found with the search box, not here
MAX_CONDITIONS = 3
MAX_LISTED = 1000  # rows sent to the screen; the download has them all
MAX_MONTHS = 36    # a longer period is counted by BS year

_SNAPSHOT = {
    "encounters": "SELECT id, patient_key, form, date, voided FROM encounters WHERE voided=0 AND form NOT IN ('story','details')",
    "entries": "SELECT e.id,e.encounter_id,e.concept,e.value,e.value_num,e.row,e.voided FROM entries e "
               "JOIN encounters v ON v.id=e.encounter_id WHERE e.voided=0 AND v.voided=0 AND v.form NOT IN ('story','details')",
    "patients": "SELECT id,key,name,sex,mobile,dob FROM patients",
    "registry": "SELECT key,clinic_id FROM registry",
}


def snapshot(con):
    return {table: [list(row) for row in con.execute(sql)] for table, sql in _SNAPSHOT.items()}


def run_snapshot(payload, request, concepts, forms):
    """Run the clinic's B4 counting code on a report-only in-memory copy."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""CREATE TABLE encounters(id,patient_key,form,date,voided);
        CREATE TABLE entries(id,encounter_id,concept,value,value_num,row,voided);
        CREATE TABLE patients(id,key,name,sex,mobile,dob);
        CREATE TABLE registry(key,clinic_id);""")
    try:
        for table, width in (("encounters", 5), ("entries", 7), ("patients", 6), ("registry", 2)):
            con.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * width)})", payload[table])
        return run(con, parse(request, concepts=concepts), concepts=concepts, form_labels=forms)
    finally:
        con.close()


def _kind(c: dict | None) -> str | None:
    if not c or c.get("datatype") == "Label":
        return None
    return KINDS.get(c.get("datatype"), TEXT)


def _visits(con: sqlite3.Connection):
    """Every visit and typed lab report in use, oldest first. The Story box is a note about the patient, not a visit."""
    return con.execute("SELECT id, patient_key, form, date FROM encounters WHERE voided=0 AND form NOT IN ('story','details') "
                       "ORDER BY date, id").fetchall()


def questions(con: sqlite3.Connection) -> list[dict]:
    """The questions that have at least one saved answer, with what kind of answer each has."""
    cs = dic.concepts()
    used = [r[0] for r in con.execute(
        "SELECT DISTINCT e.concept FROM entries e JOIN encounters enc ON enc.id=e.encounter_id "
        "WHERE e.voided=0 AND enc.voided=0 AND enc.form NOT IN ('story','details')")]
    out = []
    for cid in used:
        c = cs.get(cid)
        kind = _kind(c)
        if not kind or cid in NOT_ASKABLE:
            continue
        answers = (["Yes", "No"] if c.get("datatype") == "YesNo" else list(c.get("answers") or [])) if kind in (CHOICE, CHECKLIST) else []
        out.append({"id": cid, "name_en": c.get("name_en") or cid, "name_ne": c.get("name_ne") or "", "kind": kind,
                    "units": c.get("units") or "", "answers": answers,
                    # a list that grows from use (health problems, medicines): typed, with the list as suggestions
                    "free": kind == CHOICE and (c.get("set") == "conditions" or cid == "medicine")})
    return sorted(out, key=lambda q: q["name_en"].casefold())


# ---------------------------------------------------------------- the request
def _iso(s, what):
    try:
        return dt.date.fromisoformat(str(s)).isoformat()
    except ValueError:
        raise ValueError(f"{what} must be a date (YYYY-MM-DD).") from None


def parse(raw: dict, today: str | None = None, *, concepts=None) -> dict:
    """Check a report request. Raises ValueError with a plain sentence."""
    if not isinstance(raw, dict):
        raise ValueError("The report could not be read.")
    cs = dic.concepts() if concepts is None else concepts
    to = _iso(raw.get("to") or today or dt.date.today().isoformat(), "The end date")
    frm = _iso(raw["from"], "The start date") if raw.get("from") else ""
    if frm and frm > to:
        raise ValueError("The start date is after the end date.")
    where = []
    for w in (raw.get("where") or [])[:MAX_CONDITIONS + 1]:
        if not isinstance(w, dict):
            raise ValueError("A condition could not be read.")
        c = cs.get(w.get("q"))
        kind = _kind(c)
        if not kind or c["id"] in NOT_ASKABLE:
            raise ValueError("Choose a question for each condition.")
        op = w.get("op") or "any"
        if op not in OPS[kind]:
            raise ValueError(f"{c['name_en']}: choose how to compare.")
        v = w.get("v")
        if op != "any":
            if kind == NUMBER:
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    raise ValueError(f"{c['name_en']}: type a number.") from None
            elif kind == DATE:
                v = _iso(v, c["name_en"])
            else:
                v = str(v or "").strip()
                if not v:
                    raise ValueError(f"{c['name_en']}: type or choose what to look for.")
                listed = list(c.get("answers") or []) + (["Yes", "No"] if c.get("datatype") == "YesNo" else [])
                v = next((a for a in listed if a.casefold() == v.casefold()), v)  # as the form lists it
        where.append({"q": c["id"], "op": op, "v": v if op != "any" else None, "kind": kind})
    if len(where) > MAX_CONDITIONS:
        raise ValueError(f"A report can have up to {MAX_CONDITIONS} conditions.")
    measure = raw.get("measure") or None
    if measure and _kind(cs.get(measure)) != NUMBER:
        raise ValueError("The measure must be a number question.")
    return {"from": frm, "to": to, "where": where, "measure": measure}


def _number(r) -> float | None:
    if r["value_num"] is not None:
        return float(r["value_num"])
    try:
        return float(r["value"])
    except (TypeError, ValueError):
        return None


def _checked(value) -> list[str]:
    try:
        got = json.loads(value)
    except (TypeError, ValueError):
        return [value] if value else []
    return [str(x) for x in got] if isinstance(got, list) else [str(got)]


def _show(kind: str, r) -> str:
    if kind == NUMBER:
        n = _number(r)
        return "" if n is None else f"{n:g}"
    if kind == CHECKLIST:
        return ", ".join(_checked(r["value"]))
    return r["value"] or ""


def _matches(cond: dict, r) -> bool:
    kind, op, v = cond["kind"], cond["op"], cond["v"]
    if op == "any":
        return bool(_show(kind, r))
    if kind == NUMBER:
        n = _number(r)
        return n is not None and ((op == "ge" and n >= v) or (op == "le" and n <= v) or (op == "eq" and n == v))
    if op == "contains":  # typed text, or a list that grows from use (Medicine "metformin" finds every strength)
        return v.casefold() in _show(kind, r).casefold()
    if kind == CHECKLIST:
        return v.casefold() in (x.casefold() for x in _checked(r["value"]))
    if kind == CHOICE:
        return (r["value"] or "").casefold() == v.casefold()
    if kind == DATE:
        return bool(r["value"]) and ((op == "from" and r["value"] >= v) or (op == "until" and r["value"] <= v))
    return v.casefold() in (r["value"] or "").casefold()


# ---------------------------------------------------------------- counting
def _buckets(frm: str, to: str) -> list[dict]:
    """BS months from frm to to (or BS years, if there are more than MAX_MONTHS): label and AD first and last day."""
    a, b = dt.date.fromisoformat(frm), dt.date.fromisoformat(to)
    (ya, ma, _), (yb, mb, _) = bs.to_bs(a), bs.to_bs(b)
    by_year = (yb - ya) * 12 + mb - ma + 1 > MAX_MONTHS
    out, y, m = [], ya, (1 if by_year else ma)
    while (y, m) <= (yb, mb):
        start = bs.to_ad(y, m, 1)
        if by_year:
            end = bs.to_ad(y + 1, 1, 1) - dt.timedelta(days=1) if y + 1 < bs.FIRST_BS_YEAR + len(bs._table()) else b
            out.append({"label": f"{y}", "from": max(start, a).isoformat(), "to": min(end, b).isoformat()})
            y += 1
        else:
            nxt = (y + 1, 1) if m == 12 else (y, m + 1)
            end = bs.to_ad(*nxt, 1) - dt.timedelta(days=1)
            out.append({"label": f"{y} {bs.MONTHS_NE[m - 1]}", "from": max(start, a).isoformat(), "to": min(end, b).isoformat()})
            y, m = nxt
    return out


def _form_label(name: str) -> str:
    info = dic.form_info(name) or {}
    return "Lab report (typed in)" if name == "lab_report" else info.get("label_en") or name.replace("_", " ").capitalize()


def run(con: sqlite3.Connection, req: dict, limit: int | None = MAX_LISTED, *, include_codes: bool = False,
        concepts=None, form_labels=None) -> dict:
    cs = dic.concepts() if concepts is None else concepts
    def label(name):
        if form_labels is None or name == "lab_report":
            return _form_label(name)
        return form_labels.get(name) or name.replace("_", " ").capitalize()
    frm, to = req["from"], req["to"]
    visits = _visits(con)
    first_seen: dict[str, str] = {}
    for v in visits:
        first_seen.setdefault(v["patient_key"], v["date"])
    if not frm:
        frm = min(visits[0]["date"], to) if visits else to

    # Each visit belongs to one period bucket. Count it once, in date order.
    buckets = _buckets(frm, to)
    ends = [bucket["to"] for bucket in buckets]
    bucket_patients = [set() for _ in buckets]
    for bucket in buckets:
        bucket.update(visits=0, lab_reports=0, new_patients=0)
    forms: dict[str, int] = {}
    seen: dict[str, dict] = {}
    total_labs = total_visits = 0
    for v in visits:
        date = v["date"]
        if date < frm:
            continue
        if date > to:
            break
        key, form = v["patient_key"], v["form"]
        i = bisect_left(ends, date)
        bucket_patients[i].add(key)
        forms[form] = forms.get(form, 0) + 1
        patient = seen.setdefault(key, {"visits": 0})
        patient["last"] = date
        if form == "lab_report":
            buckets[i]["lab_reports"] += 1
            total_labs += 1
        else:
            buckets[i]["visits"] += 1
            patient["visits"] += 1
            total_visits += 1
    new = 0
    for date in first_seen.values():
        if frm <= date <= to:
            buckets[bisect_left(ends, date)]["new_patients"] += 1
            new += 1
    for bucket, keys in zip(buckets, bucket_patients):
        bucket["patients"] = len(keys)
    counts = {"visits": total_visits, "lab_reports": total_labs, "patients": len(seen), "new_patients": new,
              "months": buckets, "by_year": len(buckets) > 0 and buckets[0]["label"].isdigit(),
              "forms": sorted(({"form": f, "label": label(f), "visits": n} for f, n in forms.items()),
                              key=lambda x: -x["visits"])}

    # the answers the conditions and the measure need: the whole record up to the end date
    wanted = {w["q"] for w in req["where"]} | ({req["measure"]} if req["measure"] else set())
    answers: dict[tuple[str, str], list] = {}
    schemas: dict[int, dict] = {}
    latest_only = {w["q"] for w in req["where"] if w["kind"] == NUMBER} - {req["measure"]}
    if wanted and seen:
        marks = ",".join("?" * len(wanted))
        code_fields = ", enc.id AS visit_id, enc.form_schema" if include_codes else ""
        for r in con.execute(
                f"SELECT enc.patient_key, enc.date, e.concept, e.value, e.value_num{code_fields} FROM entries e "
                "JOIN encounters enc ON enc.id=e.encounter_id "
                f"WHERE e.voided=0 AND enc.voided=0 AND enc.form NOT IN ('story','details') AND enc.date <= ? AND e.concept IN ({marks}) "
                "ORDER BY enc.date DESC, enc.id DESC, e.row DESC, e.id DESC", (to, *wanted)):
            key, concept = r["patient_key"], r["concept"]
            if key not in seen:
                continue
            if concept in latest_only:
                if (key, concept) not in answers and _number(r) is not None:
                    answers[key, concept] = [r]
            else:
                answers.setdefault((key, concept), []).append(r)
        for rows in answers.values():
            rows.reverse()

    def recorded_codes(r, kind):
        # A visit saved before coding has no assigned code. Use only its stored definition.
        visit_id = r["visit_id"]
        if visit_id not in schemas:
            schema = json.loads(r["form_schema"]) if r["form_schema"] else {}
            schemas[visit_id] = {q["id"]: q for s in schema.get("sections", []) for q in s["concepts"] if q["id"] in wanted}
        q = schemas[visit_id].get(r["concept"], {})
        choices = _checked(r["value"]) if kind == CHECKLIST else [r["value"]]
        codes = [q.get("loinc", ""), *((q.get(key) or {}).get(answer, "") for answer in choices for key in ("icd11", "icd10"))]
        return "; ".join(dict.fromkeys(code for code in codes if code))

    found = []
    for key in seen:
        shown = []
        for cond in req["where"]:
            rows = [r for r in answers.get((key, cond["q"]), []) if _show(cond["kind"], r)]
            if cond["kind"] == NUMBER:  # the latest reading decides
                rows = rows[-1:]
            hits = [r for r in rows if _matches(cond, r)]
            if not hits:
                break
            last = hits[-1]
            shown.append({"value": _show(cond["kind"], last), "date": last["date"]})
            if include_codes:
                shown[-1]["code"] = recorded_codes(last, cond["kind"])
        else:
            found.append((key, shown))

    unit = cs[req["measure"]].get("units") or "" if req["measure"] else ""
    keys = [k for k, _ in found]
    info = {}
    if keys:
        for r in con.execute(f"SELECT p.id, p.key, p.name, p.sex, p.mobile, p.dob, g.clinic_id FROM patients p "
                             f"LEFT JOIN registry g ON g.key=p.key WHERE p.key IN ({','.join('?' * len(keys))})", keys):
            info[r["key"]] = dict(r)
    people = []
    for key, shown in found:
        p = info.get(key)
        if not p:
            continue
        readings = []
        if req["measure"]:
            for r in answers.get((key, req["measure"]), []):
                n = _number(r)
                if n is not None and frm <= r["date"] <= to:
                    readings.append([r["date"], n])
                    if include_codes:
                        readings[-1].append(recorded_codes(r, NUMBER))
        people.append({"id": p["id"], "name": p["name"], "clinic_id": p["clinic_id"], "sex": p["sex"] or "",
                       "mobile": p["mobile"] or "", "dob": p["dob"] or "",
                       "last_visit": seen[key]["last"], "visits": seen[key]["visits"], "shown": shown, "readings": readings})
    people.sort(key=lambda p: ((p["name"] or "").casefold(), p["clinic_id"] or ""))

    def describe(w):
        c = cs[w["q"]]
        v = "" if w["op"] == "any" else f" {w['v']:g}" if isinstance(w["v"], float) else f" {w['v']}"
        unit_text = f" {c.get('units')}" if w["kind"] == NUMBER and w["op"] != "any" and c.get("units") else ""
        latest = "latest " if w["kind"] == NUMBER and w["op"] != "any" else ""
        return f"{latest}{c['name_en']} {OP_WORDS[w['op']]}{v}{unit_text}".strip()

    return {"from": frm, "to": to, "counts": counts,
            "conditions": [describe(w) for w in req["where"]],
            "measure": {"q": req["measure"], "name_en": cs[req["measure"]]["name_en"], "units": unit} if req["measure"] else None,
            "matched": len(people), "with_reading": sum(1 for p in people if p["readings"]),
            "patients": people[:limit] if limit else people, "listed": min(len(people), limit or len(people))}


# ---------------------------------------------------------------- the download
def _bs_text(iso: str) -> str:
    try:
        y, m, d = bs.to_bs(dt.date.fromisoformat(iso))
    except ValueError:
        return ""
    return f"{y}-{m:02d}-{d:02d}"


def csv_bytes(result: dict) -> bytes:
    """The list as a CSV file Excel opens with Nepali intact (UTF-8 with a byte order mark)."""
    out = io.StringIO()
    w = csv.writer(out)
    head = ["Clinic number", "Name", "Sex", "Date of birth", "Mobile", "Visits in period", "Last seen (AD)", "Last seen (BS)"]
    for c in result["conditions"]:
        head += [c, c + " · code", c + " · date"]
    m = result["measure"]
    if m:
        label = m["name_en"] + (f" ({m['units']})" if m["units"] else "")
        head += [f"{label} · readings in period", f"{label} · first", f"{label} · first code", f"{label} · first date",
                 f"{label} · latest", f"{label} · latest code", f"{label} · latest date"]
    w.writerow(head)
    for p in result["patients"]:
        row = [p["clinic_id"] or "", p["name"], p["sex"], p["dob"], p["mobile"], p["visits"], p["last_visit"], _bs_text(p["last_visit"])]
        for s in p["shown"]:
            row += [s["value"], s.get("code", ""), s["date"]]
        if m:
            rd = p["readings"]
            row.append(len(rd))
            for reading in (rd[0], rd[-1]) if rd else (None, None):
                if reading:
                    row += [f"{reading[1]:g}", reading[2] if len(reading) > 2 else "", reading[0]]
                else:
                    row += ["", "", ""]
        w.writerow(row)
    w.writerow([])
    w.writerow([f"Seen {result['from']} to {result['to']}. Made by Aangan from the clinic's own records; values as recorded, nothing added."])
    from . import clinic
    if clinic.FACILITY_CODE:
        w.writerow([f"Health Facility Registry code: {clinic.FACILITY_CODE}"])
    return "﻿".encode() + out.getvalue().encode("utf-8")
