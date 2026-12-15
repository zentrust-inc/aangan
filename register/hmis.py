"""R8a: the HMIS monthly sheet. Counts from the clinic's own register for one Bikram Sambat month, arranged the way
Nepal's HMIS asks for them, to copy into the clinic's monthly report (HMIS 9.5, Non-Public Health Facility Monthly
Reporting Form, revised 2078/79), on paper or in the online system. Directive 2081 §33-36.

Counts only: no names, no values, no interpretation (rule 1). Aangan sends nothing anywhere; the clinic copies the
numbers. Two tables:

1. Outpatient visits in the month, by the HMIS age groups and sex: new patients (their first visit in this register
   falls in the month) and all visits. Age is from the date of birth; when there is none, from the age the patient
   told at a visit, counted on from that visit's date. Ages under one year need a date of birth; without one they are
   "age not known". Typed-in lab reports and the Story box are not visits.

2. New outpatient morbidity by ICD-11 code and sex (HMIS 9.5, section 18). A diagnosis counts as new in the month when
   it is the first time that patient has that ICD-11 code in the register. The code is the one the owner set on that
   answer in the form version the visit was saved with (B7, R3b); Aangan never guesses or converts a code. Answers
   to health-problem questions that have no ICD-11 code are listed separately, so the owner can see what to code.
   Each code is shown with the form's own row (serial number and name) printed with exactly that code, from
   register/dictionary/hmis95_section18.csv. Where several rows share a code, all are shown and the clinic chooses.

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

# HMIS 9.5 age groups (also HMIS 9.3 and 9.4). Days apply under one year.
AGE_GROUPS = ("0-7 days", "8-28 days", "29 days-<1 year", "1-4 years", "5-14 years", "15-19 years", "20-29 years",
              "30-39 years", "40-49 years", "50-59 years", "60-69 years", "70 years and over")
UNKNOWN_AGE = "Age not known"
SEXES = ("Female", "Male", "Other")
UNKNOWN_SEX = "Sex not recorded"
NOT_VISITS = ("story", "lab_report")
FORM_ROWS = os.path.join(os.path.dirname(__file__), "dictionary", "hmis95_section18.csv")


@functools.lru_cache(maxsize=1)
def form_rows() -> tuple[dict, ...]:
    """Section 18 of HMIS 9.5 (revised 2078/79), every row as printed (register/dictionary/hmis95_section18.csv)."""
    with open(FORM_ROWS, encoding="utf-8") as f:
        return tuple(csv.DictReader(line for line in f if not line.startswith("#")))


def rows_for(code: str) -> list[dict]:
    """The form's rows printed with exactly this ICD-11 code. Several rows can share one code (for example Pneumonia
    and Severe pneumonia); then the clinic chooses the row. Aangan never splits a count or maps one code to another."""
    return [{"sn": r["sn"], "name": r["name"], "group": r["group"], "only": r["only"]}
            for r in form_rows() if r["icd11"] and r["icd11"] == code]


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
            days = (day - born).days
            if days <= 7:
                return AGE_GROUPS[0]
            if days <= 28:
                return AGE_GROUPS[1]
            years = _years_between(born, day)
            if years < 1:
                return AGE_GROUPS[2]
            return _by_years(years)
    if stated:
        age, when = stated
        try:
            told = dt.date.fromisoformat(when)
        except ValueError:
            return UNKNOWN_AGE
        if age < 1:
            return UNKNOWN_AGE  # days matter under one year; a told age can't place them
        return _by_years(int(age + (day - told).days / 365.25))
    return UNKNOWN_AGE


def _by_years(years: int) -> str:
    for limit, group in ((4, 3), (14, 4), (19, 5), (29, 6), (39, 7), (49, 8), (59, 9), (69, 10)):
        if years <= limit:
            return AGE_GROUPS[group]
    return AGE_GROUPS[11]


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


def month(con: sqlite3.Connection, year: int, month_no: int) -> dict:
    frm, to = period(year, month_no)
    skip = ",".join("?" * len(NOT_VISITS))
    visits = con.execute(f"SELECT id, patient_key, date, form_schema FROM encounters WHERE voided=0 AND form NOT IN ({skip}) "
                         "AND date <= ? ORDER BY date, id", (*NOT_VISITS, to)).fetchall()
    people = {r["key"]: r for r in con.execute("SELECT key, sex, dob FROM patients")}
    first_visit: dict[str, int] = {}  # the id of each patient's first visit in the register
    for v in visits:
        first_visit.setdefault(v["patient_key"], v["id"])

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
    in_month = [v for v in visits if v["date"] >= frm]
    for v in in_month:
        p = people.get(v["patient_key"])
        if not p:
            continue
        group = age_group(v["date"], p["dob"], told(v["patient_key"], v["date"]))
        sex = _sex(p["sex"])
        rows[group]["all"][sex] += 1
        if first_visit[v["patient_key"]] == v["id"]:
            rows[group]["new"][sex] += 1

    # morbidity: every coded answer up to the month's end, to know whether a code is new for that patient
    cache: dict = {}
    schema_of = {v["id"]: v["form_schema"] for v in visits}
    coded_concepts = {q for raw in set(schema_of.values()) for q in _schema_codes(raw, cache)}
    conditions = [c for c, info in dic.concepts().items() if info.get("set") == "conditions" and info.get("datatype") == "Coded"]
    wanted = coded_concepts | set(conditions)
    first_code: dict[tuple[str, str], str] = {}
    labels: dict[str, set] = {}
    uncoded: dict[str, int] = {}
    if wanted:
        marks = ",".join("?" * len(wanted))
        for r in con.execute(
                f"SELECT enc.id, enc.patient_key, enc.date, e.concept, e.value FROM entries e JOIN encounters enc "
                f"ON enc.id=e.encounter_id WHERE e.voided=0 AND enc.voided=0 AND enc.form NOT IN ({skip}) "
                f"AND enc.date <= ? AND e.concept IN ({marks}) ORDER BY enc.date, enc.id, e.row, e.id",
                (*NOT_VISITS, to, *wanted)):
            codes = _schema_codes(schema_of.get(r["id"]), cache).get(r["concept"], {})
            for answer in _answers(r["value"]):
                code = codes.get(answer)
                if code:
                    if (r["patient_key"], code) not in first_code:
                        first_code[r["patient_key"], code] = r["date"]
                        if r["date"] >= frm:
                            labels.setdefault(code, set()).add(answer)
                elif r["concept"] in conditions and r["date"] >= frm:
                    uncoded[answer] = uncoded.get(answer, 0) + 1
    morbidity: dict[str, dict] = {}
    for (key, code), date in first_code.items():
        if date < frm:
            continue
        p = people.get(key)
        row = morbidity.setdefault(code, {"code": code, "answers": sorted(labels.get(code, ())), "form_rows": rows_for(code),
                                          **_blank_row()})
        row[_sex(p["sex"] if p else None)] += 1

    def total(part):
        return {s: sum(rows[g][part][s] for g in rows) for s in (*SEXES, UNKNOWN_SEX)}

    return {
        "year": year, "month": month_no, "month_ne": bs.MONTHS_NE[month_no - 1], "from": frm, "to": to,
        "form": "HMIS 9.5 (Non-Public Health Facility Monthly Reporting Form, revised 2078/79)",
        "sexes": [*SEXES, UNKNOWN_SEX],
        "outpatients": [{"age": g, **rows[g]} for g in (*AGE_GROUPS, UNKNOWN_AGE)],
        "outpatient_totals": {"new": total("new"), "all": total("all")},
        # the two lines under section 18: Total New OPD Visits and Total Old (repeated) OPD Visits
        "section18_totals": {"new": total("new"), "old": {s: total("all")[s] - total("new")[s] for s in (*SEXES, UNKNOWN_SEX)}},
        "morbidity": sorted(morbidity.values(), key=lambda r: r["code"]),
        "uncoded": [{"answer": a, "times": n} for a, n in sorted(uncoded.items(), key=lambda x: (-x[1], x[0].casefold()))],
    }
