"""Read the historical Aangan criteria table from the recorded values for each visit.

These calculations preserve how older Aangan installations displayed the imported Excel data:
  * TyG: the published index, ln(TG × glucose ÷ 2) in mg/dL, ideal below 8.5 (the sheet used ln(TG × glucose) ÷ 2
    with an ideal below 4.49, a scale other doctors would not recognise).
  * eGFR: CKD-EPI 2021 (no race term), the equation in use now, instead of the 2009 one.
  * BAI, VAI, LAP and AIP are no longer worked out: they repeat what waist, BMI, TG and HDL already show.

Bold: the sheet prints a value in bold when it is past a second, looser limit (its conditional formatting),
not when it misses the Ideal. Those limits are kept here as BOLD (and MEASURED_LIMITS for the measured tests).
Waist, HDL and uric acid limits follow the patient's sex. Nothing else is added: no colours, labels or grades.
"""
from __future__ import annotations

import math
import re
from datetime import date

# (code, label, ideal as in the sheet)
ROWS = [
    ("homa_ir", "HOMA-IR (insulin resistance)", "<1"),
    ("bmi", "BMI (kg/m²)", "<25"),
    ("bp", "Blood pressure", "<120/80"),
    ("max_hr", "Maximum heart rate (exercise)", ""),
    ("target_hr", "Target heart rate (exercise)", ""),
    ("tg_hdl", "TG/HDL ratio", "<2"),
    ("tyg", "Triglyceride glucose index (TyG)", "<8.5"),
    ("fli", "Fatty liver index (FLI)", "<30"),
    ("uric_acid", "Uric acid (mg/dL)", "<5"),
    ("whtr", "Waist/height ratio", "<0.5"),
    ("hscrp", "hsCRP (mg/L)", "<1"),
    ("alt_ast", "ALT/AST ratio", "near 1"),
    ("alt", "ALT (SGPT) (U/L)", "<25"),
    ("ast", "AST (SGOT) (U/L)", "<25"),
    ("ggt", "GGT (U/L)", "<25"),
    ("hba1c", "HbA1c (%)", "<6.5"),
    ("egfr", "eGFR (CKD-EPI 2021)", ">60"),
    ("eag", "Estimated average glucose (mg/dL)", "<140"),
    ("upcr", "Urine protein/creatinine ratio", "<0.2"),
]

# A value is printed bold when it passes this limit. ">x" above, "<x" below, "a–b" outside the range.
# A dict gives the limit by sex (F / M).
BOLD = {
    "homa_ir": ">2", "bmi": ">23", "tg_hdl": ">2.5", "tyg": ">8.8", "fli": ">35",
    "uric_acid": {"F": ">6", "M": ">7"}, "whtr": ">0.55", "hscrp": ">1.5", "alt_ast": ">1.2",
    "alt": ">45", "ast": ">45", "ggt": ">45", "hba1c": ">7", "egfr": "<60", "eag": ">157", "upcr": ">0.5",
}

# The measured tests on the printed sheet: code -> (ideal, bold limit), as in the sheet.
MEASURED_LIMITS = {
    "waist": ("", {"F": ">80", "M": ">90"}),
    "sbp": ("<120", "90–140"), "dbp": ("<80", "60–90"), "pulse": ("", "40–100"),
    "insulin": ("", ">5"), "glucose": ("", ">125"), "hba1c": ("<6.5", ">7"),
    "tg": ("", ">200"), "hdl": ("", {"F": "<50", "M": "<40"}), "hscrp": ("<1", ">1.5"),
    "uric_acid": ("<5", {"F": ">6", "M": ">7"}), "creatinine": ("", ">1.4"),
    "alt": ("<25", ">45"), "ast": ("<25", ">45"), "ggt": ("<25", ">45"), "tsh": ("", "0.35–5.5"),
}

CARRY = ("height",)  # height is often written only once; carried on to later visits


def norm_sex(sex: str | None) -> str | None:
    s = (sex or "").strip().upper()[:1]
    return s if s in ("F", "M") else None


def rule_for(spec, sex: str | None) -> str:
    """The bold limit as text for this patient ('' when there is none, or when it depends on an unknown sex)."""
    if isinstance(spec, dict):
        return spec.get(norm_sex(sex) or "", "")
    return spec or ""


