"""R8a: the HMIS monthly sheet. Counts from the clinic's own register for one Bikram Sambat month, arranged the way
Nepal's HMIS asks for them, to copy into the clinic's monthly report (HMIS 9.5, Non-Public Health Facility Monthly
Reporting Form, revised 2078/79), on paper or in the online system. Directive 2081 §33-36.

Counts only: no names, no values, no interpretation (rule 1). Aangan sends nothing anywhere; the clinic copies the
numbers. Two tables:

1. Outpatients in the month (HMIS 9.5, page 1, Hospital Services): New Clients Served and Total Clients Served, by the
   form's age groups (0-9, 10-14, 15-19, 20-59, 60-69, 70 and over) and sex. A new client is one whose visit is their
   first in this clinic in the Nepali fiscal year (from Shrawan 1): the HMIS master register gives a new registration
   number with the fiscal year in it, and HMIS counts new OPD visits again each year. Age is from the date of birth;
   when there is none, from the age the patient told at a visit, counted on from that visit's date. Typed-in lab
   reports and the Story box are not visits.

2. New outpatient morbidity by ICD-11 code and sex (HMIS 9.5, section 18). A diagnosis counts as new in the month when
   it is the first time that patient has that ICD-11 code in the fiscal year (HMIS guideline 2082: section 18 counts
   the new patients of each disease; registration and codes start again each fiscal year, and a follow-up visit
   does not repeat the code). The code is the one the owner set on that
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

# HMIS 9.5 (revised 2078/79), page 1, Hospital Services: the age groups as printed
AGE_GROUPS = ("0 - 9 Years", "10 - 14 Years", "15 - 19 Years", "20 - 59 Years", "60-69 Years", "≥70 Years")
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


def month(con: sqlite3.Connection, year: int, month_no: int) -> dict:
    frm, to = period(year, month_no)
    skip = ",".join("?" * len(NOT_VISITS))
    visits = con.execute(f"SELECT id, patient_key, date, form_schema FROM encounters WHERE voided=0 AND form NOT IN ({skip}) "
                         "AND date <= ? ORDER BY date, id", (*NOT_VISITS, to)).fetchall()
    people = {r["key"]: r for r in con.execute("SELECT key, sex, dob FROM patients")}
    first_visit: dict[tuple[str, str], int] = {}  # each patient's first visit in each fiscal year
    for v in visits:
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
    in_month = [v for v in visits if v["date"] >= frm]
    for v in in_month:
        p = people.get(v["patient_key"])
        if not p:
            continue
        group = age_group(v["date"], p["dob"], told(v["patient_key"], v["date"]))
        sex = _sex(p["sex"])
        rows[group]["all"][sex] += 1
        if first_visit[v["patient_key"], fiscal_year_start(v["date"])] == v["id"]:
            rows[group]["new"][sex] += 1

    # morbidity: every coded answer up to the month's end, to know whether a code is new for that patient
    cache: dict = {}
    schema_of = {v["id"]: v["form_schema"] for v in visits}
    coded_concepts = {q for raw in set(schema_of.values()) for q in _schema_codes(raw, cache)}
    conditions = [c for c, info in dic.concepts().items() if info.get("set") == "conditions" and info.get("datatype") == "Coded"]
    wanted = coded_concepts | set(conditions)
    first_code: dict[tuple[str, str, str], str] = {}  # (patient, code, fiscal year) -> first date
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
                    year_key = (r["patient_key"], code, fiscal_year_start(r["date"]))
                    if year_key not in first_code:
                        first_code[year_key] = r["date"]
                        if r["date"] >= frm:
                            labels.setdefault(code, set()).add(answer)
                elif r["concept"] in conditions and r["date"] >= frm:
                    uncoded[answer] = uncoded.get(answer, 0) + 1
    morbidity: dict[str, dict] = {}
    for (key, code, _), date in first_code.items():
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
        "fiscal_year_from": fiscal_year_start(frm),
        "outpatient_totals": {"new": total("new"), "all": total("all")},
        # the two lines under section 18: Total New OPD Visits and Total Old (repeated) OPD Visits
        "section18_totals": {"new": total("new"), "old": {s: total("all")[s] - total("new")[s] for s in (*SEXES, UNKNOWN_SEX)}},
        "morbidity": sorted(morbidity.values(), key=lambda r: r["code"]),
        "uncoded": [{"answer": a, "times": n} for a, n in sorted(uncoded.items(), key=lambda x: (-x[1], x[0].casefold()))],
    }
