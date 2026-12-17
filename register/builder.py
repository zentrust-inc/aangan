"""Clinic form drafts, published versions, and the rules used to save a visit."""
from __future__ import annotations

from copy import deepcopy
import datetime as dt
import json
import math
from pathlib import Path
import re
import secrets

from . import accounts, dictionary as dic, formdefs, formula, layouts

FORMAT = "aangan.form.v1"
CODE = re.compile(r"[a-z][a-z0-9_]{0,59}")
LOINC = re.compile(r"[0-9]{1,7}-[0-9]")
ICD10 = re.compile(r"[A-Za-z][0-9]{2}(?:\.[A-Za-z0-9]{1,2})?")
# ICD-11 MMS stem code, as NP Core's Condition example writes it (BA00): no I or O, optional ".x" or ".xx" detail.
ICD11 = re.compile(r"[0-9A-HJ-NP-Za-hj-np-z][A-HJ-NP-Za-hj-np-z][0-9][0-9A-HJ-NP-Za-hj-np-z](?:\.[0-9A-HJ-NP-Za-hj-np-z]{1,2})?")
# Answer codes the owner may enter beside each choice. Neither is mapped from the other: WHO requires a separate
# written agreement for mappings, so each is entered on its own.
ANSWER_CODES = (("icd10", ICD10, "ICD-10", "I10 or E03.9"), ("icd11", ICD11, "ICD-11", "BA00 or 5A11"))
TYPES = {"Text", "Numeric", "Coded", "Date", "Boolean", "YesNo", "Multi", "Label", "Calculated"}
COMPARISONS = {"is", "is_not", "has_any", "has_none", "filled", "empty", "gt", "lt"}
OPERATIONS = {"sum", "difference", "product", "quotient", "formula"}
MAX_SECTIONS, MAX_QUESTIONS = 40, 250


def _text(value, cap=200):
    return value.strip()[:cap] if isinstance(value, str) else ""


def _new_id(prefix):
    return prefix + secrets.token_hex(10)


def _valid_code(code):
    return isinstance(code, str) and CODE.fullmatch(code) and code not in {"constructor", "prototype"}


FORM_LIBRARY = Path(__file__).resolve().parents[1] / "forms" / "library"
FORM_SUFFIX = ".aangan.form.v1.json"


# R8e: which HMIS register a form's visits belong to. "" is the outpatient (OPD) service, counted in HMIS section 18;
# "emergency" is the emergency service (the HMIS 8.3 register), counted under Emergency Services and section 18a.
SERVICES = ("", "emergency")


def service(raw) -> str:
    return raw if raw in SERVICES else ""


def _metadata(raw):
    raw = raw if isinstance(raw, dict) else {}
    return {"author": _text(raw.get("author"), 120),
            "licence": _text(raw.get("licence"), 100) or "CC BY 4.0",
            "description": _text(raw.get("description"), 300)}


def _installed_metadata(name):
    path = FORM_LIBRARY / (name + FORM_SUFFIX)
    return _metadata(json.loads(path.read_text(encoding="utf-8"))["form"].get("metadata") if path.is_file() else None)


def templates():
    """The bundled form library, available without a network connection."""
    found = []
    for path in sorted(FORM_LIBRARY.glob("*" + FORM_SUFFIX)):
        package = json.loads(path.read_text(encoding="utf-8"))
        form = package["form"]
        found.append({"label_en": form["label_en"], "label_ne": form.get("label_ne", ""),
                      "metadata": _metadata(form.get("metadata")), "package": package})
    return sorted(found, key=lambda item: item["label_en"].casefold())


def catalog():
    return [
        {k: c[k] for k in ("id", "name_en", "name_ne", "datatype", "units", "answers")}
        | {k: c[k] for k in ("loinc", "icd10", "icd11", "regions", "answers_ne", "exclusive", "max_choices", "none_choice") if k in c}
        | {"synonyms": c.get("synonyms", [])}
        for c in dic.concepts().values() if not c.get("retired") and not c.get("replaced_by")
    ]


def _library_section(key):
    en, ne = dic.section_label(key)
    section = dic.build_form("", [key])["sections"][0]
    return {**section, "en": en, "ne": ne, "fixed": key in formdefs.FIXED_SECTIONS}


