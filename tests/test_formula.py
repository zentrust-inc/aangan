"""Calculated-number formulas (phase A5): the engine, Python/JavaScript agreement, saving, import and a visit."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from register import builder, entries, formula
from test_production_builder import clinic, question  # noqa: F401  (pytest fixture)

ROOT = Path(__file__).resolve().parents[1]
BMI = "round({w} / ({h} / 100) ^ 2, 1)"
# Fatty liver index (Bedogni 2006), written as an owner would write it with exp().
FLI = ("exp(0.953 * ln({tg}) + 0.139 * {bmi} + 0.718 * ln({ggt}) + 0.053 * {waist} - 15.745) / "
       "(1 + exp(0.953 * ln({tg}) + 0.139 * {bmi} + 0.718 * ln({ggt}) + 0.053 * {waist} - 15.745)) * 100")
FLI_VALUES = {"tg": 180, "bmi": 27.4, "ggt": 42, "waist": 96}


def calc(text, **values):
    tree, _ = formula.parse(text)
    return formula.evaluate(tree, values)


def test_bmi_and_the_usual_rules_of_arithmetic():
    assert calc(BMI, w=70, h=175) == 22.9
    assert calc("{a} + {b} * 2", a=1, b=3) == 7
    assert calc("({a} + {b}) * 2", a=1, b=3) == 8
    assert calc("2 ^ 3 ^ 2 + 0 * {a}", a=1) == 512
    assert calc("-{a} ^ 2", a=3) == 9  # unary minus binds first: (-3)^2, as in spreadsheets
    assert calc("{a} − {b} × 2 ÷ 4", a=10, b=6) == 7
    assert calc("min({a}, {b}, 4) + max({a}, 0.5)", a=2, b=9) == 4
    assert calc("abs({a}) + sqrt(16) + ln(1)", a=-2) == 6
    assert calc("round({a})", a=2.5) == 3 and calc("round({a})", a=-2.5) == -3
    assert calc("round({a}, 2)", a=1.234) == 1.23
    assert calc("{a}\n + 1", a=1) == 2


def test_exp_works_out_the_fatty_liver_index_as_the_excel_view_does():
    from register import criteria
    assert calc("exp({a})", a=0) == 1 and calc("ln(exp({a}))", a=2.5) == pytest.approx(2.5)
    # the same patient in the earlier Excel view (height and weight that give BMI 27.4)
    old = criteria.one_visit({"tg": 180, "ggt": 42, "waist": 96, "height": 170, "weight": 27.4 * 1.7 ** 2}, "M")
    assert calc(FLI, **FLI_VALUES) == pytest.approx(old["fli"], abs=0.01)
    assert round(calc(FLI, **FLI_VALUES), 1) == 68.7  # worked by hand: y = 0.785, e^y / (1 + e^y) = 0.687


def test_blank_or_impossible_input_gives_a_blank_answer():
    assert calc("exp({a})", a=1000) is None  # too large to hold
    assert calc(BMI, w=70, h=None) is None
    assert calc("{a} / {b}", a=1, b=0) is None
    assert calc("ln({a})", a=0) is None
    assert calc("sqrt({a})", a=-1) is None
    assert calc("{a} ^ 0.5", a=-4) is None
    assert calc("{a} ^ 400", a=10) is None


@pytest.mark.parametrize("text, message", [
    ("", "Write a formula."),
    ("70 / 1.75", "at least one earlier number question"),
    ("{a} + ", "ends too early"),
    ("({a} + 1", "opened but not closed"),
    ("{a} + 1)", "closed but never opened"),
    ("{a} % 2", "“%” cannot be used"),
    ("log({a})", "“log” is not a formula word. Use round, min, max, ln, exp, sqrt or abs"),
    ("round({a}, {b})", "plain 0, 1, 2, 3 or 4"),
    ("round({a}, 1, 2)", "round takes a number"),
    ("ln({a}, 2)", "ln takes one number"),
    ("sqrt {a}", "Put brackets after sqrt"),
    ("{a} " + "+ 1 " * 200, "at most 300 characters"),
])
def test_mistakes_get_a_plain_message(text, message):
    with pytest.raises(formula.FormulaError, match=re.escape(message)):
        formula.parse(text)


CASES = [
    (BMI, {"w": 70, "h": 175}), (BMI, {"w": 63.4, "h": 158.2}), (BMI, {"w": 70, "h": None}),
    ("{a} / {b}", {"a": 1, "b": 0}), ("{a} / {b}", {"a": 10, "b": 3}), ("ln({a}) * 10", {"a": 7.3}),
    ("round({a}, 2)", {"a": 1.005}), ("round({a}, 2)", {"a": 2.675}), ("round(-{a})", {"a": 0.5}),
    ("2 ^ 3 ^ 2 * {a}", {"a": 1}), ("-{a} ^ 2", {"a": 3}), ("{a} ^ 0.5", {"a": -4}), ("{a} ^ 400", {"a": 10}),
    ("min({a}, {b}, 4) + max({a}, .5)", {"a": 2, "b": 9}), ("sqrt({a} * {b} / 3600)", {"a": 170, "b": 65}),
    ("141 * min({c} / 0.9, 1) ^ -0.411 * max({c} / 0.9, 1) ^ -1.209 * 0.993 ^ {y}", {"c": 1.4, "y": 52}),
    ("{a} − {b} × 2 ÷ 4", {"a": 10, "b": 6}), ("{a}\n+ 1", {"a": 1}),
    ("", {}), ("70 / 1.75", {}), ("({a} + 1", {"a": 1}), ("{a} + 1)", {"a": 1}), ("{a} % 2", {"a": 1}),
    ("log({a})", {"a": 1}), ("exp({a})", {"a": 1}), ("exp({a})", {"a": 1000}), (FLI, FLI_VALUES),
    ("round({a}, {b})", {"a": 1, "b": 1}), ("ln({a}, 2)", {"a": 1}), ("{a} +", {"a": 1}),
]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_screen_and_the_clinic_pc_give_the_same_answers():
    def python(text, values):
        try:
            tree, _ = formula.parse(text)
        except formula.FormulaError as error:
            return {"error": str(error)}
        value = formula.evaluate(tree, values)
        return {"value": None if value is None else formula.round_half_away(value, 3)}
    script = """
