"""R8a-R8e: the HMIS monthly sheet. Counts from the clinic's own register for one Bikram Sambat month, arranged the way
Nepal's HMIS monthly reporting form asks for them, to copy into the facility's monthly report on paper or in DHIS2.
Directive 2081 §33-36. Three forms, each in its 2082/83 edition (revised HMIS tools 2082/83, DoHS; copies in
Kakani-3 › Abhilekh): HMIS 9.3 for basic health facilities (health posts, PHCCs, urban health centres, community health
units), HMIS 9.4 for public hospitals and HMIS 9.5 for private and non-government facilities. The clinic chooses.

Counts only: no names, no values, no interpretation (rule 1). Aangan sends nothing anywhere; the clinic copies the
numbers. Visits go to one of two HMIS registers by the form they were saved with (its version's "HMIS register"
setting, R8e): outpatient (the default) or emergency service (HMIS 8.3), as the HMIS guideline 2082 fills the form.

1. Outpatients in the month (page 1, Hospital Services; on 9.3 the first table): New Clients Served and Total Clients
   Served, by the form's age groups (0-9, 10-14, 15-19, 20-59, 60-69, 70 and over) and sex. A new client is one whose
   outpatient visit is their first in this clinic in the Nepali fiscal year (from Shrawan 1): the HMIS master register
   gives a new registration number with the fiscal year in it, and HMIS counts new OPD visits again each year. Age is
   from the date of birth; when there is none, from the age the patient told at a visit, counted on from that visit's
   date. Typed-in lab reports and the Story box are not visits.

2. Emergency Services, Total Clients Served (page 1 of 9.4 and 9.5; 9.3 has no such table): every emergency-service
   visit in the month, by the same age groups and sex.

3. New outpatient morbidity by ICD-11 code and sex (section 18), from outpatient visits. A diagnosis counts as new in
   the month when it is the first time that patient has that ICD-11 code in the fiscal year (HMIS guideline 2082:
   section 18 counts the new patients of each disease; registration and codes start again each fiscal year, and a
   follow-up visit does not repeat the code). The code is the one the owner set on that answer in the form version
   the visit was saved with (B7, R3b); Aangan never guesses or converts a code. Answers to health-problem questions
   that have no ICD-11 code are listed separately, so the owner can see what to code. Each code is shown with the
   form's own row (serial number and name) printed with exactly that code, from register/dictionary/; where several
   rows share a code, all are shown and the clinic chooses.

4. Common emergency diseases by ICD-11 code and sex (section 18a), from emergency-service visits, counted the same
   way: the guideline fills 18a with the new patients of each disease in the emergency register (HMIS 8.3).

The two lines under section 18, Total New OPD Visits and Total Old (repeated) OPD Visits, come from table 1.
"""
from __future__ import annotations

import csv
import datetime as dt
import functools
import json
import os
import sqlite3

from . import bs
from . import dictionary as dic

# HMIS 9.3, 9.4 and 9.5 (2082/83 edition), page 1: the age groups as printed
AGE_GROUPS = ("0 - 9 Years", "10 - 14 Years", "15 - 19 Years", "20 - 59 Years", "60-69 Years", "≥70 Years")
UNKNOWN_AGE = "Age not known"
SEXES = ("Female", "Male", "Other")
UNKNOWN_SEX = "Sex not recorded"
NOT_VISITS = ("story", "lab_report", "details")
DICTIONARY = os.path.join(os.path.dirname(__file__), "dictionary")
EMERGENCY = "emergency"  # the form setting for the emergency service register (HMIS 8.3); "" is outpatient
# The three monthly reporting forms, 2082/83 edition. "emergency": whether page 1 has the Emergency Services table.
FORMS = {
    "9.3": {"title": "HMIS 9.3 Basic Health Facilities Monthly Reporting Form (2082/83 edition)", "emergency": False,
            "for": "Health posts, primary health care centres, urban health centres and community health units"},
    "9.4": {"title": "HMIS 9.4 Public Hospital Monthly Reporting Form (2082/83 edition)", "emergency": True,
            "for": "Government hospitals"},
    "9.5": {"title": "HMIS 9.5 Non-Public Health Facility Monthly Reporting Form (2082/83 edition)", "emergency": True,
            "for": "Private and non-government hospitals, clinics and doctors"},
}
DEFAULT_FORM = "9.5"