def _public_definition(name):
    info = dic.form_info(name)
    if not info or info["kind"] not in formdefs.KINDS:
        return None
    sections = info.get("schema")
    if sections is None:
        sections = [_library_section(k) for k in info["items"]]
    metadata = _installed_metadata(name) if info["version"] == 0 and name in dic.BASE_FORMS else _metadata(info.get("metadata"))
    return {k: info[k] for k in ("name", "label_en", "label_ne", "kind", "retired", "access", "service")} | {
        "sections": sections, "metadata": metadata}


def workspace(con, name=None):
    if not name:
        drafts = {r["name"]: json.loads(r["data"]) for r in con.execute("SELECT name, data FROM form_drafts")}
        forms = [{**f, "draft": f["name"] in drafts, "published": True} for f in formdefs.forms_list()]
        forms += [{"name": key, "label_en": d["label_en"], "kind": d["kind"], "version": 0, "draft": True, "published": False}
                  for key, d in drafts.items() if not dic.form_info(key)]
        return {"forms": forms, "concepts": catalog(), "sections": formdefs.library(), "first_start": formdefs.start_needed(con),
                "templates": templates()}
    draft = con.execute("SELECT data, revision FROM form_drafts WHERE name=?", (name,)).fetchone()
    published = _public_definition(name)
    if not draft and not published:
        return {"errors": ["Form not found."]}
    definition = json.loads(draft["data"]) if draft else published
    definition["metadata"] = _metadata(definition.get("metadata"))
    return {"definition": definition, "revision": draft["revision"] if draft else 0,
            "published": dic.form_info(name)["version"] if published else None,
            "history": [{k: v for k, v in h.items() if k != "data"} for h in formdefs.history(con, "form", name)],
            "concepts": catalog(), "sections": formdefs.library()}


def blank(kind="visit", copy_from=None, label=""):
    source = _public_definition(copy_from) if copy_from else None
    kind = kind if kind in formdefs.KINDS else "visit"
    if source:
        sections = deepcopy(source["sections"])
    elif kind == "first":
        sections = [_library_section("identity")]
    else:  # an empty form: one untitled section with no questions, for the owner to build from scratch
        sections = [{"set": _new_id("s_"), "en": "", "ne": "", "concepts": [], "repeating": False}]
    if kind == "first" and not any(s["set"] == "identity" for s in sections):
        sections.insert(0, _library_section("identity"))
    access = dict(source["access"]) if source else dic.default_access("")
    return {"name": _new_id("f_"), "label_en": label, "label_ne": "", "kind": kind, "retired": False, "access": access,
            "service": source["service"] if source else "",
            "sections": sections, "metadata": source["metadata"] if source else _metadata(None)}


def api_get(con, parts, query):
    if not parts:
        return workspace(con)
    if parts == ["new"]:
        return {"definition": blank(query.get("kind", ["visit"])[0], query.get("copy", [""])[0]), "revision": 0,
                "concepts": catalog(), "sections": formdefs.library(), "history": []}
    if len(parts) == 2 and parts[0] == "section":
        if parts[1] not in {s["key"] for s in formdefs.library()}:
            raise ValueError("Section not found.")
        return {"section": _library_section(parts[1])}
    if parts[:1] == ["layouts"]:
        return _layouts_get(con, parts[1:])
    if len(parts) == 2 and parts[0] == "export":
        return export_form(con, parts[1], query.get("draft") == ["1"])
    if len(parts) == 1:
        return workspace(con, parts[0])
    raise ValueError("Form builder action not found.")


def api_post(con, parts, body, actor):
    if not actor:
        raise ValueError("Enter the name of the person changing the form.")
    if parts == ["draft"]:
        return save_draft(con, body.get("definition"), body.get("revision"), actor, body.get("published"))
    if parts == ["publish"]:
        return publish(con, body.get("name"), body.get("revision"), actor, body.get("note"), body.get("published"))
    if parts == ["restore"]:
        return restore(con, body.get("name"), body.get("version"), actor)
    if parts == ["import"]:
        return import_form(con, body.get("package"), actor)
    if parts == ["layouts", "save"]:
        return layouts.save(con, body.get("layout"), actor)
    if parts == ["layouts", "import"]:
        return layouts.import_layout(con, body.get("package"), actor)
    if parts == ["layouts", "retire"]:
        return layouts.retire(con, str(body.get("name") or ""), body.get("retired") is not False, actor)
    raise ValueError("Form builder action not found.")


