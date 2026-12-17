"""Printout layouts: the clinic owner's own page for one patient across all visits.

A layout is a list of blocks, printed in order:
  * text: the owner's own words (both languages), for example a few lines the clinic gives every patient.
  * table: one row per measure, one column per visit date. A row shows a recorded number (by its code, such as
    "waist") or a number the owner's formula works out from that date's values (formula.py, the same rules as a
    calculated question, for example BMI). A row may carry the owner's own "ideal" text, a limit past which the
    value is printed bold, and a note.
  * graph: one measure (a code or a formula, as a table row) drawn across the visit dates, with the owner's own
    ideal band shaded behind it ("18.5–25", "<88" or ">60", or one of these for each sex).

Rule 1 (record and show, never advise) and its exception for layouts: everything the page adds beyond the recorded
values (ideal text, ideal bands, bold limits, notes, text blocks) is written by the clinic owner, as owner-written form text is.
Aangan ships none of it, and the printed page says that these come from the clinic.

The page itself is drawn on the screen by register/static/layout-print.js (layoutPrintModel), from the patient page
that the PC, the phone copy and the demo already have; this file checks and keeps the definitions. Each saved
change is a new version in dict_versions (kind 'layout'); nothing is deleted, a layout is retired instead.
"""
from __future__ import annotations

import json
import re
import secrets

from . import accounts, formdefs, formula
from . import dictionary as dic

FORMAT = "aangan.layout.v1"
KIND = "layout"
MAX_BLOCKS, MAX_ROWS, MAX_CARRY, MAX_VISITS = 30, 40, 10, 24
RULE = re.compile(r"\s*(?:[<>]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*[–-]\s*\d+(?:\.\d+)?)\s*")
CODE = re.compile(r"[a-z][a-z0-9_]{0,59}")


def _text(value, cap, what=None):
    text = value.strip() if isinstance(value, str) else ""
    if what and len(text) > cap:
        raise ValueError(f"{what} can be at most {cap} characters.")
    return text[:cap]


def number_codes() -> set[str]:
    """The codes a row or a formula may use: every number question this clinic has, and age at the visit."""
    return {k for k, c in dic.concepts().items() if c.get("datatype") in ("Numeric", "Calculated")} | {"age"}


def _rule(raw, where, what="bold limit", example=">2, <60 or 90–140"):
    """A bold limit or an ideal band: '>2', '<60', '90–140', or one of these for each sex {'F': …, 'M': …}.

    As a bold limit, a value above '>x', below '<x' or outside 'a–b' is printed bold. As a graph's ideal band, the
    shaded part is above x, below x, or from a to b."""
    if raw in (None, "", {}):
        return ""
    if isinstance(raw, dict):
        if not set(raw) <= {"F", "M"}:
            raise ValueError(f"{where}: a {what} by sex has only F and M.")
        out = {k: _rule(v, where, what, example) for k, v in raw.items()}
        out = {k: v for k, v in out.items() if v}
        return out if out else ""
    if not isinstance(raw, str) or not RULE.fullmatch(raw):
        raise ValueError(f"{where}: write the {what} as {example}.")
    rule = re.sub(r"\s+", "", raw).replace("-", "–")
    m = re.fullmatch(r"([\d.]+)–([\d.]+)", rule)
    if m and float(m[1]) > float(m[2]):
        raise ValueError(f"{where}: in a {what} the first number comes first, as 90–140.")
    return rule


def _measure(raw, codes, en) -> dict:
    """What a row or a graph shows: a recorded number by its code, or the owner's formula; and its decimals."""
    code, expression = _text(raw.get("code"), 60), _text(raw.get("formula"), formula.MAX_LENGTH + 1)
    if bool(code) == bool(expression):
        raise ValueError(f"{en}: give either a code or a formula.")
    out = {}
    if code:
        if not CODE.fullmatch(code) or code not in codes:
            raise ValueError(f"{en}: this clinic has no number question with the code “{code}”.")
        out["code"] = code
    else:
        try:
            _, fields = formula.parse(expression)
        except formula.FormulaError as error:
            raise ValueError(f"{en}: {error}") from None
        unknown = [f for f in fields if f not in codes]
        if unknown:
            raise ValueError(f"{en}: this clinic has no number question with the code “{unknown[0]}”.")
        out["formula"] = expression
    decimals = raw.get("decimals")
    if decimals not in (None, ""):
        if isinstance(decimals, bool) or decimals not in (0, 1, 2, 3, 4):
            raise ValueError(f"{en}: decimals must be 0, 1, 2, 3 or 4.")
        out["decimals"] = int(decimals)
    return out


def _row(raw, codes, n):
    if not isinstance(raw, dict):
        raise ValueError(f"Row {n} is not readable.")
    en = _text(raw.get("en"), 80, f"Row {n}'s name")
    if not en:
        raise ValueError(f"Row {n} needs a name.")
    row = {"en": en, "ne": _text(raw.get("ne"), 80, f"{en}: the Nepali name"), **_measure(raw, codes, en)}
    for key, cap, what in (("ideal", 40, "the ideal"), ("note_en", 300, "the note"), ("note_ne", 300, "the Nepali note")):
        value = _text(raw.get(key), cap, f"{en}: {what}")
        if value:
            row[key] = value
    bold = _rule(raw.get("bold"), en)
    if bold:
        row["bold"] = bold
    return row


def _graph(raw, codes, n):
    en = _text(raw.get("en"), 120, f"Graph {n}'s title")
    if not en:
        raise ValueError(f"Graph {n} needs a title.")
    graph = {"type": "graph", "en": en, "ne": _text(raw.get("ne"), 120, f"{en}: the Nepali title"),
             **_measure(raw, codes, en)}
    unit = _text(raw.get("unit"), 20, f"{en}: the unit")
    if unit:
        graph["unit"] = unit
    band = _rule(raw.get("band"), en, "ideal band", "18.5–25, <88 or >60")
    if band:
        graph["band"] = band
    return graph


