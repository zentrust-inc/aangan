"""The concept dictionary: one definition for every item the Register records."""
from __future__ import annotations

import csv
import functools
import math
import os
import re

HERE = os.path.dirname(__file__)
CODE_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "codes"))


def _read(name: str, directory: str = HERE) -> list[dict]:
    with open(os.path.join(directory, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


# What the superadmin changed in the Forms screen (register/formdefs.py keeps every version in the database).
# kind -> key -> the latest version's data. The CSV files stay the starting point and are never written.
_OVERLAY: dict[str, dict[str, dict]] = {"form": {}, "section": {}, "concept": {}}


def set_overlay(overlay: dict[str, dict[str, dict]]) -> None:
    global _OVERLAY
    _OVERLAY = {k: dict(overlay.get(k) or {}) for k in ("form", "section", "concept")}
    concepts.cache_clear()
    form.cache_clear()


def overlay() -> dict[str, dict[str, dict]]:
    return _OVERLAY


@functools.lru_cache(maxsize=1)
def base_concepts() -> dict[str, dict]:
    loinc = {r["code"]: r["loinc"] for filename in ("labs.csv", "vitals.csv") for r in _read(filename, CODE_DIR)}
    out = {}
    for i, r in enumerate(_read("concepts.csv")):
        r["answers"] = [a for a in r["answers"].split("|") if a]
        if r["id"] in loinc:
            r["loinc"] = loinc[r["id"]]
        for k in ("absolute_low", "absolute_high"):
            r[k] = float(r[k]) if r[k] else None
        r["_pos"] = i
        out[r["id"]] = r
    return out


CONCEPT_BLANK = {"class": "Question", "ring": "", "datatype": "Text", "units": "", "name_en": "", "name_ne": "", "synonyms": "",
                 "answers": [], "absolute_low": None, "absolute_high": None, "set": "", "note": "", "snomed": "", "loinc": "",
                 "dimension": "", "replaced_by": ""}


@functools.lru_cache(maxsize=1)
def concepts() -> dict[str, dict]:
    out = {k: dict(v) for k, v in base_concepts().items()}
    n = len(out)
    for cid, data in _OVERLAY["concept"].items():
        if cid not in out:
            n += 1
        out[cid] = {**CONCEPT_BLANK, "_pos": n, **(out.get(cid) or {}), **data, "id": cid}
    return out


@functools.lru_cache(maxsize=1)
def medicines() -> list[dict]:
    return _read("medicines.csv")


REPEATING = {"medicines", "conditions", "allergies"}  # sets entered as rows of a table


# Section titles (English, Nepali). A set without a title is gathered with other short ones under "More about them".
SECTION_LABELS = {
    "identity": ("Who", "बिरामी"), "address": ("Address", "ठेगाना"), "vitals": ("Vitals", "उचाई, तौल, रक्तचाप"),
    "conditions": ("Other health problems", "अन्य स्वास्थ्य समस्याहरू"),
    "medicines": ("Medication history", "औषधीको इतिहास"), "allergies": ("Allergies (as the patient tells)", "एलर्जी"),
    "doctor_note": ("Doctor's note", "डाक्टरको टिप्पणी"),
    # Nepal's EMR directive 2081, §18: the Health ID, or another ID when there is none, and who pays each visit
    "id_documents": ("ID documents", "परिचयपत्र"), "payment": ("Payment", "भुक्तानी"),
    # the usual forms (A0, 9 Dec 2026)
    "complaint": ("Main complaint", "मुख्य समस्या"), "history": ("History", "इतिहास"),
    "examination": ("Examination", "शारीरिक जाँच"), "assessment_plan": ("Assessment and plan", "मूल्याङ्कन र योजना"),
    # the lab report form
    "lab_name": ("Lab", "ल्याब"), "glycaemic": ("Sugar and insulin", "सुगर र इन्सुलिन"),
    "lipid": ("Fats (lipids)", "बोसो (लिपिड)"), "kidney": ("Kidney", "मिर्गौला"), "liver": ("Liver", "कलेजो"),
    "inflammation": ("Inflammation", "सुजन"), "urine": ("Urine", "पिसाब"), "thyroid": ("Thyroid", "थाइराइड"),
    "blood count": ("Blood count", "रगत"), "vitamins": ("Vitamins", "भिटामिन"),
}
# The forms in forms.csv: name -> (English, Nepali, kind). "first" starts a new patient; "visit" is a later visit.
# The names first_visit and follow_up stay as they were so saved visits keep pointing at the right form.
BASE_FORMS = {"first_visit": ("New patient", "नयाँ बिरामी", "first"), "follow_up": ("Follow-up visit", "फलो-अप भेट", "visit"),
              "vitals_only": ("Vitals only", "उचाई, तौल, रक्तचाप मात्र", "visit")}
INTERNAL_FORMS = {"lab_report", "story", "details"}  # filled by the app itself, never shown in the Forms screen
# "details" holds corrections to the name, phone, address and other details of a patient whose record came from an
# import (an earlier register or another program). It is not a visit; see entries.details_overlay.
INTERNAL_LABELS = {"details": ("Patient details", "बिरामीको विवरण")}

# Who may fill in a form, besides the owner (always) and read-only accounts (never). Set per form in the Forms screen
# and kept in its published version; a form saved before that setting existed gets this default, which is how the app
# behaved before: doctors fill every form, staff only Vitals and lab reports.
ACCESS_ROLES = ("doctor", "staff")
STAFF_FORMS = {"vitals_only", "lab_report", "details"}


def default_access(name: str) -> dict:
    return {"doctor": True, "staff": name in STAFF_FORMS}


def clean_access(name: str, raw) -> dict:
    base = default_access(name)
    if not isinstance(raw, dict):
        return base
    return {role: raw[role] if isinstance(raw.get(role), bool) else base[role] for role in ACCESS_ROLES}


def _base_form_items(name: str) -> list[str]:
    return [r["item"] for r in sorted((r for r in _read("forms.csv") if r["form"] == name), key=lambda r: int(r["order"]))]


def form_names() -> list[str]:
    names = list(dict.fromkeys(r["form"] for r in _read("forms.csv")))
    return names + [n for n in _OVERLAY["form"] if n not in names]


def form_info(name: str) -> dict | None:
    """Title, kind, version and section keys of a form as it is now (the latest saved version, else forms.csv)."""
    o = _OVERLAY["form"].get(name)
    base = _base_form_items(name)
    if not o and not base:
        return None
    if name in INTERNAL_LABELS:
        en, ne, kind = *INTERNAL_LABELS[name], "internal"
    else:
        en, ne, kind = BASE_FORMS.get(name, (name.replace("_", " ").capitalize(), "", "internal" if name in INTERNAL_FORMS else "visit"))
    info = {"name": name, "label_en": en, "label_ne": ne, "kind": kind, "version": 0, "retired": False, "items": base,
            "service": ""}
    if o:
        info.update({k: o[k] for k in ("label_en", "label_ne", "kind", "retired", "items", "metadata", "service") if k in o})
    # the lab report is filled by the app for doctors and staff alike; it has no setting
    info["access"] = default_access(name) if name in INTERNAL_FORMS else clean_access(name, (o or {}).get("access"))
    if o:
        info["version"] = o.get("_version", 0)
        if "schema" in o:
            info["schema"] = o["schema"]
    return info


def section_label(key: str) -> tuple[str, str]:
    o = _OVERLAY["section"].get(key) or {}
    en, ne = SECTION_LABELS.get(key, ("", ""))
    return o.get("label_en", en), o.get("label_ne", ne)


def section_members(key: str) -> list[dict]:
    """The questions of a section, in the order the superadmin set (new ones go last)."""
    cs = concepts()
    members = [c for c in cs.values() if c["set"] == key or c["set"] == f"panel: {key}"]
    order = (_OVERLAY["section"].get(key) or {}).get("order") or []
    rank = {cid: i for i, cid in enumerate(order)}
    return sorted(members, key=lambda c: (rank.get(c["id"], len(rank)), c["_pos"]))


def build_form(name: str, items: list[str]) -> dict:
    cs = concepts()
    sections = []
    for key in items:
        en, ne = section_label(key)
        if key in cs:
            sections.append({"set": key, "repeating": False, "concepts": [cs[key]], "en": en, "ne": ne})
        else:
            sections.append({"set": key, "repeating": key in REPEATING, "concepts": section_members(key), "en": en, "ne": ne})
    return {"name": name, "sections": sections}


@functools.lru_cache(maxsize=16)
def form(name: str) -> dict | None:
    info = form_info(name)
    if not info:
        return None
    sections = info.get("schema")
    out = build_form(name, info["items"]) if sections is None else {"name": name, "sections": sections, "managed": True}
    out.update({k: info[k] for k in ("label_en", "label_ne", "kind", "version", "retired", "access")})
    return out


# multiply a value in the alternative unit by this factor to get the stored unit
SI_FACTORS = {"glucose": ("mmol/L", 18.0), "glucose_pp": ("mmol/L", 18.0), "tg": ("mmol/L", 88.57),
              "hdl": ("mmol/L", 38.67), "ldl": ("mmol/L", 38.67), "total_cholesterol": ("mmol/L", 38.67),
              "creatinine": ("µmol/L", 1 / 88.4), "uric_acid": ("µmol/L", 1 / 59.48)}


def to_stored_unit(concept_id: str, value: float, unit: str | None) -> float:
    if unit and concept_id in SI_FACTORS and unit == SI_FACTORS[concept_id][0]:
        return value * SI_FACTORS[concept_id][1]
    if unit == "mmol/mol" and concept_id == "hba1c":
        return value * 0.0915 + 2.15
    return value


def validate(concept_id: str, raw, unit: str | None = None, *, concept=None) -> tuple[object, str | None]:
    """-> (clean value, error message or None). Blank means 'not entered'."""
    c = concept if concept is not None else concepts().get(concept_id)
    if c is None:
        return None, f"unknown item {concept_id}"
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, None
    dt = c["datatype"]
    if dt == "Numeric":
        try:
            v = float(str(raw).replace(",", "."))
        except ValueError:
            return None, f"{c['name_en']}: not a number"
        if not math.isfinite(v):
            return None, f"{c['name_en']}: not a finite number"
        v = round(to_stored_unit(concept_id, v, unit), 3)
        lo, hi = c["absolute_low"], c["absolute_high"]
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            if lo is not None and hi is not None:
                return None, f"{c['name_en']}: {v:g} looks like a typing mistake (expected {lo:g}–{hi:g} {c['units']})"
            return None, f"{c['name_en']}: {v:g} is outside the allowed range."
        return v, None
    if dt == "Coded" and c["answers"] and c["set"] != "conditions" and c["id"] != "medicine":
        if str(raw) not in c["answers"] and str(raw) not in (c.get("answers_old") or []):
            return None, f"{c['name_en']}: '{raw}' is not one of the choices"
        return str(raw), None
    if dt == "Boolean":
        return (1 if raw in (True, 1, "1", "true", "yes") else None), None
    if dt == "Date":
        # medicine start/stop may be only a year (old history the patient remembers)
        pat = r"\d{4}(-\d{2}(-\d{2})?)?" if c["id"] in ("medicine_start", "medicine_stop") else r"\d{4}-\d{2}-\d{2}"
        if not re.fullmatch(pat, str(raw)):
            return None, f"{c['name_en']}: date must be YYYY-MM-DD" + (" or a year" if "?" in pat else "")
        return str(raw), None
    if c["id"] == "national_id":
        return national_id(raw)
    return str(raw).strip()[:4000], None


NEPALI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def national_id(raw) -> tuple[str | None, str | None]:
    """The National Identity Number (NIN), kept as its 10 digits. Spaces and dashes are dropped and Nepali digits are
    read as digits, so the same number typed two ways is the same number (duplicate check, search, export)."""
    text = str(raw).strip().translate(NEPALI_DIGITS)
    digits = re.sub(r"[\s\-./]", "", text)
    if not re.fullmatch(r"\d{10}", digits):
        return None, "National ID number (NIN): type the 10 digits on the National Identity Card."
    return digits, None


# ---------------------------------------------------------------- Nepal drug index
_DRUGS: list[dict] | None = None
UNIT_SHORT = {"MILLIGRAM": "mg", "MICROGRAM": "mcg", "GRAM": "g", "MILLILITER": "ml", "MILLILITRE": "ml", "LITER": "L",
              "INTERNATIONAL UNIT": "IU", "UNIT": "units", "PERCENT": "%", "% W/W": "% w/w", "% W/V": "% w/v"}


BUNDLED_DRUGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nepal_drugs.csv")


def load_drug_index(path: str | None = None) -> int:
    """Read the DDA Nepal registered-drug list. Returns rows loaded.

    `path` (the drug_index setting) may point to a newer abhilekh-nepal-drugs.zip or its drugs.csv. Without it, or if
    that file is missing, Aangan reads the list it ships with (nepal_drugs.csv, made by tools/make_nepal_drugs.py), so
    every install has the whole registered list with no Drive folder needed."""
    global _DRUGS, _GENERICS, _DDA_IX
    _DRUGS, _GENERICS, _DDA_IX = [], None, None
    if not path or not os.path.exists(path):
        path = BUNDLED_DRUGS
    if not os.path.exists(path):
        return 0
    import io
    import zipfile

    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.endswith("/drugs.csv") or n == "drugs.csv"), None)
            if not name:
                return 0
            text = z.read(name).decode("utf-8", "replace")
    else:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    seen = set()
    for r in csv.DictReader(io.StringIO(text)):
        if r.get("system") not in ("ALLOPATHY - HUMAN", "AYURVEDIC"):
            continue
        brand = re.sub(r"\s+", " ", r["brand"]).strip()
        gen = " + ".join(g.strip().lower() for g in r["generics"].split("|") if g.strip())
        unit = UNIT_SHORT.get(r["strength_unit"].strip().upper(), r["strength_unit"].lower())
        strength = f"{r['strength']} {unit}".strip() if r.get("strength") else ""
        k = (brand.lower(), gen, strength)
        if not brand or k in seen:
            continue
        seen.add(k)
        _DRUGS.append({"brand": brand, "generic": gen, "strength": strength, "form": r["dosage_form"].lower(),
                       "system": "ayurvedic" if r["system"] == "AYURVEDIC" else "allopathic",
                       "atc": r.get("atc_codes", ""), "maker": (r.get("manufacturer") or "").strip().title(), "valid": str(r.get("registration_valid") or "").strip().lower() in ("1", "true", "yes"),
                       "_k": re.sub(r"[^a-z0-9]", "", brand.lower()), "_g": re.sub(r"[^a-z0-9]", "", gen),
                       "strength_note": ""})
    check_strengths(_DRUGS)
    return len(_DRUGS)


