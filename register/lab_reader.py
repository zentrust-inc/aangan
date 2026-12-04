"""Read test values out of lab report PDFs that have a text layer.

Two layouts are common in the clinic's reports:
  A  "Test Name  Result  Status  Unit  Bio. Ref. Range":  a test-name line, maybe a "Method: ..." line,
     then "12.3 N mg/dl 4 - 6" (value, the lab's own flag, unit, printed range), or all on one line.
  B  "Test  Method  Result  Flag  Units  Reference" (no "Test Name" header):  the text comes out of the PDF
     with each test's value, unit and printed range BEFORE its name and method lines:
     "5.2 / mg/dl / Male: 3.4 - 7.0 / Female: 2.4 - 5.7 / URIC ACID / Uricase / ...".  Reading forward
     there would take the next test's value, so layout B is read backward from the name.
Only a value that sits right under (or beside) its test name is taken; anything else is left unread
rather than guessed. The lab's printed flag and range are kept as printed, never computed.
"""
from __future__ import annotations

import re

# code -> pattern for the test-name line (the whole line, apart from a value that may follow on it)
TESTS = [
    ("hba1c", r"(hba1c|hb ?a1c|glycosylated ha?emoglobin|glycated ha?emoglobin)( result)?( \(hplc\))?"),
    ("glucose", r"(fasting blood glucose|glucose[ -]+fasting|fasting (blood|plasma) sugar|fbs|glucose \(fasting\))"),
    ("glucose_pp", r"(post ?prandial blood glucose|glucose[ -]+(pp|post ?prandial)|ppbs|blood sugar pp)"),
    ("tg", r"(triglycerides?( - serum)?|tg ?\(triglycerides\))"),
    ("hdl", r"(hdl[ -]?cholest[eo]?r[eo]?l|hdl[ -]c|hdl)"),
    ("ldl", r"(ldl[ -]?cholest[eo]?r[eo]?l|ldl[ -]c|ldl)( \(calculated\)| \(direct\))?"),
    ("total_cholesterol", r"(total cholest[eo]?r[eo]?l|cholest[eo]?r[eo]?l,? total|serum cholest[eo]?r[eo]?l|cholest[eo]?r[eo]?l)"),
    ("creatinine", r"(serum )?creatinine( - ?serum|, serum)?"),
    ("uric_acid", r"(serum )?uric acid"),
    ("ast", r"(sgot( \(ast\))?|ast( \(sgot\))?|aspartate aminotransferase)"),
    ("alt", r"(sgpt( \(alt\))?|alt( \(sgpt\))?|alanine aminotransferase)"),
    ("ggt", r"(ggt|gamma[ -]?gt|gamma glutamyl ?transferase)"),
    ("hscrp", r"(hs[ -]?crp|high sensitiv(e|ity) c[ -]reactive protein)"),
    ("insulin", r"(insulin( fasting)?(, serum)?|fasting insulin)"),
    ("tsh", r"(tsh|thyroid stimulating hormone)( \(?(3rd|4th) gen(eration)?\)?| ultra ?sensitive)?"),
    ("ft3", r"(ft3|free t3)"),
    ("ft4", r"(ft4|free t4)"),
    ("urine_creatinine", r"(urine creatinine|creatinine,? urine)"),
    ("urine_protein", r"(urine protein|protein,? urine|protein)"),
    ("urine_albumin", r"(urine (micro)?albumin|micro ?albumin)"),
    ("haemoglobin", r"(ha?emoglobin|hb)"),
    ("vitamin_d", r"(vitamin d|25[ -]?oh vitamin d|vit\.? d)"),
    ("vitamin_b12", r"(vitamin b12|vit\.? b12)"),
]
_RX = [(code, re.compile(r"^\s*" + p + r"\s*[:\-]?\s*(?P<rest>.*)$", re.I)) for code, p in TESTS]
NUM = r"(?P<v>\d+(?:\.\d+)?)"
VALUE_LINE = re.compile(r"^\s*" + NUM + r"\s*(?P<flag>\b[HLN]\b|\*)?\s*(?P<unit>%|mg/dl|mg/l|u/l|iu/l|µiu/ml|uiu/ml|miu/l|"
                        r"µiu/l|pg/ml|ng/dl|ng/ml|g/dl|mmol/l|µmol/l|umol/l|mg/mmol|mg/g)?\s*(?P<range>.*)$", re.I)
METHOD = re.compile(r"^\s*(method\b|hplc|ifcc|clia|calculated|calculation|spectrophotometric|jaffe|kinetic|enzymatic|"
                    r"direct|chod|gpo|uricase|bichromatic|end ?point|hexokinase|nephelomet|ry$|glupa|immuno|sarcosine|"
                    r"\(?chemilum|pyrogallol|uv kinetic|god|gop|trinder|colorimetric|peroxidase|turbidimetr|sample type|\(path\))", re.I)