def _layouts_get(con, parts):
    """Printout layouts (register/layouts.py), kept beside the forms on the owner's Forms screen."""
    if not parts:
        return {"layouts": layouts.listing(con), "codes": sorted(layouts.number_codes())}
    if parts == ["questions"]:
        return {"questions": _layout_questions()}
    if len(parts) == 2 and parts[0] == "get":
        return {"layout": layouts.get(con, parts[1]), "questions": _layout_questions()}
    if len(parts) == 2 and parts[0] == "export":
        return layouts.export(con, parts[1])
    raise ValueError("Layout action not found.")


def _layout_questions():
    """The numbers a layout can show, by code, with their names and units, so the owner picks by name."""
    concepts = dic.concepts()
    out = [{"code": "age", "name_en": "Age at the visit", "name_ne": "भेटको बेलाको उमेर", "units": "years"}]
    for code in sorted(layouts.number_codes() - {"age"}):
        c = concepts[code]
        out.append({"code": code, "name_en": c.get("name_en") or code, "name_ne": c.get("name_ne") or "",
                    "units": c.get("units") or ""})
    return out


def _number(value):
    if value is None or value == "":
        return None
    n = float(value.replace(",", ".") if isinstance(value, str) else value)
    if not math.isfinite(n):
        raise ValueError("Use a finite number.")
    return n


def _choices(raw):
    if not isinstance(raw, list) or len(raw) > 80:
        raise ValueError("A choice list can contain up to 80 entries.")
    return list(dict.fromkeys(a for v in raw if (a := _text(v, 80))))


def _rule(raw, earlier):
    if not raw:
        return None
    if not isinstance(raw, dict) or raw.get("join") not in {"ALL", "ANY"}:
        raise ValueError("Choose ALL or ANY for each visibility rule.")
    conditions = raw.get("conditions")
    if not isinstance(conditions, list) or not 1 <= len(conditions) <= 3:
        raise ValueError("A visibility rule needs one to three conditions.")
    clean = []
    for item in conditions:
        if not isinstance(item, dict) or item.get("field") not in earlier or item.get("op") not in COMPARISONS:
            raise ValueError("Visibility rules can only refer to earlier answer fields outside repeating sections.")
        op, value = item["op"], item.get("value")
        if op in {"gt", "lt"}:
            value = _number(value)
            if value is None:
                raise ValueError("Enter a number for greater-than and less-than rules.")
        elif op in {"has_any", "has_none"}:
            value = _choices(value)
            if not value:
                raise ValueError("Choose at least one value for a checklist rule.")
        elif op in {"is", "is_not"}:
            value = _text(value)
            if not value:
                raise ValueError("Enter the value for an equality rule.")
        else:
            value = None
        clean.append({"field": item["field"], "op": op, "value": value})
    return {"join": raw["join"], "conditions": clean}


def _standard_code(raw, pattern, label, example):
    if isinstance(raw, str):
        code = raw.strip()
        if not code or pattern.fullmatch(code):
            return code.upper()
    raise ValueError(f"{label}: enter a code like {example} or leave it blank.")