const vm = require("vm"), fs = require("fs");
const ctx = { el: () => null };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") +
  ";globalThis.api = { formulaParse, formulaEvaluate, roundHalfAway, FormulaError };", ctx);
const { formulaParse, formulaEvaluate, roundHalfAway, FormulaError } = ctx.api;
const out = JSON.parse(fs.readFileSync(0, "utf8")).map(([text, values]) => {
  try {
    const { tree } = formulaParse(text);
    const v = formulaEvaluate(tree, values);
    return { value: v == null ? null : roundHalfAway(v, 3) };
  } catch (e) { if (e instanceof FormulaError) return { error: e.message }; throw e; }
});
console.log(JSON.stringify(out));
"""
    done = subprocess.run(["node", "-e", script, str(ROOT / "register/static/visit-form.js")],
                          input=json.dumps(CASES), capture_output=True, encoding="utf-8", check=True)
    assert json.loads(done.stdout) == [python(text, values) for text, values in CASES]


def bmi_form(expression="round({q_w} / ({q_h} / 100) ^ 2, 1)"):
    form = builder.blank(label="BMI check")
    form["sections"] = [{"set": "s_body", "en": "Body", "concepts": [
        question("q_w", "Numeric", "Weight", units="kg"),
        question("q_h", "Numeric", "Height", units="cm"),
        question("q_bmi", "Calculated", "BMI", units="kg/m²",
                 calculation={"operation": "formula", "expression": expression, "fields": ["ignored"]}),
        question("q_note", "Text", "Note"),
    ]}]
    return form


def test_saving_checks_the_formula_against_earlier_number_questions(clinic):  # noqa: F811
    saved = builder.normalize(bmi_form())
    assert saved["sections"][0]["concepts"][2]["calculation"] == {
        "operation": "formula", "expression": "round({q_w} / ({q_h} / 100) ^ 2, 1)", "fields": ["q_w", "q_h"]}
    for wrong, message in (("{q_w} + {q_later}", "not an earlier number question"),
                           ("{q_w} + {q_note}", "not an earlier number question"),
                           ("{q_w} +", "ends too early")):
        form = bmi_form(wrong)
        form["sections"][0]["concepts"].append(question("q_later", "Numeric", "Later"))
        with pytest.raises(ValueError, match="BMI: .*" + re.escape(message)):
            builder.normalize(form)


def test_a_visit_saves_the_bmi_the_clinic_pc_works_out_and_import_keeps_the_formula(clinic):  # noqa: F811
    form = bmi_form()
    name = form["name"]
    v1 = builder.publish(clinic, name, builder.save_draft(clinic, form, 0, "Test owner")["revision"], "Test owner")
    person = entries.save(clinic, {"form": "first_visit", "date": "2026-11-01", "entered_by": "Test user",
                                   "values": {"name": "Fictional patient"}})
    payload = {"form": name, "form_version": v1["version"], "patient_key": person["patient_key"],
               "entered_by": "Test doctor", "date": "2026-12-10"}
    assert "errors" not in entries.save(clinic, {**payload, "values": {"q_w": "70", "q_h": "175", "q_bmi": "99"}})
    assert entries.encounters_for(clinic, person["patient_key"])[0]["values"]["q_bmi"] == "22.9"
    assert "errors" not in entries.save(clinic, {**payload, "date": "2026-12-11", "values": {"q_w": "70"}})
    assert "q_bmi" not in entries.encounters_for(clinic, person["patient_key"])[0]["values"]

    imported = builder.import_form(clinic, builder.export_form(clinic, name), "Test owner")["definition"]
    concepts = imported["sections"][0]["concepts"]
    calc_rule = concepts[2]["calculation"]
    ids = [q["id"] for q in concepts]
    assert calc_rule["fields"] == ids[:2]
    assert calc_rule["expression"] == "round({%s} / ({%s} / 100) ^ 2, 1)" % tuple(ids[:2])