# ATC code -> the class words the rest of the app uses (story.CONDITIONS reads these)
ATC_CLASS = [("A10A", "insulin"), ("A10BA", "biguanide"), ("A10BB", "sulfonylurea"), ("A10BF", "glucosidase inhibitor"),
             ("A10BG", "glitazone"), ("A10BH", "dpp-4 inhibitor"), ("A10BJ", "glp-1 agonist"), ("A10BK", "sglt2 inhibitor"),
             ("A10BX", "meglitinide"), ("A10BD", "diabetes combination"), ("C09C", "arb"), ("C09D", "arb"),
             ("C09A", "ace inhibitor"), ("C09B", "ace inhibitor"), ("C08", "calcium channel blocker"),
             ("C07", "beta-blocker"), ("C03", "diuretic"), ("C02CA", "alpha-blocker"), ("C10AA", "statin"),
             ("C10AB", "fibrate"), ("C10AX09", "ezetimibe"), ("C10BA", "statin"), ("H03A", "thyroid"),
             ("H03B", "thyroid"), ("B01AC", "antiplatelet"), ("B01AA", "anticoagulant"), ("B01AF", "anticoagulant"),
             ("M04", "gout"), ("A11", "vitamin"), ("A12", "mineral"), ("N06A", "antidepressant"), ("N03", "antiepileptic"),
             ("N05B", "anxiolytic"), ("N05C", "sleep medicine"), ("G04C", "prostate"), ("A02B", "acid reducer"),
             ("R03", "inhaler / asthma")]