def _regions(raw, question):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 24:
        raise ValueError(f"{question}: add one to 24 body regions.")
    regions, names, choices = [], set(), {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(f"{question}: choose a name and symptoms for each body region.")
        name = _text(item.get("name_en"), 80)
        if not name or name.casefold() in names:
            raise ValueError(f"{question}: give each body region a different English name.")
        names.add(name.casefold())
        if not isinstance(item.get("answers"), list) or not 1 <= len(item["answers"]) <= 80:
            raise ValueError(f"{question}, {name}: list one to 80 symptoms.")
        answers, listed = [], set()
        for answer in item["answers"]:
            en = _text(answer.get("name_en"), 80) if isinstance(answer, dict) else ""
            if not en or en in listed:
                raise ValueError(f"{question}, {name}: give each symptom a different English name within the region.")
            listed.add(en)
            choices[en] = None
            answers.append({"name_en": en, "name_ne": _text(answer.get("name_ne"), 120)})
        regions.append({"name_en": name, "name_ne": _text(item.get("name_ne"), 120), "answers": answers})
    if len(choices) > 80:
        raise ValueError(f"{question}: a checklist can have up to 80 different symptoms.")
    return regions, list(choices)


def _question(raw, key, earlier, fixed):
    code, datatype = raw.get("id"), raw.get("datatype")
    if not _valid_code(code) or datatype not in TYPES:
        raise ValueError("Give each question a valid code and answer type.")
    old = dic.concepts().get(code)
    name = _text(raw.get("name_en"))
    if not name:
        raise ValueError("Each question needs English wording.")
    units = _text(raw.get("units"), 20)
    if old and (old["datatype"] != datatype or old.get("units", "") != units):
        raise ValueError(f"{name}: use a new question code when changing its answer type or unit.")
    synonyms = raw.get("synonyms") or []
    if isinstance(synonyms, str):
        synonyms = synonyms.split("|")
    question = {**(old or {}), "id": code, "set": (old or {}).get("set") or key,
                "class": (old or {}).get("class", "Question"), "datatype": datatype, "name_en": name,
                "name_ne": _text(raw.get("name_ne")), "note": _text(raw.get("note"), 300),
                "units": units, "long": bool(raw.get("long")), "retired": bool(raw.get("retired")),
                "required": bool(raw.get("required")) and datatype not in {"Label", "Calculated"},
                "synonyms": _choices(synonyms), "answers": []}
    if old and isinstance(old.get("synonyms"), str) and not raw.get("synonyms"):
        question["synonyms"] = [s.strip() for s in old["synonyms"].split("|") if s.strip()]
    if "loinc" in raw or "loinc" in question:
        question["loinc"] = _standard_code(raw.get("loinc", ""), LOINC, f"{name} (LOINC)", "29463-7")
    for key in ("icd10", "icd11", "regions", "answers_ne", "exclusive", "max_choices"):
        question.pop(key, None)
    if datatype in {"Coded", "Multi"}:
        if datatype == "Multi" and not fixed and "regions" in raw:
            question["regions"], question["answers"] = _regions(raw["regions"], name)
        else:
            question["answers"] = _choices((old or {}).get("answers", []) if fixed else raw.get("answers", []))
            if len(question["answers"]) < 2 and not (fixed or code in {"condition", "medicine"}):
                raise ValueError(f"{name}: list at least two choices.")
        gone = (old or {}).get("answers", []) + (old or {}).get("answers_old", [])
        question["answers_old"] = [a for a in dict.fromkeys(gone) if a not in question["answers"]]
        # Nepali wording for each choice. The saved answer is always the English choice, so it stays stable.
        names_ne = raw["answers_ne"] if "answers_ne" in raw else (old or {}).get("answers_ne")
        names_ne = names_ne if isinstance(names_ne, dict) else {}
        names_ne = {a: t for a in question["answers"] if (t := _text(names_ne.get(a), 120))}
        if names_ne:
            question["answers_ne"] = names_ne
        if datatype == "Multi":
            # Choices that clear the others ("I'm not sure", "Prefer to skip"); none_choice is the older single form.
            exclusive = raw["exclusive"] if "exclusive" in raw else (old or {}).get("exclusive")
            exclusive = exclusive if isinstance(exclusive, list) else []
            exclusive = list(dict.fromkeys(e for e in [_text(raw.get("none_choice"), 80), *(_text(v, 80) for v in exclusive)] if e))
            if any(e not in question["answers"] for e in exclusive):
                raise ValueError(f"{name}: a choice that clears the others must be one of its choices.")
            question["none_choice"] = exclusive[0] if exclusive else ""
            if len(exclusive) > 1:  # one clearing choice keeps the older single none_choice form
                question["exclusive"] = exclusive
            limit = raw["max_choices"] if "max_choices" in raw else (old or {}).get("max_choices")
            if limit not in (None, ""):
                try:
                    limit = int(limit)
                except (TypeError, ValueError):
                    raise ValueError(f"{name}: the most choices allowed must be a whole number.") from None
                if not 1 <= limit < len(question["answers"]):
                    raise ValueError(f"{name}: the most choices allowed must be between 1 and {len(question['answers']) - 1}.")
                question["max_choices"] = limit
        else:
            question["none_choice"] = ""
    for key, pattern, title, example in ANSWER_CODES:
        if datatype not in {"Coded", "Multi", "YesNo"} or key not in raw:
            continue
        codes = raw[key]
        if not isinstance(codes, dict):
            raise ValueError(f"{name}: enter an {title} code beside each choice you want to code.")
        choices = ["Yes", "No"] if datatype == "YesNo" else question["answers"]
        question[key] = {}
        for answer in choices:
            code = _standard_code(codes.get(answer, ""), pattern, f"{name}, {answer} ({title})", example)
            if code:
                question[key][answer] = code
    if datatype in {"Numeric", "Calculated"}:
        for low, high in (("absolute_low", "absolute_high"), ("warning_low", "warning_high")):
            question[low], question[high] = _number(raw.get(low)), _number(raw.get(high))
            if question[low] is not None and question[high] is not None and question[low] >= question[high]:
                raise ValueError(f"{name}: the lower limit must be below the upper limit.")
    if datatype == "Calculated":
        calc = raw.get("calculation")
        if isinstance(calc, dict) and calc.get("operation") == "formula":
            expression = calc.get("expression")
            try:
                _, fields = formula.parse(expression)
            except formula.FormulaError as error:
                raise ValueError(f"{name}: {error}") from None
            for f in fields:
                if f not in earlier or earlier[f] not in {"Numeric", "Calculated"}:
                    raise ValueError(f"{name}: the formula uses {{{f}}}, which is not an earlier number question on this form.")
            question["calculation"] = {"operation": "formula", "expression": expression.strip(), "fields": fields}
            question["show_if"] = _rule(raw.get("show_if"), earlier)
            return {k: v for k, v in question.items() if not k.startswith("_")}
        fields = calc.get("fields") if isinstance(calc, dict) else None
        if (not isinstance(fields, list) or not 2 <= len(fields) <= 6 or calc.get("operation") not in OPERATIONS
                or any(f not in earlier or earlier[f] not in {"Numeric", "Calculated"} for f in fields)):
            raise ValueError(f"{name}: pick earlier number fields and an operation.")
        if calc["operation"] in {"difference", "quotient"} and len(fields) != 2:
            raise ValueError(f"{name}: subtraction and division need exactly two fields.")
        question["calculation"] = {"operation": calc["operation"], "fields": list(fields)}
    question["show_if"] = _rule(raw.get("show_if"), earlier)
    return {k: v for k, v in question.items() if not k.startswith("_")}


def normalize(definition):
    if not isinstance(definition, dict):
        raise ValueError("Expected a form definition.")
    name, kind = definition.get("name"), definition.get("kind")
    label = _text(definition.get("label_en"), 80)
    if not _valid_code(name) or kind not in formdefs.KINDS or not label:
        raise ValueError("Give the form an English name and choose its visit type.")
    if name in dic.INTERNAL_FORMS or (name in dic.BASE_FORMS and kind != dic.BASE_FORMS[name][2]):
        raise ValueError("The installed form must keep its visit type.")
    raw_sections = definition.get("sections")
    if not isinstance(raw_sections, list) or not 1 <= len(raw_sections) <= MAX_SECTIONS:
        raise ValueError("A form needs one to forty sections.")
    sections, keys, seen, earlier = [], set(), set(), {}
    for raw in raw_sections:
        key, questions = raw["set"], raw.get("concepts")
        if not _valid_code(key) or key in keys or not isinstance(questions, list):
            raise ValueError("Each section needs a unique code.")
        keys.add(key)
        fixed = key in formdefs.FIXED_SECTIONS
        repeating = key in dic.REPEATING or bool(raw.get("repeating") and not fixed)
        show_if = _rule(raw.get("show_if"), earlier)
        if fixed and show_if:
            raise ValueError("The clinic’s built-in sections cannot be hidden.")
        if fixed:
            members = {c["id"] for c in dic.section_members(key)}
            if {q["id"] for q in questions} != members:
                raise ValueError("Keep the built-in questions in the clinic’s fixed sections.")
        clean = []
        for q in questions:
            # Rules and calculations within repeating groups use earlier fields outside that group.
            question = _question(q, key, earlier, fixed)
            code = question["id"]
            if code in seen or len(seen) >= MAX_QUESTIONS:
                raise ValueError("Use each question once per form, with at most 250 questions.")
            if fixed and (question["show_if"] or question["retired"] and code in {"name", "mobile"}):
                raise ValueError("Built-in questions cannot be hidden by rules. Keep name and phone in use.")
            seen.add(code)
            clean.append(question)
            if not repeating and not question["retired"] and question["datatype"] != "Label":
                earlier[code] = question["datatype"]
        standalone = bool(len(clean) == 1 and clean[0]["id"] == key and not repeating)
        sections.append({"set": key, "en": _text(raw.get("en"), 80), "ne": _text(raw.get("ne"), 80),
                         "repeating": repeating, "fixed": fixed or standalone, "single": standalone,
                         "show_if": show_if, "concepts": clean})
    for section in sections:
        if section["set"] in seen and not section["single"]:
            raise ValueError("A section code cannot also be a question code.")
    if kind == "first" and "identity" not in keys:
        raise ValueError("A new patient form needs the Who section.")
    return {"name": name, "label_en": label, "label_ne": _text(definition.get("label_ne"), 80),
            "kind": kind, "retired": bool(definition.get("retired")),
            "access": dic.clean_access(name, definition.get("access")), "service": service(definition.get("service")),
            "sections": sections, "metadata": _metadata(definition.get("metadata"))}


def _check_publication(name, expected):
    if expected is not None:
        published = dic.form_info(name)
        if expected != (published["version"] if published else -1):
            raise ValueError("The published form changed in another window. Reopen the editor before continuing.")


def save_draft(con, definition, revision, actor, expected=None):
    form = normalize(definition)
    name = form["name"]
    _check_publication(name, expected)
    existing = con.execute("SELECT revision FROM form_drafts WHERE name=?", (name,)).fetchone()
    if revision != (existing["revision"] if existing else 0):
        raise ValueError("This draft changed in another window. Reopen it before saving.")
    with con:
        con.execute("INSERT INTO form_drafts VALUES (?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
                    "data=excluded.data, revision=excluded.revision, saved_by=excluded.saved_by, saved_at=excluded.saved_at",
                    (name, json.dumps(form, ensure_ascii=False), revision + 1, accounts.name(actor), formdefs._now()))
        if isinstance(actor, dict):
            accounts.audit(con, actor, "form.draft_saved", name, "Revision " + str(revision + 1))
    return {"definition": form, "revision": revision + 1}


def _publish(con, form, actor, note, discard_draft=True):
    form = normalize(form)
    name = form["name"]
    payload = {k: form[k] for k in ("label_en", "label_ne", "kind", "retired", "access", "service", "metadata")}
    payload.update(items=[s["set"] for s in form["sections"]], schema=form["sections"])
    if formdefs._leaves_no_new_patient_form(name, payload) and not (
        payload["kind"] == "first" and not payload["retired"] and "identity" in payload["items"]
    ):
        raise ValueError(formdefs.NEEDS_FIRST)
    with con:
        for section in form["sections"]:
            for question in section["concepts"]:
                code = question["id"]
                if code not in dic.concepts():
                    # The visit uses its snapshot. The catalog keeps new codes available for reuse.
                    data = {k: v for k, v in question.items() if k not in {"required", "show_if", "calculation"}}
                    data["set"] = ""
                    formdefs.record_version(con, "concept", code, data, accounts.name(actor))
        version = formdefs.record_version(con, "form", name, payload, accounts.name(actor), note)
        if isinstance(actor, dict):
            accounts.audit(con, actor, "form.published" if discard_draft else "form.restored", name, f"Version {version} · {note}")
        if discard_draft:
            con.execute("DELETE FROM form_drafts WHERE name=?", (name,))
    formdefs.load(con)
    return {"name": name, "version": version}


def publish(con, name, revision, actor, note="", expected=None):
    _check_publication(name, expected)
    draft = con.execute("SELECT data, revision FROM form_drafts WHERE name=?", (name,)).fetchone()
    if not draft or draft["revision"] != revision:
        raise ValueError("Save the latest draft before publishing.")
    return _publish(con, json.loads(draft["data"]), actor, _text(note, 300))


def restore(con, name, version, actor):
    form = _public_definition(name)
    if not form:
        raise ValueError("Form not found.")
    if version == 0 and name in dic.BASE_FORMS:
        en, ne, kind = dic.BASE_FORMS[name]
        items = dic._base_form_items(name)
        form.update(label_en=en, label_ne=ne, kind=kind, retired=False, access=dic.default_access(name), service="",
                    sections=[_library_section(k) for k in items], metadata=_installed_metadata(name))
    else:
        row = con.execute("SELECT data FROM dict_versions WHERE kind='form' AND key=? AND version=?", (name, version)).fetchone()
        if not row:
            raise ValueError("Form version not found.")
        data = json.loads(row["data"])
        form.update({k: data[k] for k in ("label_en", "label_ne", "kind", "retired")})
        form["access"] = dic.clean_access(name, data.get("access"))
        form["service"] = service(data.get("service"))
        form["sections"] = data.get("schema") or [_library_section(k) for k in data["items"]]
        form["metadata"] = _metadata(data.get("metadata"))
    return _publish(con, form, actor, f"Restored version {version}", discard_draft=False)


def export_form(con, name, use_draft=False):
    if use_draft:
        workspace_data = workspace(con, name)
        if "definition" not in workspace_data:
            raise ValueError("Form not found.")
        form = workspace_data["definition"]
    else:
        form = _public_definition(name)
    if not form:
        raise ValueError("Publish the form first or export its draft.")
    form = normalize(form)
    if not form["service"]:  # an outpatient form's file stays as it was before R8e
        del form["service"]
    return {"format": FORMAT, "form": form}


def import_form(con, package, actor):
    if not isinstance(package, dict) or package.get("format") != FORMAT or not isinstance(package.get("form"), dict):
        raise ValueError("Choose an aangan.form.v1 file.")
    form = deepcopy(package["form"])
    form["name"] = _new_id("f_")
    taken = {(dic.form_info(n) or {}).get("label_en") for n in dic.form_names()}
    taken |= {json.loads(r["data"]).get("label_en") for r in con.execute("SELECT data FROM form_drafts")}
    if _text(form.get("label_en"), 80) in taken:
        form["label_en"] = _text(form["label_en"], 69) + " (imported)"
    identifiers = {}
    for section in form["sections"]:
        for q in section["concepts"]:
            old = dic.concepts().get(q["id"])
            if old and any(old.get(k, "") != q.get(k, "") for k in ("name_en", "datatype", "units")):
                if section["set"] in formdefs.FIXED_SECTIONS:
                    if any(old.get(k, "") != q.get(k, "") for k in ("datatype", "units")):
                        raise ValueError("Built-in questions must keep their answer type and unit.")
                    continue
                identifiers[q["id"]] = _new_id("q_")
    def rewrite(rule):
        for test in (rule or {}).get("conditions", []):
            test["field"] = identifiers.get(test["field"], test["field"])
    for section in form["sections"]:
        section["set"] = identifiers.get(section["set"], section["set"])
        rewrite(section.get("show_if"))
        for q in section["concepts"]:
            q["id"] = identifiers.get(q["id"], q["id"])
            rewrite(q.get("show_if"))
            if q.get("calculation"):
                q["calculation"]["fields"] = [identifiers.get(x, x) for x in q["calculation"]["fields"]]
                if isinstance(q["calculation"].get("expression"), str):
                    q["calculation"]["expression"] = re.sub(
                        r"\{\s*([^{}]+?)\s*\}", lambda m: "{" + identifiers.get(m.group(1), m.group(1)) + "}",
                        q["calculation"]["expression"])
    return save_draft(con, form, 0, actor)


def _plain(value):
    return value.get("value") if isinstance(value, dict) else value


def _present(value):
    if isinstance(value, str):
        return bool(value.strip())
    return value not in (None, [], False) or (isinstance(value, (float, int)) and not isinstance(value, bool))


def visible(rule, context):
    if not rule:
        return True
    def matches(test):
        value, target, op = context.get(test["field"]), test["value"], test["op"]
        if op in {"filled", "empty"}:
            return _present(value) == (op == "filled")
        if op in {"has_any", "has_none"}:
            found = any(x in (value if isinstance(value, list) else [value]) for x in target)
            return found == (op == "has_any")
        if op in {"gt", "lt"}:
            try:
                n = _number(value)
            except (TypeError, ValueError):
                return False
            return n is not None and (n > target if op == "gt" else n < target)
        return (str(value) == target) == (op == "is")
    result = map(matches, rule["conditions"])
    return all(result) if rule["join"] == "ALL" else any(result)


def _calculate(calc, context):
    if calc.get("operation") == "formula":
        try:
            tree, fields = formula.parse(calc["expression"])
            result = formula.evaluate(tree, {f: _number(context.get(f)) for f in fields})
        except (TypeError, ValueError):
            return None
        return None if result is None else formula.round_half_away(result, 3)
    try:
        values = [_number(context.get(key)) for key in calc["fields"]]
        if None in values:
            return None
        op = calc["operation"]
        result = (sum(values) if op == "sum" else math.prod(values) if op == "product" else
                  values[0] - values[1] if op == "difference" else values[0] / values[1])
        return formula.round_half_away(result, 3) if math.isfinite(result) else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def visit_values(schema, values, rows, permitted=None):
    """Return only visible answers and server-computed values, before touching SQLite."""
    if not isinstance(values, dict) or not isinstance(rows, dict):
        return {}, {}, set(), ["Expected visit answers and groups."]
    clean, clean_rows, context, hidden, errors = {}, {}, {}, set(), []
    for section in schema:
        section_visible = visible(section.get("show_if"), context)
        repeating = section["repeating"]
        items = rows.get(section["set"], []) if repeating else [values]
        if not isinstance(items, list) or len(items) > 100 or any(not isinstance(r, dict) for r in items):
            return {}, {}, set(), ["A repeating section can contain up to 100 rows."]
        if not section_visible:
            hidden.update(q["id"] for q in section["concepts"])
        for item in items if section_visible else []:
            out = {}
            for q in section["concepts"]:
                code = q["id"]
                if permitted is not None and code not in permitted:
                    hidden.add(code)
                    continue
                if q.get("retired") or q["datatype"] == "Label":
                    continue
                if not visible(q.get("show_if"), context):
                    hidden.add(code)
                    continue
                answer = _calculate(q["calculation"], context) if q.get("calculation") else item.get(code)
                if q.get("required") and not _present(_plain(answer)):
                    errors.append(f"{q['name_en']} is required.")
                if _present(_plain(answer)):
                    out[code] = answer
                    if not repeating:
                        value = _plain(answer)
                        if isinstance(answer, dict) and answer.get("unit") and q["datatype"] == "Numeric":
                            try:
                                value = dic.to_stored_unit(code, _number(value), answer["unit"])
                            except (TypeError, ValueError):
                                pass
                        context[code] = value
            if repeating and out:
                clean_rows.setdefault(section["set"], []).append(out)
            elif not repeating:
                clean.update(out)
    return clean, clean_rows, hidden, errors


def validate_answer(q, raw, unit):
    kind = q["datatype"]
    if kind == "Multi":
        if not isinstance(raw, list) or any(not isinstance(a, str) or a not in q["answers"] for a in raw):
            return None, f"{q['name_en']}: choose listed options."
        values = list(dict.fromkeys(raw))
        exclusive = q.get("exclusive") or ([q["none_choice"]] if q.get("none_choice") else [])
        picked = [e for e in exclusive if e in values]
        if picked and len(values) > 1:
            return None, f"{q['name_en']}: \"{picked[0]}\" is an exclusive choice and cannot be combined with others."
        if q.get("max_choices") and len(values) > q["max_choices"]:
            return None, f"{q['name_en']}: choose at most {q['max_choices']}."
        return json.dumps(values, ensure_ascii=False), None
    if kind == "YesNo":
        return (raw, None) if raw in ("Yes", "No") else (None, f"{q['name_en']}: choose Yes or No.")
    if kind == "Calculated":
        return _number(raw), None
    return dic.validate(q["id"], raw, unit, concept=q)
