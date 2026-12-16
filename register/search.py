"""Universal search: every word must match somewhere for a patient."""
from __future__ import annotations

import html
import re
import sqlite3

from .textnorm import ascii_fold, has_devanagari, roman_text, skeleton, tokens

MAX_RESULTS = 30

# the tabs under the search box: which kinds of lines each one looks in
CATEGORIES = {
    "patient": {"name", "phone", "address", "referred_by", "accompanied_by", "profession", "email", "dob", "clinic number"},
    "diagnosis": {"diagnosis", "family_history"},
    "medication": {"medicine", "allergy"},
    "symptoms": {"symptom"},
    "lab": {"lab test"},
    "notes": {"visit note", "document"},
}
FIELD_LABELS = {
    "name": "Name", "phone": "Phone", "address": "Address", "referred_by": "Referred by",
    "accompanied_by": "Accompanied by", "profession": "Profession", "family_history": "Family history",
    "email": "E-mail", "dob": "Date of birth", "lab test": "Lab test", "medicine": "Medicine", "document": "Document",
    "allergy": "Allergy", "diagnosis": "Diagnosis", "symptom": "Symptom", "visit note": "Visit note",
    "clinic number": "Clinic number",
}


def _fts_quote(s: str) -> str:
    return '"' + s.replace('"', '""') + '"'


def _query_terms(q: str) -> list[dict]:
    terms = []
    for tok in tokens(q):
        roman = ascii_fold(roman_text(tok))
        romans = [r for r in tokens(roman)] or [roman]
        term = {"orig": tok, "romans": romans, "skels": [], "devanagari": has_devanagari(tok)}
        for r in romans:
            sk = skeleton(r)
            if sk and len(sk) >= 2 and not r.isdigit():
                term["skels"].append(sk)
        terms.append(term)
    return terms


def _match_expr(term: dict) -> str:
    parts = []
    for r in term["romans"]:
        if r:
            parts.append(f"raw:{_fts_quote(r)}*")
    if term["devanagari"]:
        parts.append(f"raw:{_fts_quote(term['orig'])}*")
    for s in term["skels"]:
        # short skeletons only match whole words, or "sita" would find "stopped"
        parts.append(f"skel:{_fts_quote(s)}" + ("*" if len(s) >= 4 else ""))
    return " OR ".join(parts)


def _highlight(display: str, term_romans: list[str]) -> str:
    text = display if len(display) <= 160 else None
    low = roman_text(display).lower()
    pos = -1
    for r in term_romans:
        m = re.search(r"(?<![a-z0-9])" + re.escape(r), low)
        if m:
            pos = m.start()
            break
    if text is None:
        start = max(0, pos - 60) if pos >= 0 else 0
        text = ("…" if start else "") + display[start:start + 160] + ("…" if start + 160 < len(display) else "")
    out = html.escape(text)
    for r in sorted(term_romans, key=len, reverse=True):
        if len(r) < 2:
            continue
        # highlight only when the display text is plain roman (positions line up)
        out = re.sub(r"(?i)(?<![\w])(" + re.escape(r) + r"\w*)", r"<mark>\1</mark>", out)
    return out


def search(con: sqlite3.Connection, q: str, limit: int = MAX_RESULTS, cat: str | None = None) -> list[dict]:
    found = _search(con, q, limit, cat)
    # a number read off a card in groups ("123 456 7890"): the register keeps IDs such as the NIN as one run of digits
    if not found and re.fullmatch(r"[\d\s\-]+", (q or "").strip()) and re.search(r"[\s\-]", (q or "").strip()):
        found = _search(con, re.sub(r"\D", "", q), limit, cat)
    return found