def _form(form: str) -> str:
    if form not in FORMS:
        raise ValueError("Choose HMIS 9.3, 9.4 or 9.5.")
    return form


@functools.lru_cache(maxsize=8)
def form_rows(form: str = DEFAULT_FORM, section: str = "18") -> tuple[dict, ...]:
    """Section 18 or 18a of one form, every row as printed (register/dictionary/hmis9X_section18[a].csv, written by
    tools/read_hmis_form.py from the official PDF)."""
    path = os.path.join(DICTIONARY, f"hmis{_form(form).replace('.', '')}_section{section}.csv")
    with open(path, encoding="utf-8") as f:
        return tuple(csv.DictReader(line for line in f if not line.startswith("#")))


def rows_for(code: str, form: str = DEFAULT_FORM, section: str = "18") -> list[dict]:
    """The form's rows printed with exactly this ICD-11 code. Several rows can share one code (for example Pneumonia
    and Severe pneumonia); then the clinic chooses the row. Aangan never splits a count or maps one code to another."""
    return [{"sn": r["sn"], "name": r["name"], "group": r["group"], "only": r["only"]}
            for r in form_rows(form, section) if r["icd11"] and r["icd11"] == code]


def services(con: sqlite3.Connection) -> dict[tuple[str, int], str]:
    """{(form, version): HMIS register} for every published form version: the register a visit belongs to is the one
    set on the form version it was saved with, so changing the setting later never moves an earlier visit."""
    out = {}
    for r in con.execute("SELECT key, version, data FROM dict_versions WHERE kind='form'"):
        try:
            out[(r["key"], r["version"])] = json.loads(r["data"]).get("service") or ""
        except (TypeError, ValueError):
            continue
    return out


def period(year: int, month: int) -> tuple[str, str]:
    """The AD first and last day of a BS month."""
    if not (1 <= month <= 12):
        raise ValueError("Choose a month from Baisakh to Chaitra.")
    try:
        start = bs.to_ad(year, month, 1)
        nxt = bs.to_ad(year + 1, 1, 1) if month == 12 else bs.to_ad(year, month + 1, 1)
    except (ValueError, IndexError, KeyError):
        raise ValueError("That year is outside the Bikram Sambat calendar Aangan knows.") from None
    return start.isoformat(), (nxt - dt.timedelta(days=1)).isoformat()


def _years_between(born: dt.date, on: dt.date) -> int:
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def age_group(on: str, dob: str | None, stated: tuple[float, str] | None) -> str:
    """The HMIS age group on a visit date, from the date of birth, else from the age the patient told (and when)."""
    day = dt.date.fromisoformat(on)
    if dob:
        try:
            born = dt.date.fromisoformat(dob[:10])
        except ValueError:
            born = None
        if born and born <= day:
            return _by_years(_years_between(born, day))
    if stated:
        age, when = stated
        try:
            told = dt.date.fromisoformat(when)
        except ValueError:
            return UNKNOWN_AGE
        return _by_years(int(age + (day - told).days / 365.25))
    return UNKNOWN_AGE


def _by_years(years: int) -> str:
    for limit, group in ((9, 0), (14, 1), (19, 2), (59, 3), (69, 4)):
        if years <= limit:
            return AGE_GROUPS[group]
    return AGE_GROUPS[5]


@functools.lru_cache(maxsize=8192)
def fiscal_year_start(on: str) -> str:
    """Shrawan 1 of the Nepali fiscal year that holds this date (the fiscal year runs Shrawan to Ashadh)."""
    y, m, _ = bs.to_bs(dt.date.fromisoformat(on))
    return bs.to_ad(y if m >= 4 else y - 1, 4, 1).isoformat()


