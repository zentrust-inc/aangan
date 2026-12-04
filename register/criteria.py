"""Criteria For Health Restoration: the right-hand table of the clinic's Excel sheet, worked out by the app for
every visit (old and new) from that visit's own values, with the sheet's own "Ideal" column beside it.

The sheet's formulas are followed, with two exceptions where the sheet is wrong or out of date:
  * VAI: the sheet's brackets and HDL unit are off; the published formula (Amato 2010) is used.
  * eGFR: CKD-EPI 2021 (no race term), the equation in use now, instead of the 2009 one.
BAI is the sheet's version, which uses waist (the published BAI needs hip, which is not measured).
No colours, labels or grades are added: values and the Ideal column only.
"""
from __future__ import annotations

import math
from datetime import date

# (code, label, ideal as in the sheet)
ROWS = [
    ("homa_ir", "HOMA-IR (insulin resistance)", "<1"),
    ("bmi", "BMI (kg/m²)", "<25"),
    ("bp", "Blood pressure", "<120/80"),
    ("max_hr", "Maximum heart rate (exercise)", ""),
    ("target_hr", "Target heart rate (exercise)", ""),
    ("tg_hdl", "TG/HDL ratio", "<2"),
    ("tyg", "Triglyceride glucose index (TyG)", "<4.49"),
    ("aip", "Atherogenic index of plasma", "<0.1"),
    ("bai", "Body adiposity index (waist-based, as in the sheet)", "M 10–22 · F 22–34"),
    ("vai", "Visceral adiposity index (VAI)", "<2"),
    ("lap", "Lipid accumulation product (LAP)", "<30"),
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
CARRY = ("height",)  # height is often written only once; carried on to later visits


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
    put("tyg", lambda: math.log(tg * glu) / 2 if tg and glu else None)
    put("aip", lambda: math.log10((tg / 88.57) / (hdl / 38.67)) if tg and hdl else None)
    put("bai", lambda: waist / (ht / 100) ** 1.5 - 18 if waist and ht else None)
    if waist and bmi and tg and hdl and (male or female):
        tgm, hdlm = tg / 88.57, hdl / 38.67
        put("vai", lambda: (waist / (39.68 + 1.88 * bmi)) * (tgm / 1.03) * (1.31 / hdlm) if male else
            (waist / (36.58 + 1.89 * bmi)) * (tgm / 0.81) * (1.52 / hdlm))
    if waist and tg and (male or female):
        put("lap", lambda: (waist - (65 if male else 58)) * (tg / 88.57))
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
    """labs: the patient page's rows [{code, values: {date: v}}] -> criteria rows with the same dates."""
    by = {r["code"]: r["values"] for r in labs}
    if not sex:
        sexes = [v for v in (by.get("sex") or {}).values() if v]
        sex = sexes[-1] if sexes else None
    sex = (sex or "").strip().upper()[:1] or None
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
            rows.append({"code": code, "name": label, "ideal": ideal, "values": vals})
    return rows