def atc_class(atc: str) -> str:
    out = []
    for code in (atc or "").split("|"):
        c = next((lbl for pre, lbl in ATC_CLASS if code.strip().upper().startswith(pre)), "")
        if c and c not in out:
            out.append(c)
    return " + ".join(out)


# The largest single tablet or capsule made, for medicines this clinic sees (mg unless the unit says otherwise).
# Anything above it in the DDA list is a typing mistake there, not a real product.
MAX_UNIT = {"glimepiride": 8, "metformin": 1000, "gliclazide": 120, "glibenclamide": 10, "glipizide": 10,
            "sitagliptin": 100, "vildagliptin": 100, "linagliptin": 5, "teneligliptin": 40, "saxagliptin": 5,
            "dapagliflozin": 10, "empagliflozin": 25, "canagliflozin": 300, "pioglitazone": 45, "voglibose": 0.3,
            "acarbose": 100, "repaglinide": 2, "atorvastatin": 80, "rosuvastatin": 40, "simvastatin": 80,
            "fenofibrate": 300, "ezetimibe": 10, "amlodipine": 10, "s-amlodipine": 5, "losartan": 100,
            "telmisartan": 80, "olmesartan": 40, "irbesartan": 300, "valsartan": 320, "atenolol": 100,
            "metoprolol": 200, "bisoprolol": 10, "nebivolol": 10, "hydrochlorothiazide": 50, "chlorthalidone": 50,
            "spironolactone": 100, "furosemide": 80, "aspirin": 650, "clopidogrel": 150, "febuxostat": 120,
            "allopurinol": 300, "pantoprazole": 40, "pregabalin": 300, "tamsulosin": 0.4, "finasteride": 5,
            ("thyroxine", "mcg"): 300, ("mecobalamin", "mcg"): 1500, ("methylcobalamin", "mcg"): 1500}
