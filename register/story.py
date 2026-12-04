"""Story so far: each long-term condition with when it was known, its first medicine, what changed, and what
is taken now.

Old patients: most History notes open with lines written before the first dated line, e.g.
    "Sitamet SR (Metformin 1000 mg/ Sitagliptin 50 mg) - BD - 24 yr".
That is what the patient was taking when they first came, and for how long. A start year is worked out as
first visit minus that duration and always shown as "about", next to the line it came from.
The Excel "Duration of T2D" gives when diabetes was known. Nothing else is guessed.

Corrections typed on the patient page (form "story") and the Conditions part of the first-visit form win.
"""
from __future__ import annotations

import datetime as dt
import re

from . import dictionary as dic

MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?(?![a-z])"  # real month names only: "Novorapid 16" is not 16 November
# a dated line, with or without a year ("26 June", "June 26", "2019-06-26", "26/6/19")
DATED = re.compile(r"^\s*(\d{1,2}(st|nd|rd|th)?[ \-/.,]*" + MON + r"|" + MON + r"[ \-/.,]*\d{1,2}\b|"
                   r"(?:0?[1-9]|[12]\d|3[01])[/.\-](?:0?[1-9]|1[0-2])[/.\-](?:\d{4}|\d{2})\b|"  # 26/6/19 (not a dose 10-0-10)
                   r"(?:19|20)\d\d[/.\-]\d{1,2}[/.\-]\d{1,2})", re.I)
DURATION = re.compile(r"(?:\bx\s*|\bfor\s+|-\s*)?(?P<n>\d+(?:\.\d+)?|half|one|two|three|four|five|six|seven|eight|nine|ten)"
                      r"\s*(?:\+\s*)?(?P<u>yrs?|years?|y|months?|mths?|mon|m|wks?|weeks?|days?)\b\.?"
                      r"\s*(?:back|ago|since)?\s*$", re.I)
SINCE_YEAR = re.compile(r"\b(?:since|from|in)\s+((?:19|20)\d\d)\b", re.I)
YEAR_ONLY = re.compile(r"^\s*((?:19|20)\d\d)\s*$")
WORDS = {"half": 0.5, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10}

# condition rows, in the order shown
CONDITIONS = [
    ("diabetes", "Diabetes", r"insulin|biguanide|sulfonylurea|glucosidase|dpp-4|sglt2|meglitinide|glp-1|glitazone"),
    ("bp", "Blood pressure", r"\barb\b|calcium channel|beta-blocker|diuretic|ace inhibitor|alpha-blocker"),
    ("thyroid", "Thyroid", r"thyroid"),
    ("lipid", "Cholesterol", r"statin|fibrate|ezetimibe"),
    ("antiplatelet", "Blood thinner", r"antiplatelet|anticoagulant"),
]
LABEL = {k: lbl for k, lbl, _ in CONDITIONS}
# words in a History line that name the condition itself ("HTN - 8 yr")
COND_WORDS = {"diabetes": r"\b(t2dm|t2d|dm|diabetes|diabetic|sugar)\b", "bp": r"\b(htn|hypertension|high bp|bp)\b",
              "thyroid": r"\b(hypothyroid\w*|hyperthyroid\w*|thyroid)\b", "lipid": r"\b(dyslipid\w*|cholesterol|lipid)\b"}
# Conditions answers (dictionary) -> row
ANSWER_ROW = {"type 2 diabetes": "diabetes", "type 1 diabetes": "diabetes", "prediabetes": "diabetes",
              "high blood pressure": "bp", "high cholesterol / triglycerides": "lipid", "hypothyroidism": "thyroid",
              "hyperthyroidism": "thyroid", "thyroid nodule": "thyroid"}


def _day(iso: str | None) -> str:
    """'2020-06-01' -> '1 Jun 2020' (written out by hand: Windows strftime has no %-d)"""
    try:
        d = dt.date.fromisoformat(iso or "")
    except ValueError:
        return iso or ""
    return f"{d.day} {d:%b %Y}"


def _nk(s: str) -> str:
    return re.sub(r"[^a-z0-9+]", "", (s or "").lower())


