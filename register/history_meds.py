"""Medicines named in the Excel History notes, put into the same categories as medicines entered in the app.

Only what the line says is kept: the name as written, a dose if one is written ("500 mg", "1-0-1", "bd"),
the date on that line (or the nearest date written above it, marked as such), and whether the line says
the medicine was stopped or reduced. Nothing is guessed beyond that.
"""
from __future__ import annotations

import datetime as dt
import re

from . import dictionary as dic

STOP_RX = re.compile(r"\b(stop+e?d?|stopping|off|discontinued?|withdrawn|band|bandh?a|quit|not taking)\b|बन्द", re.I)
# "No medications", "discontinued all medications", "not taking sugar medications": every medicine (or every medicine
# of one condition) written above this line is taken as stopped on this line's date. Later lines can start them again.
NO_MEDS_RX = re.compile(r"\b(?:no|without|not taking|not on|discontinued|stopped|off)\s+(?:any\s+|all\s+)?"
                        r"(?:(?P<c1>sugar|diabetes|dm|bp|htn|pressure)\s+)?(?:medications?|medicines?|meds)\b|"
                        r"\ball\s+(?:(?P<c2>sugar|diabetes|dm|bp|htn|pressure)\s+)?(?:medications?|medicines?)\s+"
                        r"(?:discontinued|stopped)\b", re.I)
SCOPE = {"sugar": "diabetes", "diabetes": "diabetes", "dm": "diabetes", "t2dm": "diabetes", "bp": "bp", "htn": "bp",
         "pressure": "bp", "hypertension": "bp"}
CONDITION_WORD_RX = re.compile(r"\b(sugar|diabetes|dm|t2dm|bp|htn|hypertension)\b", re.I)
REDUCE_RX = re.compile(r"\b(reduced?|reducing|tapere?d?|tapering|half|decreased?|lowered)\b", re.I)
START_RX = re.compile(r"\b(start(ed)?|add(ed)?|begin|began|new|prescribed|given|switch(ed)? to|changed to)\b", re.I)
STRENGTH_RX = re.compile(r"\b\d+(?:\.\d+)?\s?(?:mg|mcg|µg|g|ml|iu|units?)\b", re.I)
PATTERN_RX = re.compile(r"(?<![\d/.-])[0-9½]+(?:\.5)?(?:\s*-\s*[0-9½]+(?:\.5)?){2,4}(?![\d/.-])")
FREQ_RX = re.compile(r"\b(od|bd|bid|tds|tid|qid|hs|sos|once daily|twice daily|thrice daily|once a day|twice a day|"
                     r"alternate days?|weekly|before (?:breakfast|lunch|dinner|meals?)|after (?:breakfast|lunch|dinner|meals?)|"
                     r"empty stomach|at night|morning|evening)\b", re.I)


# a medicine name not on the clinic list: a word written just before a strength ("Hypolyp 10 mg"), looked up in the
# DDA list (brand or generic). Lab words and units of lab results ("mg/dL") are not medicines.
CANDIDATE_RX = re.compile(r"(?<![A-Za-z])(?P<w>[A-Za-z][A-Za-z]{3,})(?:[ -](?:sr|xr|er|mr|m|h|plus|forte))?\s*(?:\(|-|\s)?\s*"
                          r"\d+(?:\.\d+)?\s*(?:mg|mcg|iu|units?)\b(?!\s*/)", re.I)
NOT_MEDICINE = {"insulin", "tablet", "tablets", "tab", "tabs", "vitamin", "dose", "total", "about", "taking", "with", "from",
                "sugar", "fasting", "glucose", "acid", "uric", "microalbumin", "albumin", "protein", "creatinine",
                "cholesterol", "urea", "hbaic", "level", "only", "after", "before", "daily", "night", "morning", "evening",
                "reduced", "increased", "stopped", "started", "given", "then", "also", "each", "upto", "till", "every",
                "take", "took", "half", "full", "more", "less", "extra", "plus", "start", "stop", "same", "give", "used",
                "using", "since", "last", "next", "once", "twice", "thrice", "week", "weekly", "month", "days", "hours",
                "approx", "around", "almost", "over", "under", "above", "below", "than", "this", "that", "when", "where"}


def _matcher():
    meds = dic.medicine_lookup()
    words = sorted(meds, key=len, reverse=True)
    rx = re.compile(r"(?<![a-z])(" + "|".join(re.escape(w).replace(r"\ ", r"[\s-]+") for w in words) + r")(?![a-z])", re.I)
    return rx, meds


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
# real month names only: "Novorapid 16" is not 16 November
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?(?![a-z])"
YEARLESS = re.compile(r"^\s*(?:(?P<d1>\d{1,2})(?:st|nd|rd|th)?[ \-/.,]*" + _MON.replace("(jan", "(?P<m1>jan") +
                      r"|" + _MON.replace("(jan", "(?P<m2>jan") + r"[ \-/.,]*(?P<d2>\d{1,2})\b)", re.I)