TABLETS = ("tablet", "capsule")


def check_strengths(drugs: list[dict]) -> int:
    """Strengths in the DDA list that cannot be right, found two ways (returns how many rows were changed):
    1. a lost decimal point: e.g. glimepiride '10 mg' from one maker where most makers list 1 mg, and the
       maker's whole range is ten times the usual one. The strength is divided by ten and the DDA value kept
       in strength_note.
    2. above the largest tablet made (MAX_UNIT): divided by ten when that strength is made, otherwise left out;
       the DDA value is kept in the note either way.
    A combination's single DDA number belongs to no fixed part (Glycomet-GP lists 0.5 mg), so it is not shown."""
    from collections import defaultdict

    def parts(d):
        m = re.fullmatch(r"([\d.]+) (mg|mcg)", d["strength"])
        if not m or "+" in d["generic"] or d["system"] != "allopathic" or not d["form"].startswith(TABLETS):
            return None
        try:
            return d["_g"], d["form"].split(",")[0], m.group(2), float(m.group(1))
        except ValueError:
            return None

    makers: dict = defaultdict(set)
    for d in drugs:
        p = parts(d)
        if p:
            makers[p].add(d["maker"].lower())
    changed = 0
    for d in drugs:
        p = parts(d)
        if not p:
            continue
        g, form, unit, v = p
        lower = makers.get((g, form, unit, round(v / 10, 4)), set())
        if v >= 10 and len(lower) >= 3 and len(lower) >= 2 * len(makers[p]):
            d["strength_note"] = f"DDA list says {d['strength']}; most makers list {v / 10:g} {unit}"
            v = v / 10
            d["strength"] = f"{v:g} {unit}"
            changed += 1
        base = "+" not in d["generic"] and _base(d["generic"])
        top = base and (MAX_UNIT.get((base, unit)) or (MAX_UNIT.get(base) if unit == "mg" else None))
        if top and v > top and v / 10 <= top and makers.get((g, form, unit, round(v / 10, 4))):
            d["strength_note"] = f"DDA list says {d['strength']}, more than the largest tablet made; {v / 10:g} {unit} is made"
            v = v / 10
            d["strength"] = f"{v:g} {unit}"
            changed += 1
        elif top and v > top:
            d["strength_note"] = f"DDA list says {d['strength']}, more than the largest tablet made ({top:g} {unit})"
            d["strength"] = ""
            changed += 1
    for d in drugs:  # a combination has one number in the DDA list and it belongs to no fixed part: left out
        if "+" in d["generic"] and d["strength"]:
            d["strength"] = ""
    return changed