UNIT_ONLY = re.compile(r"^\s*(%|mg/dl|mg/l|u/l|iu/l|µiu/ml|uiu/ml|miu/l|pg/ml|ng/dl|ng/ml|g/dl)\s*$", re.I)
LIMITS = {"hba1c": (3, 20), "glucose": (20, 900), "glucose_pp": (20, 900), "tg": (10, 5000), "hdl": (5, 150),
          "ldl": (5, 400), "total_cholesterol": (50, 600), "creatinine": (0.1, 20), "uric_acid": (0.5, 20),
          "ast": (1, 3000), "alt": (1, 3000), "ggt": (1, 3000), "hscrp": (0.01, 300), "insulin": (0.1, 500),
          "tsh": (0.001, 200), "ft3": (0.5, 30), "ft4": (0.1, 10), "urine_creatinine": (1, 1000),
          "urine_protein": (0, 2000), "urine_albumin": (0, 5000), "haemoglobin": (2, 25), "vitamin_d": (1, 200),
          "vitamin_b12": (50, 3000)}
# what the patient pages store; a value printed in another unit is converted only when the factor is exact
STORED_UNIT = {"glucose": "mg/dl", "glucose_pp": "mg/dl", "tg": "mg/dl", "hdl": "mg/dl", "ldl": "mg/dl",
               "total_cholesterol": "mg/dl", "creatinine": "mg/dl", "uric_acid": "mg/dl", "urine_creatinine": "mg/dl",
               "urine_protein": "mg/dl"}
CONVERT = {("glucose", "mmol/l"): 18.0, ("glucose_pp", "mmol/l"): 18.0, ("tg", "mmol/l"): 88.57,
           ("hdl", "mmol/l"): 38.67, ("ldl", "mmol/l"): 38.67, ("total_cholesterol", "mmol/l"): 38.67,
           ("creatinine", "µmol/l"): 1 / 88.4, ("creatinine", "umol/l"): 1 / 88.4, ("uric_acid", "µmol/l"): 1 / 59.48}
# units each test may be printed in (after conversion); a value printed with any other unit belongs to
# some other test (a column read out of order) and is left unread
_MG = {"mg/dl"}
ALLOWED_UNITS = {"hba1c": {"%"}, "glucose": _MG, "glucose_pp": _MG, "tg": _MG, "hdl": _MG, "ldl": _MG,
                 "total_cholesterol": _MG, "creatinine": _MG, "uric_acid": _MG, "urine_creatinine": _MG,
                 "urine_protein": _MG | {"mg/l"}, "ast": {"u/l", "iu/l"}, "alt": {"u/l", "iu/l"},
                 "ggt": {"u/l", "iu/l"}, "hscrp": {"mg/l"}, "insulin": {"µiu/ml", "uiu/ml", "miu/l", "µiu/l"},
                 "tsh": {"µiu/ml", "uiu/ml", "miu/l", "µiu/l"}, "ft3": {"pg/ml"}, "ft4": {"ng/dl"},
                 "urine_albumin": {"mg/l", "mg/g", "mg/mmol"}, "haemoglobin": {"g/dl"}, "vitamin_d": {"ng/ml"},
                 "vitamin_b12": {"pg/ml"}}


PRETTY = {"mg/dl": "mg/dL", "mg/l": "mg/L", "u/l": "U/L", "iu/l": "IU/L", "µiu/ml": "µIU/mL", "uiu/ml": "µIU/mL",
          "miu/l": "mIU/L", "µiu/l": "µIU/L", "pg/ml": "pg/mL", "ng/dl": "ng/dL", "ng/ml": "ng/mL", "g/dl": "g/dL",
          "mg/g": "mg/g", "mg/mmol": "mg/mmol"}


def unit_ok(code: str, unit: str) -> bool:
    return not unit or unit in ALLOWED_UNITS.get(code, {unit})


SKIP_LINE = re.compile(r"test name|bio\. ?ref|reference range|^\s*(test|result|flag|units|method)\s*$|degree of glucose control|"
                       r"interpretation|ratio|estimated|mean plasma|average", re.I)


def _match_test(line: str):
    if len(line) > 80 or SKIP_LINE.search(line):
        return None, None
    for code, rx in _RX:
        m = rx.match(line)
        if m:
            rest = m.group("rest").strip()
            if rest and not re.match(r"^\d", rest):  # more words after the name: some other line (a sentence, a header)
                continue
            return code, rest
    return None, None