def condition_of(cls: str) -> str | None:
    c = (cls or "").lower()
    for key, _lbl, rx in CONDITIONS:
        if re.search(rx, c):
            return key
    return None


def years_ago(text: str, ref: str | None) -> dict | None:
    """'24 yr' / '6 months' / '2010' / 'since 2010' -> {year, about, text}; ref = ISO date it was said."""
    t = (text or "").strip()
    if not t:
        return None
    m = YEAR_ONLY.match(t) or SINCE_YEAR.search(t)
    if m:
        return {"year": int(m.group(1)), "about": False, "text": t}
    m = DURATION.search(t) or re.match(r"^\s*(?P<n>\d+(?:\.\d+)?)\s*$", t)
    if not m or not ref:
        return None
    n = WORDS.get(m.group("n").lower()) or float(m.group("n"))
    u = (m.groupdict().get("u") or "y").lower()
    days = n * (30.44 if u.startswith("m") and not u.startswith("mi") else 7 if u.startswith("w") else
                1 if u.startswith("d") else 365.25)
    try:
        d = dt.date.fromisoformat(ref) - dt.timedelta(days=days)
    except ValueError:
        return None
    return {"year": d.year, "about": True, "text": t}


def opening_block(history: str) -> list[tuple[int, str]]:
    """(line number, text) of the lines written before the first dated line."""
    out = []
    for n, line in enumerate((history or "").splitlines(), 1):
        s = re.sub(r"^\s*history\s*:?\s*", "", line, flags=re.I).strip()  # the box's own heading
        if not s:
            continue
        if DATED.match(s):
            break
        out.append((n, s))
    return out