def _sex(value: str | None) -> str:
    return value if value in SEXES else UNKNOWN_SEX


def _blank_row() -> dict:
    return {s: 0 for s in (*SEXES, UNKNOWN_SEX)}


def _schema_codes(raw: str | None, cache: dict) -> dict:
    """{question id: {answer: ICD-11 code}} from a visit's stored form version (cached: visits share versions)."""
    if raw not in cache:
        found = {}
        schema = json.loads(raw) if raw else {}
        for section in schema.get("sections", []):
            for q in section.get("concepts", []):
                codes = {a: c for a, c in (q.get("icd11") or {}).items() if c}
                if codes:
                    found[q["id"]] = codes
        cache[raw] = found
    return cache[raw]


def _answers(value: str) -> list[str]:
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return [value] if value else []
    if isinstance(parsed, list):
        return [str(a) for a in parsed if a]
    return [value] if value else []


def month(con: sqlite3.Connection, year: int, month_no: int, form: str = DEFAULT_FORM) -> dict:
    form = _form(form)
    frm, to = period(year, month_no)
    skip = ",".join("?" * len(NOT_VISITS))
    visits = con.execute(f"SELECT id, patient_key, date, form, form_version, form_schema FROM encounters WHERE voided=0 "
                         f"AND form NOT IN ({skip}) AND date <= ? ORDER BY date, id", (*NOT_VISITS, to)).fetchall()
    register_of = services(con)
    service = {v["id"]: register_of.get((v["form"], v["form_version"] or 0), "") for v in visits}
    people = {r["key"]: r for r in con.execute("SELECT key, sex, dob FROM patients")}
    first_visit: dict[tuple[str, str], int] = {}  # each patient's first outpatient visit in each fiscal year
    for v in visits:
        if service[v["id"]] != EMERGENCY:
            first_visit.setdefault((v["patient_key"], fiscal_year_start(v["date"])), v["id"])

    # the age each patient told, with the visit date it was told on (the latest before each visit is used)
    stated: dict[str, list[tuple[str, float]]] = {}
    for r in con.execute("SELECT enc.patient_key, enc.date, e.value_num FROM entries e JOIN encounters enc "
                         "ON enc.id=e.encounter_id WHERE e.voided=0 AND enc.voided=0 AND e.concept='age_stated' "
                         "AND e.value_num IS NOT NULL ORDER BY enc.date, enc.id"):
        stated.setdefault(r["patient_key"], []).append((r["date"], r["value_num"]))

    def told(key, on):
        before = [s for s in stated.get(key, []) if s[0] <= on]
        return (before[-1][1], before[-1][0]) if before else None

    rows = {g: {"new": _blank_row(), "all": _blank_row()} for g in (*AGE_GROUPS, UNKNOWN_AGE)}
    emergency_rows = {g: {"all": _blank_row()} for g in (*AGE_GROUPS, UNKNOWN_AGE)}
    for v in (v for v in visits if v["date"] >= frm):
        p = people.get(v["patient_key"])
        if not p:
            continue
        group = age_group(v["date"], p["dob"], told(v["patient_key"], v["date"]))
        sex = _sex(p["sex"])
        if service[v["id"]] == EMERGENCY:
            emergency_rows[group]["all"][sex] += 1
            continue
        rows[group]["all"][sex] += 1
        if first_visit[v["patient_key"], fiscal_year_start(v["date"])] == v["id"]:
            rows[group]["new"][sex] += 1

    # morbidity: every coded answer up to the month's end, to know whether a code is new for that patient; outpatient
    # and emergency visits are counted apart, as the two registers are
    cache: dict = {}
    schema_of = {v["id"]: v["form_schema"] for v in visits}
    coded_concepts = {q for raw in set(schema_of.values()) for q in _schema_codes(raw, cache)}
    conditions = [c for c, info in dic.concepts().items() if info.get("set") == "conditions" and info.get("datatype") == "Coded"]
    wanted = coded_concepts | set(conditions)
    first_code: dict[tuple[str, str, str, str], str] = {}  # (register, patient, code, fiscal year) -> first date
    labels: dict[tuple[str, str], set] = {}
    uncoded: dict[str, int] = {}
    if wanted:
        marks = ",".join("?" * len(wanted))
        for r in con.execute(
                f"SELECT enc.id, enc.patient_key, enc.date, e.concept, e.value FROM entries e JOIN encounters enc "
                f"ON enc.id=e.encounter_id WHERE e.voided=0 AND enc.voided=0 AND enc.form NOT IN ({skip}) "
                f"AND enc.date <= ? AND e.concept IN ({marks}) ORDER BY enc.date, enc.id, e.row, e.id",
                (*NOT_VISITS, to, *wanted)):
            codes = _schema_codes(schema_of.get(r["id"]), cache).get(r["concept"], {})
            reg = service.get(r["id"], "")
            for answer in _answers(r["value"]):
                code = codes.get(answer)
                if code:
                    year_key = (reg, r["patient_key"], code, fiscal_year_start(r["date"]))
                    if year_key not in first_code:
                        first_code[year_key] = r["date"]
                        if r["date"] >= frm:
                            labels.setdefault((reg, code), set()).add(answer)
                elif r["concept"] in conditions and r["date"] >= frm:
                    uncoded[answer] = uncoded.get(answer, 0) + 1
    morbidity: dict[tuple[str, str], dict] = {}
    for (reg, key, code, _), date in first_code.items():
        if date < frm:
            continue
        p = people.get(key)
        section = "18a" if reg == EMERGENCY else "18"
        row = morbidity.setdefault((reg, code), {"code": code, "answers": sorted(labels.get((reg, code), ())),
                                                 "form_rows": rows_for(code, form, section), **_blank_row()})
        row[_sex(p["sex"] if p else None)] += 1

    def total(table, part):
        return {s: sum(table[g][part][s] for g in table) for s in (*SEXES, UNKNOWN_SEX)}

    def coded(reg):
        return sorted((r for (g, _), r in morbidity.items() if g == reg), key=lambda r: r["code"])

    has_emergency = any(service[v["id"]] == EMERGENCY for v in visits)
    return {
        "year": year, "month": month_no, "month_ne": bs.MONTHS_NE[month_no - 1], "from": frm, "to": to,
        "form_id": form, "form": FORMS[form]["title"],
        "forms": [{"id": k, "title": v["title"], "for": v["for"]} for k, v in FORMS.items()],
        "sexes": [*SEXES, UNKNOWN_SEX],
        "outpatients": [{"age": g, **rows[g]} for g in (*AGE_GROUPS, UNKNOWN_AGE)],
        "fiscal_year_from": fiscal_year_start(frm),
        "outpatient_totals": {"new": total(rows, "new"), "all": total(rows, "all")},
        # the two lines under section 18: Total New OPD Visits and Total Old (repeated) OPD Visits
        "section18_totals": {"new": total(rows, "new"),
                             "old": {s: total(rows, "all")[s] - total(rows, "new")[s] for s in (*SEXES, UNKNOWN_SEX)}},
        "morbidity": coded(""),
        # page 1 Emergency Services (9.4, 9.5 only) and section 18a; the clinic marks emergency forms in Forms
        "emergency_table": FORMS[form]["emergency"],
        "emergency": [{"age": g, **emergency_rows[g]} for g in (*AGE_GROUPS, UNKNOWN_AGE)],
        "emergency_totals": {"all": total(emergency_rows, "all")},
        "emergency_morbidity": coded(EMERGENCY),
        "emergency_forms": has_emergency or any(v == EMERGENCY for v in register_of.values()),
        "uncoded": [{"answer": a, "times": n} for a, n in sorted(uncoded.items(), key=lambda x: (-x[1], x[0].casefold()))],
    }