def _k(x: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (x or "").lower())


SALTS = re.compile(r"\b(anhydrous|hydrochloride|hcl|hydrobromide|sodium|potassium|calcium|magnesium|maleate|besylate|besilate|"
                   r"mesylate|mesilate|succinate|tartrate|fumarate|dihydrate|monohydrate|trihydrate|hemihydrate|sulphate|"
                   r"sulfate|phosphate|acetate|citrate|bitartrate|propionate|dipropionate|furoate|bromide|chloride|"
                   r"usp|bp|ip|ph\.? ?eur)\b", re.I)


def _base(generic: str) -> str:
    """'anhydrous thyroxine sodium' -> 'thyroxine'; 'metformin hydrochloride' -> 'metformin'"""
    g = re.sub(r"\((?:in )?(?:sustained|prolonged|extended|modified)[- ]release(?: form)?\)", " ", generic or "", flags=re.I)
    return re.sub(r"\s+", " ", SALTS.sub(" ", g)).strip() or (generic or "")


def drug_info(name: str, generic: str = "") -> dict:
    """Class and intent for a medicine, from the common list (by name, then by generic)."""
    by_name = {_k(m["as written"]): m for m in medicines()}
    by_gen = {_k(_base(m["generic"])): m for m in medicines() if m["generic"]}
    words = (name or "").split()
    m = by_name.get(_k(name)) or (by_name.get(_k(words[0])) if words else None) or by_gen.get(_k(_base(generic)))
    if not m and generic:  # combination: use the first part's class only if every part is known
        parts = [by_gen.get(_k(_base(g))) for g in re.split(r"\s*\+\s*", generic)]
        if parts and all(parts):
            return {"generic": generic, "class": " + ".join(p["class"] for p in parts),
                    "intent": " + ".join(dict.fromkeys(p["intent"] for p in parts)), "atc": ""}
    if not m:
        return {"generic": generic, "class": "", "intent": "", "atc": ""}
    return {"generic": m["generic"] or generic, "class": m["class"], "intent": m["intent"], "atc": m["atc"]}