def line_dates(history: str, first_date, first_visit: str | None = None) -> list[tuple[str | None, str]]:
    """For every line: (ISO date, basis). basis is "this line", "earlier line", or "year worked out" for a line
    such as "26 June" written without a year: the year is carried on from the last full date (or the first
    visit) and moves on by one when the month goes back, as a running log does."""
    out, last, basis = [], None, ""
    cur = dt.date.fromisoformat(first_visit) if first_visit else None
    for line in (history or "").splitlines():
        d = first_date(line)
        if d:
            last, basis = d, "this line"
            cur = dt.date.fromisoformat(d)
            out.append((d, "this line"))
            continue
        m = YEARLESS.match(line)
        if m and cur:
            mon = MONTHS.index((m.group("m1") or m.group("m2"))[:3].lower()) + 1
            day = int(m.group("d1") or m.group("d2"))
            year = cur.year + (1 if mon < cur.month - 1 else 0)
            try:
                d0 = dt.date(year, mon, day)
            except ValueError:
                d0 = None
            if d0 and d0 <= dt.date.today():
                cur, last, basis = d0, d0.isoformat(), "year worked out"
                out.append((last, basis))
                continue
        out.append((last, "earlier line" if last else ""))
    return out


def parse(history: str, first_date, first_visit: str | None = None) -> list[dict]:
    """first_date(text) -> ISO date or None (the importer's date reader); first_visit gives the year for lines
    dated without one."""
    if not history:
        return []
    rx, meds = _matcher()
    out = []
    dates = line_dates(history, first_date, first_visit)
    for n, line in enumerate(history.splitlines(), 1):
        d, basis = dates[n - 1]
        nm = NO_MEDS_RX.search(line)
        if nm:
            word = nm.group("c1") or nm.group("c2") or ""
            if not word:  # "HTN - no medication": the condition named elsewhere on the line sets the scope
                cw = CONDITION_WORD_RX.findall(line)
                word = cw[0] if len({SCOPE[w.lower()] for w in cw}) == 1 else ""
            scope = SCOPE.get(word.lower(), "all")
            out.append({"line_no": n, "date": d, "date_basis": basis, "written": nm.group(0), "generic": "",
                        "class": "", "intent": "", "atc": "", "dose": "", "kind": f"stopped {scope}",
                        "line": line.strip()[:500]})
        hits = list(rx.finditer(line))
        for i, m in enumerate(hits):
            written = m.group(1)
            med = meds.get(re.sub(r"[\s-]+", lambda x: "-" if "-" in x.group() else " ", written.lower()))
            if not med:
                continue
            # the words that belong to this medicine: up to the next medicine name on the same line
            seg = line[m.end(): hits[i + 1].start() if i + 1 < len(hits) else len(line)]
            info = dic.drug_info(written, med["generic"])
            dose = " ".join(x.group(0) for x in (STRENGTH_RX.search(seg), PATTERN_RX.search(seg), FREQ_RX.search(seg)) if x)
            around = line[max(0, m.start() - 25): m.end() + 40]
            kind = "stopped" if STOP_RX.search(around) else "reduced" if REDUCE_RX.search(around) else \
                "started" if START_RX.search(around) else "mentioned"
            out.append({"line_no": n, "date": d, "date_basis": basis,
                        "written": written, "generic": info["generic"], "class": info["class"], "intent": info["intent"],
                        "atc": info["atc"], "dose": dose, "kind": kind, "line": line.strip()[:500]})
        for m in CANDIDATE_RX.finditer(line):  # names not on the clinic list
            if any(h.start() <= m.start("w") < h.end() or m.start("w") <= h.start() < m.end() for h in hits):
                continue
            word = m.group("w")
            if word.lower() in NOT_MEDICINE:
                continue
            found = dic.dda_lookup(word) or (dic.dda_lookup("insulin " + word) if line[max(0, m.start() - 9):m.start()].lower().strip().endswith("insulin") else None)
            if not found and not word[:1].isupper():
                continue  # a lower-case word on neither list is most likely ordinary text, not a medicine name
            seg = line[m.end("w"):]
            dose = " ".join(x.group(0) for x in (STRENGTH_RX.search(seg[:20]), PATTERN_RX.search(seg[:40]), FREQ_RX.search(seg[:40])) if x)
            around = line[max(0, m.start() - 25): m.end() + 40]
            kind = "stopped" if STOP_RX.search(around) else "reduced" if REDUCE_RX.search(around) else \
                "started" if START_RX.search(around) else "mentioned"
            out.append({"line_no": n, "date": d, "date_basis": basis, "written": word,
                        "generic": found["generic"] if found else "", "class": found["class"] if found else "",
                        "intent": "" if found else "name not found", "atc": found["atc"] if found else "",
                        "dose": dose, "kind": kind, "line": line.strip()[:500]})
    return out