def _value(code: str, line: str):
    m = VALUE_LINE.match(line)
    if not m:
        return None
    v = float(m.group("v"))
    unit = (m.group("unit") or "").lower()
    if (code, unit) in CONVERT:
        v = round(v * CONVERT[(code, unit)], 2)
        unit = STORED_UNIT[code]
    if not unit_ok(code, unit):
        return None
    lo, hi = LIMITS.get(code, (0, 1e9))
    if not lo <= v <= hi:
        return None
    flag = (m.group("flag") or "").upper().strip("*") or ""
    rng = re.sub(r"\s+", " ", m.group("range") or "").strip()
    if re.search(r"[a-z]{4,}", rng, re.I) and not re.search(r"see below", rng, re.I):
        rng = ""  # words after the value are not a printed range
    return {"value": v, "unit": PRETTY.get(unit, unit), "flag": flag, "range": "" if rng.lower() == "see below" else rng}


PURE_VALUE = re.compile(r"^\s*" + NUM + r"\s*(?P<flag>\b[HL]\b)?\s*$", re.I)
RANGE_LINE = re.compile(r"^\s*((fe)?male|men|women|adult|child|upto|up to|normal|<|>|\d+(\.\d+)?\s*-\s*\d)", re.I)


def _value_before(code: str, lines: list[str], i: int):
    """Layout B: [value] [unit] [range line(s)] NAME."""
    j, rng = i - 1, []
    while j >= 0 and len(rng) < 3 and RANGE_LINE.match(lines[j]) and not UNIT_ONLY.match(lines[j]) \
            and not PURE_VALUE.match(lines[j]):
        rng.insert(0, lines[j].strip())
        j -= 1
    if j < 1 or not UNIT_ONLY.match(lines[j]):
        return None
    m = PURE_VALUE.match(lines[j - 1])
    if not m:
        return None
    got = _value(code, f"{m.group('v')} {m.group('flag') or ''} {lines[j].strip()}")
    if got:
        got["range"] = re.sub(r"\s+", " ", " ".join(rng))[:80]
    return got


def is_layout_b(text: str) -> bool:
    return not re.search(r"test ?name", text or "", re.I) and any(UNIT_ONLY.match(l) for l in (text or "").splitlines())


def read(text: str) -> dict[str, dict]:
    """-> {code: {value, unit, flag, range}} for the tests found, first occurrence of each."""
    text = (text or "").replace("\u03bc", "\u00b5")  # Greek mu and the micro sign look the same in print
    lines = [l for l in text.splitlines() if l.strip()]
    out: dict[str, dict] = {}
    backward = is_layout_b(text)
    for i, line in enumerate(lines):
        code, rest = _match_test(line)
        if not code or code in out:
            continue
        if backward and not rest:
            got = _value_before(code, lines, i)
            if got:
                out[code] = got
            if got or code != "hba1c":  # the HbA1c block reads forward in both layouts
                continue
        if rest:
            got = _value(code, rest)
            if got:
                out[code] = got
            continue
        for j in range(i + 1, min(i + 5, len(lines))):
            nxt = lines[j]
            if METHOD.match(nxt) or UNIT_ONLY.match(nxt):
                continue
            if _match_test(nxt)[0]:
                break  # the next test starts before a value: leave this one unread
            got = _value(code, nxt)
            if got:
                if not got["unit"] and j + 1 < len(lines) and UNIT_ONLY.match(lines[j + 1]):
                    unit = lines[j + 1].strip().lower()
                    if not unit_ok(code, unit):
                        break
                    got["unit"] = PRETTY.get(unit, unit)
                out[code] = got
            break
    return out


COLLECTED = re.compile(r"(sample )?collect(ed|ion)( on| date)?\s*:?", re.I)
_DATES = [
    (re.compile(r"\b(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})\b"), ("y", "m", "d")),
    (re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](20\d\d)\b"), ("d", "m", "y")),
    (re.compile(r"\b(\d{1,2})[-/ ]([A-Za-z]{3})[a-z]*[-/ ,]+(20\d\d)\b"), ("d", "b", "y")),
]


def _date_in(s: str):
    import datetime as dt
    for rx, order in _DATES:
        for m in rx.finditer(s):
            parts = dict(zip(order, m.groups()))
            try:
                month = dt.datetime.strptime(parts["b"][:3].title(), "%b").month if "b" in parts else int(parts["m"])
                d = dt.date(int(parts["y"]), month, int(parts["d"]))
            except ValueError:
                continue
            if 2000 <= d.year <= dt.date.today().year + 1:
                return d.isoformat()
    return None


def sample_date(text: str):
    """The date the sample was collected, else the first date printed on the report."""
    head = (text or "")[:4000]
    for line in head.splitlines():
        if COLLECTED.search(line):
            d = _date_in(line[COLLECTED.search(line).end():])
            if d:
                return d
    return _date_in(head)