def default_route(form: str) -> str:
    f = (form or "").lower()
    if any(w in f for w in ("tablet", "capsule", "syrup", "suspension", "oral", "powder", "granule", "churna", "vati", "arishta", "asava")):
        return "By mouth"
    if any(w in f for w in ("cream", "ointment", "gel", "lotion", "oil")):
        return "On the skin"
    if "inhal" in f or "aerosol" in f:
        return "Inhaled"
    return ""


_GENERICS: list[dict] | None = None


def _generic_products() -> list[dict]:
    """One row per generic + strength + form (Bahmni-style 'Metformin 500 mg (Tablet)'), from the DDA register."""
    global _GENERICS
    if _GENERICS is None:
        from collections import Counter

        count: Counter = Counter()
        first: dict = {}
        for d in _DRUGS or []:
            # a generic product needs a strength with a unit, and at least two registered brands (filters typing errors)
            # combinations are left out: the DDA list gives only one part's strength for them
            if not d["generic"] or "+" in d["generic"] or d["system"] != "allopathic" or not re.fullmatch(r"[\d.+]+ \D.*", d["strength"]):
                continue
            strength = re.sub(r"(\.\d*?)0+\b", r"\1", d["strength"]).replace(". ", " ")
            form = d["form"].split(",")[0].strip()
            k = (d["generic"], strength, form)
            count[k] += 1
            first.setdefault(k, d)
        _GENERICS = []
        for (gen, strength, form), n in count.items():
            if n >= 2:
                d = first[(gen, strength, form)]
                _GENERICS.append({"brand": gen.title(), "generic": gen, "strength": strength, "form": form,
                                  "system": "generic", "maker": "", "_k": d["_g"], "_g": d["_g"]})
        _GENERICS.sort(key=lambda g: (g["_k"], _num(g["strength"]), g["form"]))
    return _GENERICS


def _num(strength: str) -> float:
    m = re.match(r"[\d.]+", strength or "")
    try:
        return float(m.group(0)) if m else 0.0
    except ValueError:
        return 0.0


def _rank(k: str, *keys: str) -> int | None:
    """0 = starts with what was typed, 1 = contains it, None = no match"""
    if any(x.startswith(k) for x in keys):
        return 0
    if len(k) >= 3 and any(k in x for x in keys):
        return 1
    return None