def _search(con: sqlite3.Connection, q: str, limit: int = MAX_RESULTS, cat: str | None = None) -> list[dict]:
    allowed = CATEGORIES.get(cat or "")
    terms = _query_terms(q)
    if not terms:
        return []
    # Start with the narrowest term so a common name never hides a match on another word.
    # Keep each term's original position for tie-breaking in the result text.
    expressions = [_match_expr(term) for term in terms]
    ordered = range(len(terms))
    if len(terms) > 1:
        def hit_count(i):
            expr = expressions[i]
            if not expr:
                return 0
            try:
                return con.execute("SELECT count(*) FROM search WHERE search MATCH ?", (expr,)).fetchone()[0]
            except sqlite3.OperationalError:
                return 0
        ordered = sorted(ordered, key=hit_count)
    per_patient: dict[int, dict] = {}
    for step, idx in enumerate(ordered):
        term = terms[idx]
        hits: dict[int, tuple] = {}
        expr = expressions[idx]
        rows = []
        if expr:
            try:
                sql = "SELECT patient_id, field, display, weight, raw FROM search WHERE search MATCH ?"
                args = (expr,)
                if step and len(per_patient) < 500:
                    sql += f" AND patient_id IN ({','.join('?' * len(per_patient))})"
                    args += tuple(per_patient)
                rows = con.execute(sql, args).fetchall()
            except sqlite3.OperationalError:
                rows = []
        digits_only = term["orig"].isdigit()
        if digits_only and len(term["orig"]) >= 3:
            # a number typed in part, or without the spaces or dashes it was written with: compare the digits of
            # each phone number (the phone copy, register/static/remote/search.js, does the same)
            for r in con.execute("SELECT patient_id, display, weight, raw FROM search WHERE field='phone'"):
                if term["orig"] in re.sub(r"\D", "", r["display"] or ""):
                    rows.append((r["patient_id"], "phone", r["display"], r["weight"], r["raw"]))
        for pid, fld, display, weight, raw in rows:
            if step and pid not in per_patient:
                continue
            raw_tokens = tokens(raw)
            exact = any(t.startswith(r) for r in term["romans"] for t in raw_tokens) or (
                term["devanagari"] and term["orig"] in (display or "").lower()) or fld == "phone"
            score = float(weight) * (2.0 if exact else 1.0) * (3.0 if allowed and fld in allowed else 1.0)
            if pid not in hits or score > hits[pid][0]:
                hits[pid] = (score, fld, display)
        if step == 0:
            per_patient = {pid: {"score": h[0], "hits": {idx: h}} for pid, h in hits.items()}
        else:
            per_patient = {pid: {"score": d["score"] + hits[pid][0], "hits": {**d["hits"], idx: hits[pid]}}
                           for pid, d in per_patient.items() if pid in hits}
        if not per_patient:
            return []
    if allowed is not None:  # a tab: at least one word must match in that kind of line
        per_patient = {pid: d for pid, d in per_patient.items() if any(h[1] in allowed for h in d["hits"].values())}
        if not per_patient:
            return []
    ids = list(per_patient)
    info = {}
    for first in range(0, len(ids), 500):
        group = ids[first:first + 500]
        info.update((r["id"], r) for r in con.execute(
            f"SELECT id, name, phones, last_visit, n_visits, address FROM patients WHERE id IN ({','.join('?' * len(group))})", group))
    results = []
    all_romans = [r for t in terms for r in t["romans"]]
    for pid, d in per_patient.items():
        p = info.get(pid)
        if not p:
            continue
        # show where the match was: prefer a field other than the name/phone
        patient_hits = [d["hits"][i] for i in range(len(terms))]
        others = (allowed and [h for h in patient_hits if h[1] in allowed]) or [
            h for h in patient_hits if h[1] not in ("name", "phone")]
        _s, fld, display = max(others or patient_hits, key=lambda h: h[0])
        results.append({
            "id": pid, "name": p["name"], "phones": p["phones"], "last_visit": p["last_visit"],
            "n_visits": p["n_visits"], "address": p["address"],
            "score": round(d["score"], 2),
            "match_field": FIELD_LABELS.get(fld, fld),
            "match_html": _highlight(display or "", all_romans),
        })
    results.sort(key=lambda r: (-r["score"], -(int((r["last_visit"] or "0000").replace("-", "")[:8] or 0))))
    return results[:limit]
