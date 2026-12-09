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
    allowed = CATEGORIES.get(cat or "")
    terms = _query_terms(q)
    if not terms:
        return []
    per_patient: dict[int, dict] = {}
    for idx, term in enumerate(terms):
        hits: dict[int, tuple] = {}
        expr = _match_expr(term)
        rows = []
        if expr:
            try:
                rows = con.execute(
                    "SELECT patient_id, field, display, weight, raw FROM search WHERE search MATCH ? LIMIT 5000",
                    (expr,)).fetchall()
            except sqlite3.OperationalError:
                rows = []
        digits_only = term["orig"].isdigit()
        if digits_only and len(term["orig"]) >= 3 and (allowed is None or "phone" in allowed):
            for r in con.execute("SELECT id, phones FROM patients WHERE phones LIKE ?", (f"%{term['orig']}%",)):
                rows.append((r["id"], "phone", r["phones"], 10, r["phones"]))
        for pid, fld, display, weight, raw in rows:
            raw_tokens = raw.split() if raw else []
            exact = any(t.startswith(r) for r in term["romans"] for t in tokens(raw)) or (
                term["devanagari"] and term["orig"] in (display or "").lower()) or fld == "phone"
            score = float(weight) * (2.0 if exact else 1.0) * (3.0 if allowed and fld in allowed else 1.0)
            if pid not in hits or score > hits[pid][0]:
                hits[pid] = (score, fld, display)
        if idx == 0:
            per_patient = {pid: {"score": h[0], "hits": [h]} for pid, h in hits.items()}
        else:
            per_patient = {pid: {"score": d["score"] + hits[pid][0], "hits": d["hits"] + [hits[pid]]}
                           for pid, d in per_patient.items() if pid in hits}
        if not per_patient:
            return []
    if allowed is not None:  # a tab: at least one word must match in that kind of line
        per_patient = {pid: d for pid, d in per_patient.items() if any(h[1] in allowed for h in d["hits"])}
        if not per_patient:
            return []
    ids = list(per_patient)
    info = {r["id"]: r for r in con.execute(
        f"SELECT id, name, phones, last_visit, n_visits, address FROM patients WHERE id IN ({','.join('?' * len(ids))})", ids)}
    results = []
    all_romans = [r for t in terms for r in t["romans"]]
    for pid, d in per_patient.items():
        p = info.get(pid)
        if not p:
            continue
        # show where the match was: prefer a field other than the name/phone
        others = (allowed and [h for h in d["hits"] if h[1] in allowed]) or \
            [h for h in d["hits"] if h[1] not in ("name", "phone")]
        _s, fld, display = max(others or d["hits"], key=lambda h: h[0])
        results.append({
            "id": pid, "name": p["name"], "phones": p["phones"], "last_visit": p["last_visit"],
            "n_visits": p["n_visits"], "address": p["address"],
            "score": round(d["score"], 2),
            "match_field": FIELD_LABELS.get(fld, fld),
            "match_html": _highlight(display or "", all_romans),
        })
    results.sort(key=lambda r: (-r["score"], -(int((r["last_visit"] or "0000").replace("-", "")[:8] or 0))))
    return results[:limit]