def find_drugs(q: str, limit: int = 30) -> list[dict]:
    """The medicine box: the common list first, then generic + strength + form, then brands with their generic.
    Within each group, names that start with the typed letters come before names that only contain them."""
    k = _k(q)
    if len(k) < 2:
        return []
    common, generics, brands = [], [], []
    for m in medicines():
        r = _rank(k, _k(m["as written"]), _k(m["generic"]))
        if r is not None:
            name = m["as written"].title() if m["as written"] != m["generic"] else m["generic"]
            common.append((r, {"brand": name, "generic": m["generic"], "strength": "", "form": "", "system": "common list",
                               "class": m["class"], "intent": m["intent"], "maker": "", "route": ""}))
    for g in _generic_products():
        r = _rank(k, g["_k"])
        if r is not None:
            generics.append((r, g))
    seen = set()
    for d in _DRUGS or []:
        r = _rank(k, d["_k"])  # brands are found by their own name; their generic shows in the line
        if r is not None and d["_k"] + d["strength"] not in seen:
            seen.add(d["_k"] + d["strength"])
            brands.append((r, d))

    def pack(items, n):
        items.sort(key=lambda x: x[0])
        out = []
        for _, d in items[:n]:
            info = d if d.get("system") == "common list" else drug_info("" if d.get("system") == "generic" else d["brand"], d["generic"])
            out.append({**{x: d.get(x, "") for x in ("brand", "generic", "strength", "form", "system", "maker", "strength_note")},
                        "class": info.get("class", ""), "intent": info.get("intent", ""),
                        "route": d.get("route") or default_route(d.get("form", ""))})
        return out

    a = pack(common, 6)
    b = pack(generics, 15)
    c = pack(brands, limit - len(a) - len(b))
    return a + b + c


# ---------------------------------------------------------------- Nepal places
@functools.lru_cache(maxsize=1)
def places() -> list[dict]:
    """753 local levels: province, district, municipality (English + Nepali) and number of wards."""
    return _read("places.csv")


@functools.lru_cache(maxsize=1)
def places_tree() -> list[dict]:
    """Compact nested list for the address dropdowns: [{p, pn, d: [{d, dn, m: [[name, name_ne, wards], ...]}]}]."""
    out: dict[str, dict] = {}
    for r in places():
        p = out.setdefault(r["province"], {"p": r["province"], "pn": r["province_ne"], "d": {}})
        d = p["d"].setdefault(r["district"], {"d": r["district"], "dn": r["district_ne"], "m": []})
        d["m"].append([r["municipality"], r["municipality_ne"], int(r["wards"] or 0)])
    return [dict(p, d=list(p["d"].values())) for p in out.values()]


def place_ne(level: str, name: str) -> str:
    """Nepali name of a district or municipality, or '' if not in the list."""
    key = {"district": ("district", "district_ne"), "municipality": ("municipality", "municipality_ne")}[level]
    for r in places():
        if r[key[0]].lower() == str(name).lower():
            return r[key[1]]
    return ""


_PLACE_WORDS: set[str] | None = None


def _place_words() -> set[str]:
    global _PLACE_WORDS
    if _PLACE_WORDS is None:
        # districts and provinces are not toles; municipality names are kept because many toles share them
        # (Kalimati, Patan ... are also municipalities elsewhere in Nepal)
        _PLACE_WORDS = {r["district"].lower() for r in places()} | {r["province"].lower() for r in places()}
        _PLACE_WORDS |= {"nepal", "ktm", "kathmandu", "lalitpur", "bhaktapur"}
    return _PLACE_WORDS


def tole_suggestions(addresses, typed_toles) -> list[tuple[str, int]]:
    """Toles already used in this clinic's records, most used first.
    addresses: free-text addresses (e.g. typed in "Address (other)"); typed_toles: toles chosen in the address part."""
    from collections import Counter

    c: Counter = Counter()
    words = _place_words()
    for a in addresses:
        for part in re.split(r"[,/;]|-\s*\d+", a or ""):
            t = re.sub(r"\s+", " ", re.sub(r"\d+", "", part)).strip(" .-")
            if 2 < len(t) <= 40 and t.lower() not in words and not re.search(r"@|\bward\b|municipality|metropolitan|city\b", t, re.I):
                c[t.title()] += 1
    for t in typed_toles:
        if t:
            c[str(t).strip()] += 1
    return c.most_common()
