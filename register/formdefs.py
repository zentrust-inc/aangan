"""The Forms screen: the superadmin changes forms, sections and questions inside the app.

forms.csv and concepts.csv stay the starting point and are never written. Every save from the Forms screen is a
new row in dict_versions (kind 'form', 'section' or 'concept'); the newest version of each is in use, older ones
are kept and can be put back. Nothing is deleted: a question taken off is retired, so old visits still show it,
and an answer choice taken off still counts as valid on the visits that used it.

The superadmin PIN keeps this screen for the superadmin. It is stored only as a salted hash in this computer's
register.db; `python -m register reset-pin` clears it if it is forgotten.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time

from . import dictionary as dic

# Four Pillars is edited in its own editor (save_bank: wording and follow-up lists), not question by question.
LOCKED_SECTIONS = {"four_pillars"}
# Sections with their own screen (medicine cards, address lists, the Wheel): titles and wording can change,
# but new questions there would not show, so none can be added.
FIXED_SECTIONS = {"four_pillars", "medicines", "conditions", "allergies", "address", "identity", "zen_checklist", "yearly_check"}
NEW_TYPES = {"Text": ("Text", False), "Long text": ("Text", True), "Number": ("Numeric", False),
             "Choice": ("Coded", False), "Date": ("Date", False)}
KINDS = ("first", "visit")


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _slug(text: str, prefix: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:30]
    return f"{prefix}{s}" if s else ""


# ---------------------------------------------------------------- versions
def load(con: sqlite3.Connection) -> None:
    """Put the newest saved version of everything into the dictionary."""
    out: dict[str, dict[str, dict]] = {"form": {}, "section": {}, "concept": {}}
    for r in con.execute("SELECT kind, key, version, data FROM dict_versions ORDER BY kind, key, version"):
        out.setdefault(r["kind"], {})[r["key"]] = {**json.loads(r["data"]), "_version": r["version"]}
    dic.set_overlay(out)


def _save(con: sqlite3.Connection, kind: str, key: str, data: dict, who: str, note: str = "") -> int:
    v = (con.execute("SELECT MAX(version) FROM dict_versions WHERE kind=? AND key=?", (kind, key)).fetchone()[0] or 0) + 1
    con.execute("INSERT INTO dict_versions(kind, key, version, data, saved_by, saved_at, note) VALUES (?,?,?,?,?,?,?)",
                (kind, key, v, json.dumps(data, ensure_ascii=False), who, _now(), (note or "")[:300]))
    con.commit()
    load(con)
    return v


def history(con: sqlite3.Connection, kind: str, key: str) -> list[dict]:
    return [{"version": r["version"], "saved_by": r["saved_by"], "saved_at": r["saved_at"], "note": r["note"] or "",
             "data": json.loads(r["data"])}
            for r in con.execute("SELECT * FROM dict_versions WHERE kind=? AND key=? ORDER BY version DESC", (kind, key))]


def restore(con: sqlite3.Connection, body: dict) -> dict:
    """Put an older version back, as a new version (the newer ones stay in the history)."""
    kind, key, who = body.get("kind"), str(body.get("key") or ""), _who(body)
    if not who:
        return {"errors": ["please write your name"]}
    if kind == "bank" and str(body.get("version")) == "0":  # back to the bank that came with Aangan
        from . import pillars

        data = pillars.base_bank()
    elif kind == "form" and str(body.get("version")) == "0" and key in dic.BASE_FORMS:  # back to forms.csv
        en, ne, k = dic.BASE_FORMS[key]
        data = {"label_en": en, "label_ne": ne, "kind": k, "retired": False, "items": dic._base_form_items(key)}
    else:
        r = con.execute("SELECT data FROM dict_versions WHERE kind=? AND key=? AND version=?",
                        (kind, key, int(body.get("version") or 0))).fetchone()
        if not r:
            return {"errors": ["that version was not found"]}
        data = json.loads(r["data"])
    v = _save(con, kind, key, data, who, f"put back version {body.get('version')}")
    if kind == "bank":
        _pillar_names(con, who)
    return {"version": v}


def _bi(x, old: dict, n: int = 300) -> dict:
    x = x if isinstance(x, dict) else {}
    return {"en": str(x.get("en", old.get("en", "")) or "").strip()[:n], "ne": str(x.get("ne", old.get("ne", "")) or "").strip()[:n]}


def save_bank(con: sqlite3.Connection, body: dict) -> dict:
    """Four Pillars: the wording of each question and its follow-up lists, in English and Nepali.
    The 12 questions, their scale and which lists allow one or up to three stay as they are."""
    from . import pillars

    cur = pillars.bank()
    who = _who(body)
    if not who:
        return {"errors": ["please write your name"]}
    sent = {q.get("id"): q for q in body.get("questions") or [] if isinstance(q, dict)}
    errors, questions = [], []
    for q in cur["questions"]:
        s = sent.get(q["id"]) or {}
        nq = {**q, "title": _bi(s.get("title"), q["title"], 120), "occasion": _bi(s.get("occasion"), q["occasion"], 120),
              "core": _bi(s.get("core"), q["core"]), "bands": {}}
        if not nq["title"]["en"] or not nq["core"]["en"]:
            errors.append(f"{q['id']}: the title and the question need English wording")
        for k, band in q["bands"].items():
            sb = (s.get("bands") or {}).get(k) or {}
            choices = []
            for c in sb.get("choices", band["choices"]):
                en = str((c or {}).get("en") or "").strip()[:150]
                if not en:
                    continue
                was = next((x for x in band["choices"] if x["en"] == en), {})
                choices.append({"en": en, "ne": str(c.get("ne") or "").strip()[:150], **({"exclusive": True} if was.get("exclusive") else {})})
            if len([c for c in choices if not c.get("exclusive")]) < 2:
                errors.append(f"{q['id']}: each list needs at least two choices")
            if len({c["en"] for c in choices}) != len(choices):
                errors.append(f"{q['id']}: a choice is in the same list twice")
            gone = [c["en"] for c in band["choices"] if c["en"] not in {x["en"] for x in choices}]
            old = list(dict.fromkeys((band.get("choices_old") or []) + gone))
            nq["bands"][k] = {**band, "prompt": _bi(sb.get("prompt"), band["prompt"]), "choices": choices,
                              **({"choices_old": old} if old else {})}
        if q.get("not_applicable"):
            nq["not_applicable"] = {**q["not_applicable"], **_bi(s.get("not_applicable"), q["not_applicable"], 150)}
        questions.append(nq)
    if errors:
        return {"errors": errors}
    data = {**cur, "intro": _bi(body.get("intro"), cur["intro"], 600), "pillar_note": _bi(body.get("pillar_note"), cur["pillar_note"]),
            "questions": questions}
    v = _save(con, "bank", "four_pillars", data, who, body.get("note") or "")
    _pillar_names(con, who)
    return {"version": v}


def _pillar_names(con: sqlite3.Connection, who: str) -> None:
    """The names the visit list and search use follow the Four Pillars titles in use."""
    from . import pillars

    for q in pillars.bank()["questions"]:
        c = dic.concepts().get(f"fp_{q['id']}")
        name_en, name_ne = f"{q['id']} {q['title']['en']}", q["title"]["ne"]
        if c and (c["name_en"], c["name_ne"]) != (name_en, name_ne):
            _save(con, "concept", c["id"], {"name_en": name_en, "name_ne": name_ne, "note": q["core"]["en"]}, who, "Four Pillars wording")


def _who(body: dict) -> str:
    return str(body.get("saved_by") or "").strip()[:60]


# ---------------------------------------------------------------- superadmin PIN
_TOKENS: dict[str, float] = {}
_FAILS = {"n": 0, "until": 0.0}
TOKEN_MINUTES = 30


def _hash(pin: str, salt: bytes, rounds: int = 200_000) -> str:
    return f"pbkdf2${rounds}${salt.hex()}${hashlib.pbkdf2_hmac('sha256', pin.encode(), salt, rounds).hex()}"


def has_pin(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM meta WHERE k='admin_pin'").fetchone() is not None


def _pin_ok(pin: str) -> str | None:
    return None if re.fullmatch(r"\d{6,12}", pin or "") else "the PIN must be 6 to 12 digits"


def _new_token() -> str:
    t = secrets.token_urlsafe(24)
    _TOKENS[t] = time.time() + TOKEN_MINUTES * 60
    return t


def setup_pin(con: sqlite3.Connection, pin: str) -> dict:
    if has_pin(con):
        return {"errors": ["a superadmin PIN is already set"]}
    err = _pin_ok(pin)
    if err:
        return {"errors": [err]}
    con.execute("INSERT INTO meta(k, v) VALUES ('admin_pin', ?)", (_hash(pin, secrets.token_bytes(16)),))
    con.commit()
    return {"token": _new_token()}


def login(con: sqlite3.Connection, pin: str) -> dict:
    if time.time() < _FAILS["until"]:
        return {"errors": [f"too many wrong PINs; try again in {int(_FAILS['until'] - time.time()) + 1} seconds"]}
    row = con.execute("SELECT v FROM meta WHERE k='admin_pin'").fetchone()
    if not row:
        return {"errors": ["no superadmin PIN yet"], "needs_setup": True}
    _, rounds, salt, _h = row["v"].split("$")
    if not hmac.compare_digest(_hash(str(pin or ""), bytes.fromhex(salt), int(rounds)), row["v"]):
        _FAILS["n"] += 1
        if _FAILS["n"] >= 5:
            _FAILS.update(n=0, until=time.time() + 300)
        return {"errors": ["wrong PIN"]}
    _FAILS["n"] = 0
    return {"token": _new_token()}


def change_pin(con: sqlite3.Connection, old: str, new: str) -> dict:
    r = login(con, old)
    if r.get("errors"):
        return r
    err = _pin_ok(new)
    if err:
        return {"errors": [err]}
    con.execute("UPDATE meta SET v=? WHERE k='admin_pin'", (_hash(new, secrets.token_bytes(16)),))
    con.commit()
    return {"ok": True}


def reset_pin(con: sqlite3.Connection) -> None:
    con.execute("DELETE FROM meta WHERE k='admin_pin'")
    con.commit()
    _TOKENS.clear()


def check(token: str | None) -> bool:
    """A token is good for 30 minutes after it was last used."""
    now = time.time()
    for t in [t for t, exp in _TOKENS.items() if exp < now]:
        del _TOKENS[t]
    if not token or token not in _TOKENS:
        return False
    _TOKENS[token] = now + TOKEN_MINUTES * 60
    return True


def logout(token: str | None) -> None:
    _TOKENS.pop(token or "", None)


# ---------------------------------------------------------------- reading
def _all_sets() -> list[str]:
    cs = dic.concepts()
    keys = list(dict.fromkeys(c["set"] for c in cs.values() if c["set"] and not c["set"].startswith("panel: ")))
    return keys + [k for k in dic.overlay()["section"] if k not in keys]


def _section(key: str) -> dict:
    cs = dic.concepts()
    single = key in cs and key not in _all_sets()
    en, ne = dic.section_label(key)
    members = [cs[key]] if single else dic.section_members(key)
    return {"key": key, "label_en": en, "label_ne": ne, "single": single,
            "locked": key in LOCKED_SECTIONS, "fixed": key in FIXED_SECTIONS or single,
            "version": (dic.overlay()["section"].get(key) or {}).get("_version", 0),
            "questions": [_question(c) for c in members]}


def _question(c: dict) -> dict:
    return {k: c.get(k) for k in ("id", "name_en", "name_ne", "datatype", "units", "answers", "absolute_low", "absolute_high",
                                  "note", "set", "class")} | {
        "long": bool(c.get("long")), "retired": bool(c.get("retired") or c.get("replaced_by")),
        "custom": c["id"].startswith("q_"), "version": (dic.overlay()["concept"].get(c["id"]) or {}).get("_version", 0)}


def forms_list() -> list[dict]:
    out = []
    for n in dic.form_names():
        if n in dic.INTERNAL_FORMS:
            continue
        i = dic.form_info(n)
        out.append({k: i[k] for k in ("name", "label_en", "label_ne", "kind", "version", "retired")} | {"sections": len(i["items"])})
    return out


def form_detail(con: sqlite3.Connection, name: str) -> dict | None:
    i = dic.form_info(name)
    if not i or name in dic.INTERNAL_FORMS:
        return None
    return {**{k: i[k] for k in ("name", "label_en", "label_ne", "kind", "version", "retired")},
            "base": name in dic.BASE_FORMS, "sections": [_section(k) for k in i["items"]],
            "history": history(con, "form", name)}


def library() -> list[dict]:
    """Every section that can be put on a form, with its title and number of questions."""
    used = list(dict.fromkeys(k for n in dic.form_names() if n not in dic.INTERNAL_FORMS for k in dic.form_info(n)["items"]))
    keys = list(dict.fromkeys(used + _all_sets()))
    out = []
    for k in keys:
        if k in ("labs", "story") or k.startswith("panel"):
            continue
        s = _section(k)
        if not s["questions"] and k not in dic.overlay()["section"]:
            continue
        out.append({"key": k, "label_en": s["label_en"], "label_ne": s["label_ne"], "single": s["single"],
                    "questions": len([q for q in s["questions"] if not q["retired"]]),
                    "first": (s["questions"][0]["name_en"] if s["questions"] else "")})
    return out


# ---------------------------------------------------------------- saving
def save_form(con: sqlite3.Connection, name: str, body: dict) -> dict:
    i = dic.form_info(name)
    if not i or name in dic.INTERNAL_FORMS:
        return {"errors": ["form not found"]}
    who = _who(body)
    label_en, label_ne = str(body.get("label_en") or "").strip()[:80], str(body.get("label_ne") or "").strip()[:80]
    kind = body.get("kind") or i["kind"]
    items = [str(k) for k in body.get("items") or []]
    errors = []
    if not who:
        errors.append("please write your name")
    if not label_en:
        errors.append("the form needs a name in English")
    if kind not in KINDS:
        errors.append("choose whether the form starts a new patient or is a later visit")
    if name in dic.BASE_FORMS and kind != dic.BASE_FORMS[name][2]:
        errors.append("the first-visit and follow-up forms keep their kind")
    if not items:
        errors.append("a form needs at least one section")
    if len(set(items)) != len(items):
        errors.append("a section is on the form twice")
    known = {s["key"] for s in library()} | set(i["items"])
    unknown = [k for k in items if k not in known]
    if unknown:
        errors.append(f"unknown section {unknown[0]}")
    if kind == "first" and "identity" not in items:
        errors.append("a form that starts a new patient needs the Who section (name and phone)")
    if errors:
        return {"errors": errors}
    data = {"label_en": label_en, "label_ne": label_ne, "kind": kind, "retired": bool(body.get("retired")), "items": items}
    return {"name": name, "version": _save(con, "form", name, data, who, body.get("note") or "")}


def new_form(con: sqlite3.Connection, body: dict) -> dict:
    label_en = str(body.get("label_en") or "").strip()[:80]
    if not label_en:
        return {"errors": ["the form needs a name in English"]}
    if not _who(body):
        return {"errors": ["please write your name"]}
    base = _slug(label_en, "f_") or "f_form"
    name, n = base, 1
    while name in dic.form_names():
        n += 1
        name = f"{base}_{n}"
    src = dic.form_info(body.get("copy_from") or "") if body.get("copy_from") else None
    kind = body.get("kind") if body.get("kind") in KINDS else (src["kind"] if src and src["kind"] in KINDS else "visit")
    items = list(src["items"]) if src else (["identity"] if kind == "first" else ["vitals"])
    if kind == "first" and "identity" not in items:
        items.insert(0, "identity")
    data = {"label_en": label_en, "label_ne": str(body.get("label_ne") or "").strip()[:80], "kind": kind,
            "retired": False, "items": items}
    v = _save(con, "form", name, data, _who(body), f"new form" + (f", copied from {src['label_en']}" if src else ""))
    return {"name": name, "version": v}


def new_section(con: sqlite3.Connection, body: dict) -> dict:
    label_en = str(body.get("label_en") or "").strip()[:80]
    if not label_en:
        return {"errors": ["the section needs a title in English"]}
    if not _who(body):
        return {"errors": ["please write your name"]}
    base = _slug(label_en, "s_") or "s_section"
    key, n = base, 1
    while key in _all_sets() or key in dic.concepts():
        n += 1
        key = f"{base}_{n}"
    data = {"label_en": label_en, "label_ne": str(body.get("label_ne") or "").strip()[:80], "order": []}
    return {"key": key, "version": _save(con, "section", key, data, _who(body), "new section")}


def save_section(con: sqlite3.Connection, key: str, body: dict) -> dict:
    if key not in _all_sets():
        return {"errors": ["section not found"]}
    if key in LOCKED_SECTIONS:
        return {"errors": ["Four Pillars is changed in its own editor: open the Four Pillars section"]}
    if not _who(body):
        return {"errors": ["please write your name"]}
    members = [c["id"] for c in dic.section_members(key)]
    order = [str(x) for x in body.get("order") or members]
    if sorted(order) != sorted(members):
        return {"errors": ["the list of questions changed while you were editing; open the form again"]}
    en, ne = dic.section_label(key)
    data = {"label_en": str(body.get("label_en", en) or "").strip()[:80], "label_ne": str(body.get("label_ne", ne) or "").strip()[:80],
            "order": order}
    return {"key": key, "version": _save(con, "section", key, data, _who(body), body.get("note") or "")}


def _question_fields(body: dict, datatype: str, old: dict | None) -> tuple[dict, list[str]]:
    errors = []
    d = {"name_en": str(body.get("name_en") or "").strip()[:200], "name_ne": str(body.get("name_ne") or "").strip()[:200],
         "note": str(body.get("note") or "").strip()[:300]}
    if not d["name_en"]:
        errors.append("the question needs English wording")
    if datatype == "Numeric":
        d["units"] = str(body.get("units") or "").strip()[:20]
        for k in ("absolute_low", "absolute_high"):
            v = body.get(k)
            try:
                d[k] = None if v in (None, "") else float(v)
            except (TypeError, ValueError):
                errors.append("the lowest and highest possible numbers must be numbers")
        if d.get("absolute_low") is not None and d.get("absolute_high") is not None and d["absolute_low"] >= d["absolute_high"]:
            errors.append("the lowest possible number must be below the highest")
    if datatype == "Coded":
        answers = list(dict.fromkeys(str(a).strip()[:80] for a in body.get("answers") or [] if str(a).strip()))
        if len(answers) < 2:
            errors.append("a choice question needs at least two choices")
        d["answers"] = answers
        if old:  # a choice taken off stays valid on the visits that used it
            gone = [a for a in (old.get("answers") or []) + (old.get("answers_old") or []) if a not in answers]
            d["answers_old"] = list(dict.fromkeys(gone))
    if datatype == "Text":
        d["long"] = bool(body.get("long"))
    d["retired"] = bool(body.get("retired"))
    return d, errors


def save_concept(con: sqlite3.Connection, cid: str, body: dict) -> dict:
    c = dic.concepts().get(cid)
    if not c:
        return {"errors": ["question not found"]}
    if c["set"] in LOCKED_SECTIONS:
        return {"errors": ["Four Pillars is changed in its own editor: open the Four Pillars section"]}
    if body.get("datatype") and body["datatype"] != c["datatype"]:
        return {"errors": ["the kind of answer cannot change once a question exists; retire it and add a new one"]}
    if not _who(body):
        return {"errors": ["please write your name"]}
    if c["datatype"] == "Coded" and c["set"] in FIXED_SECTIONS | {"conditions"} | dic.REPEATING:
        body = {**body, "answers": c["answers"]}  # lists that other screens rely on keep their choices
    d, errors = _question_fields(body, c["datatype"], c)
    if c["datatype"] == "Coded" and c["id"] in ("condition", "medicine"):
        d.pop("answers", None)
    if c["datatype"] == "Text" and not c["id"].startswith("q_"):
        d.pop("long", None)
    if errors:
        return {"errors": errors}
    return {"id": cid, "version": _save(con, "concept", cid, d, _who(body), body.get("note_change") or "")}


def new_concept(con: sqlite3.Connection, body: dict) -> dict:
    key = str(body.get("set") or "")
    if key not in _all_sets():
        return {"errors": ["choose the section for the new question"]}
    if key in FIXED_SECTIONS:
        return {"errors": ["this section has its own screen; new questions cannot be added to it"]}
    if body.get("type") not in NEW_TYPES:
        return {"errors": ["choose the kind of answer"]}
    if not _who(body):
        return {"errors": ["please write your name"]}
    datatype, long = NEW_TYPES[body["type"]]
    d, errors = _question_fields({**body, "long": long}, datatype, None)
    if errors:
        return {"errors": errors}
    base = _slug(d["name_en"], "q_") or "q_question"
    cid, n = base, 1
    while cid in dic.concepts() or cid in dic.base_concepts():
        n += 1
        cid = f"{base}_{n}"
    d.update({"datatype": datatype, "set": key, "class": "Question"})
    v = _save(con, "concept", cid, d, _who(body), "new question")
    members = [c["id"] for c in dic.section_members(key)]
    en, ne = dic.section_label(key)
    _save(con, "section", key, {"label_en": en, "label_ne": ne, "order": members}, _who(body), f"added {d['name_en'][:60]}")
    return {"id": cid, "version": v}