def is_bold(value, rule: str) -> bool:
    if not rule or not isinstance(value, (int, float)):
        return False
    m = re.fullmatch(r"([<>])\s*([\d.]+)", rule)
    if m:
        lim = float(m.group(2))
        return value > lim if m.group(1) == ">" else value < lim
    m = re.fullmatch(r"([\d.]+)\s*[–-]\s*([\d.]+)", rule)
    if m:
        return value < float(m.group(1)) or value > float(m.group(2))
    return False


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def one_visit(v: dict, sex: str | None) -> dict:
    """v: {code: number} for one visit (age, height cm, weight kg, waist cm, sbp, dbp, insulin, glucose mg/dL,
    tg, hdl mg/dL, uric_acid, creatinine mg/dL, alt, ast, ggt, hba1c, hscrp, urine_protein, urine_creatinine)."""
    g = {k: _f(x) for k, x in v.items()}
    age, ht, wt, waist = g.get("age"), g.get("height"), g.get("weight"), g.get("waist")
    glu, ins, tg, hdl = g.get("glucose"), g.get("insulin"), g.get("tg"), g.get("hdl")
    male, female = sex == "M", sex == "F"
    out: dict[str, object] = {}

    def put(k, fn):
        try:
            x = fn()
        except (TypeError, ValueError, ZeroDivisionError, OverflowError):
            return
        if x is not None:
            out[k] = round(x, 2) if isinstance(x, float) else x

    bmi = wt / (ht / 100) ** 2 if wt and ht else None
    put("homa_ir", lambda: glu * ins / 405 if glu and ins else None)
    put("bmi", lambda: bmi)
    put("bp", lambda: f"{g['sbp']:g}/{g['dbp']:g}" if g.get("sbp") and g.get("dbp") else None)
    put("max_hr", lambda: 220 - age if age else None)
    put("target_hr", lambda: f"{(220 - age) * 0.5:g}–{math.trunc((220 - age) * 0.85)}" if age else None)
    put("tg_hdl", lambda: tg / hdl if tg and hdl else None)
    put("tyg", lambda: math.log(tg * glu / 2) if tg and glu else None)
    if tg and bmi and g.get("ggt") and waist:
        def fli():
            y = 0.953 * math.log(tg) + 0.139 * bmi + 0.718 * math.log(g["ggt"]) + 0.053 * waist - 15.745
            return math.exp(y) / (1 + math.exp(y)) * 100
        put("fli", fli)
    for k in ("uric_acid", "hscrp", "alt", "ast", "ggt", "hba1c"):
        if g.get(k) is not None:
            out[k] = g[k]
    put("whtr", lambda: waist / ht if waist and ht else None)
    put("alt_ast", lambda: g["alt"] / g["ast"] if g.get("alt") and g.get("ast") else None)
    cr = g.get("creatinine")
    if cr and age and (male or female):
        k, a = (0.9, -0.302) if male else (0.7, -0.241)
        put("egfr", lambda: 142 * min(cr / k, 1) ** a * max(cr / k, 1) ** -1.200 * 0.9938 ** age * (1 if male else 1.012))
    put("eag", lambda: 28.7 * g["hba1c"] - 46.7 if g.get("hba1c") else None)
    put("upcr", lambda: g["urine_protein"] / g["urine_creatinine"] if g.get("urine_protein") and g.get("urine_creatinine") else None)
    return out


def table(labs: list[dict], dates: list[str], sex: str | None) -> list[dict]:
    """labs: the patient page's rows [{code, values: {date: v}}] -> criteria rows with the same dates.
    Each row also carries its bold limit for this patient and the dates whose value passes it."""
    by = {r["code"]: r["values"] for r in labs}
    if not sex:
        sexes = [v for v in (by.get("sex") or {}).values() if v]
        sex = sexes[-1] if sexes else None
    sex = norm_sex(sex)
    per_date, carried = {}, {}
    for d in dates:
        v = {code: vals[d] for code, vals in by.items() if d in vals}
        for k in CARRY:
            if k in v:
                carried[k] = v[k]
            elif k in carried:
                v[k] = carried[k]
        if v.get("age") is not None:
            carried["age"] = (float(v["age"]), d)
        elif "age" in carried:  # e.g. a lab report between visits: last age written plus the time since
            a, ad = carried["age"]
            v["age"] = int(a + (date.fromisoformat(d) - date.fromisoformat(ad)).days / 365.25)
        per_date[d] = one_visit(v, sex)
    rows = []
    for code, label, ideal in ROWS:
        vals = {d: per_date[d][code] for d in dates if code in per_date[d]}
        if vals:
            rule = rule_for(BOLD.get(code), sex)
            rows.append({"code": code, "name": label, "ideal": ideal, "bold_if": rule, "values": vals,
                         "bold": [d for d, x in vals.items() if is_bold(x, rule)]})
    return rows
