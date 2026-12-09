"""Story so far: each long-term condition with when it was known, its first medicine, what changed, and what
is taken now. Made only from what was typed in Aangan: the Conditions part of a form, corrections typed in this
box (form "story"), and the medicines of each visit. A year worked out from "10 yr" is always shown as "about".
"""
from __future__ import annotations

import datetime as dt
import re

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
# Conditions answers (dictionary) -> row
ANSWER_ROW = {"type 2 diabetes": "diabetes", "type 1 diabetes": "diabetes", "prediabetes": "diabetes",
              "high blood pressure": "bp", "high cholesterol / triglycerides": "lipid", "hypothyroidism": "thyroid",
              "hyperthyroidism": "thyroid", "thyroid nodule": "thyroid"}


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


def build(con, key: str, medicines: dict | None = None) -> dict:
    p = con.execute("SELECT * FROM patients WHERE key=?", (key,)).fetchone()
    if not p:
        return {"rows": []}
    first = p["first_visit"]
    rows: dict[str, dict] = {}

    def row(k: str, label: str | None = None) -> dict:
        return rows.setdefault(k, {"key": k, "label": label or LABEL.get(k, k), "since": None, "first_med": None,
                                   "changes": [], "now": [], "now_basis": "", "corrected": None})

    # 1. changes and what is taken now, from the medicine timeline
    med = medicines or {"history": [], "now": []}
    for h in med["history"]:
        k = condition_of(h["class"])
        if not k:
            continue
        r = row(k)
        evs = [e for e in h["events"] if e["date"]]
        for e in evs:
            if e["kind"] in ("started", "stopped", "reduced", "changed"):
                r["changes"].append({"date": e["date"], "kind": e["kind"], "medicine": h["name"], "dose": e["dose"],
                                     "source": e["source"]})
    for m in med["now"]:
        k = condition_of(m["class"])
        if k:
            row(k)["now"].append({"medicine": m["medicine"], "dose": m["dose"], "since": m.get("since", "")})
    if med["now"]:
        for r in rows.values():
            r["now_basis"] = "latest visit in Aangan"

    # 2. what was typed: Conditions on the first-visit form, and corrections from this box (latest wins)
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
    return {"rows": out, "first_visit": first}