def _block(raw, codes, n):
    if not isinstance(raw, dict) or raw.get("type") not in ("text", "table", "graph"):
        raise ValueError(f"Part {n} must be a text, a table or a graph.")
    if raw["type"] == "graph":
        return _graph(raw, codes, n)
    if raw["type"] == "text":
        block = {"type": "text", "en": _text(raw.get("en"), 2000, f"Text {n}"), "ne": _text(raw.get("ne"), 2000, f"Text {n} in Nepali")}
        if not block["en"] and not block["ne"]:
            raise ValueError(f"Text {n} is empty.")
        return block
    rows = raw.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"Table {n} needs at least one row.")
    if len(rows) > MAX_ROWS:
        raise ValueError(f"A table can have at most {MAX_ROWS} rows.")
    return {"type": "table", "en": _text(raw.get("en"), 120, f"Table {n}'s title"),
            "ne": _text(raw.get("ne"), 120, f"Table {n}'s Nepali title"),
            "rows": [_row(r, codes, i + 1) for i, r in enumerate(rows)]}


def normalize(raw) -> dict:
    """A layout as it is kept, or ValueError with a plain message."""
    if not isinstance(raw, dict):
        raise ValueError("The layout is not readable.")
    codes = number_codes()
    label = _text(raw.get("label_en"), 80, "The layout's name")
    if not label:
        raise ValueError("Give the layout a name.")
    blocks = raw.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("A layout needs at least one table, graph or text.")
    if len(blocks) > MAX_BLOCKS:
        raise ValueError(f"A layout can have at most {MAX_BLOCKS} parts.")
    carry = raw.get("carry") or []
    if not isinstance(carry, list) or len(carry) > MAX_CARRY or not all(isinstance(c, str) and c in codes for c in carry):
        raise ValueError("Carried values must be number questions of this clinic, at most 10.")
    visits = raw.get("max_visits") or 0
    if isinstance(visits, bool) or not isinstance(visits, int) or not 0 <= visits <= MAX_VISITS:
        raise ValueError(f"Visits to print must be 0 (all) to {MAX_VISITS}.")
    name = raw.get("name")
    meta = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
    return {
        "name": name if isinstance(name, str) and re.fullmatch(r"l_[0-9a-f]{20}", name) else "l_" + secrets.token_hex(10),
        "label_en": label, "label_ne": _text(raw.get("label_ne"), 80, "The layout's Nepali name"),
        "retired": raw.get("retired") is True,
        "carry": list(dict.fromkeys(carry)), "max_visits": visits,
        "blocks": [_block(b, codes, i + 1) for i, b in enumerate(blocks)],
        "metadata": {"author": _text(meta.get("author"), 120), "licence": _text(meta.get("licence"), 100) or "CC BY 4.0",
                     "description": _text(meta.get("description"), 300)},
    }


def _newest(con) -> dict[str, dict]:
    out = {}
    for r in con.execute("SELECT key, version, data, saved_by, saved_at FROM dict_versions WHERE kind=? ORDER BY key, version",
                         (KIND,)):
        out[r["key"]] = {**json.loads(r["data"]), "name": r["key"], "version": r["version"],
                         "saved_by": r["saved_by"], "saved_at": r["saved_at"]}
    return out


def get(con, name) -> dict:
    """One layout as last saved, retired or not, for the owner's layout screen."""
    layout = _newest(con).get(name)
    if not layout:
        raise ValueError("Layout not found.")
    return layout


def in_use(con) -> list[dict]:
    """Every layout not retired, for the patient page's print buttons (the PC, the phone copy and the demo)."""
    keep = ("name", "label_en", "label_ne", "carry", "max_visits", "blocks")
    return sorted(({k: x[k] for k in keep} for x in _newest(con).values() if not x.get("retired")),
                  key=lambda x: x["label_en"].casefold())


def listing(con) -> list[dict]:
    return sorted(_newest(con).values(), key=lambda x: (x.get("retired", False), x["label_en"].casefold()))


def save(con, raw, actor, note="Saved") -> dict:
    layout = normalize(raw)
    name = layout.pop("name")
    taken = {x["label_en"].casefold() for k, x in _newest(con).items() if k != name}
    if layout["label_en"].casefold() in taken:
        raise ValueError("Another layout already has this name.")
    version = formdefs.record_version(con, KIND, name, layout, accounts.name(actor), note)
    accounts.audit(con, actor if isinstance(actor, dict) else None, "layout.saved", name, f"Version {version} · {note}")
    con.commit()
    return {"name": name, "version": version}


def retire(con, name, retired, actor) -> dict:
    layout = _newest(con).get(name)
    if not layout:
        raise ValueError("Layout not found.")
    return save(con, {**layout, "retired": bool(retired)}, actor, "Out of use" if retired else "Back in use")


def export(con, name) -> dict:
    layout = _newest(con).get(name)
    if not layout:
        raise ValueError("Layout not found.")
    kept = normalize(layout)
    del kept["name"], kept["retired"]
    return {"format": FORMAT, "layout": kept}


def import_layout(con, package, actor) -> dict:
    if not isinstance(package, dict) or package.get("format") != FORMAT or not isinstance(package.get("layout"), dict):
        raise ValueError("Choose an aangan.layout.v1 file.")
    layout = {**package["layout"], "name": None, "retired": False}
    taken = {x["label_en"].casefold() for x in _newest(con).values()}
    label = _text(layout.get("label_en"), 80)
    if label.casefold() in taken:
        layout["label_en"] = label[:69] + " (imported)"
    return save(con, layout, actor, "Imported")