def build(con, key: str, pid: int | None, medicines: dict | None = None) -> dict:
    p = con.execute("SELECT * FROM patients WHERE key=?", (key,)).fetchone()
    if not p:
        return {"rows": [], "before": []}
    first = p["first_visit"]
    rows: dict[str, dict] = {}

    def row(k: str, label: str | None = None) -> dict:
        return rows.setdefault(k, {"key": k, "label": label or LABEL.get(k, k), "since": None, "first_med": None,
                                   "changes": [], "now": [], "now_basis": "", "corrected": None})

    # 1. the opening block of the History note
    block = opening_block(p["history"] or "")
    block_lines = {n for n, _ in block}
    meds_by_line: dict[int, list] = {}
    if pid is not None:
        for r in con.execute("SELECT * FROM history_meds WHERE patient_id=? ORDER BY line_no", (pid,)):
            meds_by_line.setdefault(r["line_no"], []).append(dict(r))
    before, block_meds = [], set()
    for n, text in block:
        dur = years_ago(text, first) if (DURATION.search(text) or SINCE_YEAR.search(text)) else None
        meds = [m for m in meds_by_line.get(n, []) if not m["kind"].startswith("stopped ")]
        placed = False
        for m in meds:
            block_meds.add(_nk(m["generic"] or m["written"]))
            k = condition_of(m["class"])
            if not k:
                continue
            placed = True
            r = row(k)
            cand = {"name": m["written"], "generic": m["generic"], "year": dur["year"] if dur else None,
                    "about": bool(dur and dur["about"]), "line": text, "basis": "history"}
            cur = r["first_med"]
            if cur is None or (cand["year"] is not None and (cur["year"] is None or cand["year"] < cur["year"])):
                r["first_med"] = cand
        if not placed:
            hit = [k for k, rx in COND_WORDS.items() if re.search(rx, text, re.I)] if not meds else []
            if hit and dur:
                for k in hit:
                    r = row(k)
                    if r["since"] is None or dur["year"] < r["since"]["year"]:
                        r["since"] = {**dur, "line": text, "basis": "history"}
            else:
                before.append(text)

    # 2. "Duration of T2D" from the workbook header (or "Diabetes since" on the first-visit form)
    d = years_ago(p["t2d_duration_at_first_visit"] or "", first)
    if d:
        r = row("diabetes")
        r["since"] = {**d, "line": f"Duration of T2D: {p['t2d_duration_at_first_visit']}", "basis": "excel header"}

    # 3. changes and what is taken now, from the medicine timeline (History lines + app visits)
    med = medicines or {"history": [], "now": []}
    for h in med["history"]:
        k = condition_of(h["class"])
        if not k:
            continue
        r = row(k)
        evs = [e for e in h["events"] if e["date"]]
        dated_excel = [e for e in evs if e["source"] == "excel"]
        if dated_excel and _nk(h["generic"] or h["name"]) not in block_meds and dated_excel[0]["kind"] != "started":
            r["changes"].append({"date": dated_excel[0]["date"], "kind": "first written", "medicine": h["name"],
                                 "dose": dated_excel[0]["dose"], "source": "excel"})
        for e in evs:
            if e["kind"] in ("started", "stopped", "reduced", "changed"):
                r["changes"].append({"date": e["date"], "kind": e["kind"], "medicine": h["name"], "dose": e["dose"],
                                     "source": e["source"]})
    if med["now"]:
        for m in med["now"]:
            k = condition_of(m["class"])
            if k:
                row(k)["now"].append({"medicine": m["medicine"], "dose": m["dose"], "since": m.get("since", "")})
        for r in rows.values():
            r["now_basis"] = "latest visit in the app"
    else:  # Excel only: the medicines written on the last date that names any medicine of that condition
        for h in med["history"]:
            k = condition_of(h["class"])
            if not k:
                continue
            evs = [e for e in h["events"] if e["date"] and e["source"] == "excel"]
            if not evs or evs[-1]["kind"] == "stopped":
                continue
            r = row(k)
            r.setdefault("_last", {})[h["name"]] = (evs[-1]["date"], evs[-1]["dose"])
        for r in rows.values():
            last = r.pop("_last", None)
            if last:
                top = max(d for d, _ in last.values())
                r["now"] = [{"medicine": n, "dose": dose, "since": ""} for n, (d, dose) in last.items() if d == top]
                r["now_basis"] = f"last written in History ({_day(top)})"
            elif med.get("stopped_all"):
                r["now_basis"] = f"none: “{med['stopped_all']['line']}” in History ({_day(med['stopped_all']['date']) or 'no date'})"
            else:  # everything for this condition was stopped in the History note
                stops = [c for c in r["changes"] if c["kind"] == "stopped" and c["source"] == "excel"]
                if stops and not r["now"]:
                    r["now_basis"] = f"none since {_day(max(c['date'] for c in stops))} (History)"

    # 4. what was typed: Conditions on the first-visit form, and corrections from this box (latest wins)
    for e in con.execute("SELECT id, form, date, entered_by FROM encounters WHERE patient_key=? AND voided=0 "
                         "ORDER BY date, id", (key,)).fetchall():
        conds: dict[int, dict] = {}
        for x in con.execute("SELECT concept, row, value FROM entries WHERE encounter_id=? AND voided=0 AND row>0",
                             (e["id"],)):
            conds.setdefault(x["row"], {})[x["concept"]] = x["value"]
        for c in conds.values():
            name = c.get("condition")
            if not name:
                continue
            k = ANSWER_ROW.get(name.lower(), name.lower())
            r = row(k, LABEL.get(k, name))
            s = years_ago(c.get("condition_since", ""), e["date"])
            if c.get("condition_since"):
                r["since"] = {**(s or {"year": None, "about": False}), "text": c["condition_since"], "basis": "typed",
                              "line": ""}
            if c.get("condition_first_med") or c.get("condition_first_med_start"):
                st = years_ago(c.get("condition_first_med_start", ""), e["date"])
                r["first_med"] = {"name": c.get("condition_first_med") or (r["first_med"] or {}).get("name", ""),
                                  "generic": "", "year": st["year"] if st else None, "about": bool(st and st["about"]),
                                  "line": c.get("condition_first_med_start", ""), "basis": "typed"}
            r["corrected"] = {"date": e["date"], "by": e["entered_by"], "form": e["form"],
                              "values": {k2: v for k2, v in c.items()}}

    order = [k for k, _l, _r in CONDITIONS]
    out = sorted(rows.values(), key=lambda r: (order.index(r["key"]) if r["key"] in order else 99, r["label"]))
    for r in out:
        r["changes"].sort(key=lambda c: c["date"])
    return {"rows": out, "before": before, "first_visit": first, "has_block": bool(block_lines)}
