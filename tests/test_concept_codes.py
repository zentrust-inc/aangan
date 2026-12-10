import csv
from copy import deepcopy

import pytest

from register import accounts, builder, entries, reports
from register import dictionary as dic
from test_production_builder import clinic  # noqa: F401


def questions(form):
    return {q["id"]: q for section in form["sections"] for q in section["concepts"]}


def test_bundled_lab_and_vital_codes_and_health_problem_choices():
    bundled = {q["id"]: q for name in dic.form_names() for q in questions(dic.form(name)).values()
               if q["class"] in {"Vital", "Lab"}}
    rows = [r for name in ("labs.csv", "vitals.csv") for r in dic._read(name, dic.CODE_DIR)]
    assert len(rows) == len(bundled)
    assert {q["id"]: q["loinc"] for q in bundled.values()} == {r["code"]: r["loinc"] for r in rows}
    assert all(builder.LOINC.fullmatch(q["loinc"]) for q in bundled.values())
    assert all(not q.get("loinc") and not q.get("snomed") for q in dic._read("concepts.csv"))
    cond = dic.base_concepts()["condition"]
    mapped = dic._read("conditions.csv", dic.CODE_DIR)
    assert [r["answer"] for r in mapped] == cond["answers"]
    assert all(builder.ICD10.fullmatch(code) for code in cond["icd10"].values())
    assert cond["icd10"]["Type 2 diabetes"] == "E11"
    assert "Cancer (past or present)" not in cond["icd10"] and "Other" not in cond["icd10"]


@pytest.mark.parametrize(("field", "value", "message"), [
    ("loinc", "29463-70", "LOINC"),
    ("loinc", 1234, "LOINC"),
    ("icd10", {"Type 2 diabetes": "E11."}, "ICD-10"),
    ("icd10", {"Type 2 diabetes": "E11.123"}, "ICD-10"),
    ("icd10", "E11", "ICD-10"),
])
def test_format_checks_are_on_the_server(clinic, field, value, message):
    form = builder.workspace(clinic, "first_visit")["definition"]
    questions(form)["condition"][field] = value
    with pytest.raises(ValueError, match=message):
        builder.save_draft(clinic, form, 0, "Test Owner")


def test_publish_export_import_and_csv_keep_the_codes_each_visit_used(clinic):
    owner, _ = accounts.bootstrap(clinic, {"username": "owner", "display_name": "Test Owner", "pin": "425613"})
    form = deepcopy(builder.workspace(clinic, "first_visit")["definition"])
    cols = questions(form)
    cols["weight"]["loinc"] = "3141-9"
    cols["condition"]["icd10"]["Type 2 diabetes"] = "e11.9"

    def publish():
        draft = builder.save_draft(clinic, form, 0, owner)
        return builder.publish(clinic, form["name"], draft["revision"], owner)["version"]

    def visit(date, version=None, key=None):
        payload = {"form": "first_visit", "date": date, "patient_key": key, "form_version": version,
                   "values": {"name": "Fictional patient", "weight": "68"},
                   "rows": {"conditions": [{"condition": "Type 2 diabetes"}]}}
        saved = entries.save(clinic, payload, actor=owner)
        assert "errors" not in saved, saved
        return saved

    old = visit("2026-12-01")
    # A visit stored before B7 had no form snapshot. It remains readable with no assigned codes.
    clinic.execute("UPDATE encounters SET form_schema=NULL WHERE id=?", (old["encounter_id"],))
    clinic.commit()
    key = old["patient_key"]
    coded = visit("2026-12-02", publish(), key)
    exported = builder.export_form(clinic, "first_visit")
    imported = builder.import_form(clinic, exported, owner)["definition"]
    assert questions(imported)["weight"]["loinc"] == "3141-9"
    assert questions(imported)["condition"]["icd10"]["Type 2 diabetes"] == "E11.9"

    cols["weight"]["loinc"] = ""
    cols["condition"]["icd10"]["Type 2 diabetes"] = ""
    cleared = visit("2026-12-03", publish(), key)
    schemas = {e["id"]: e.get("form_schema") for e in entries.encounters_for(clinic, key)}
    assert not schemas[old["encounter_id"]]
    assert questions(schemas[coded["encounter_id"]])["weight"]["loinc"] == "3141-9"
    assert questions(schemas[coded["encounter_id"]])["condition"]["icd10"]["Type 2 diabetes"] == "E11.9"
    assert questions(schemas[cleared["encounter_id"]])["weight"]["loinc"] == ""
    assert "Type 2 diabetes" not in questions(schemas[cleared["encounter_id"]])["condition"]["icd10"]
    assert clinic.execute("SELECT COUNT(*) FROM clinic_audit WHERE action='form.published'").fetchone()[0] == 2

    request = reports.parse({"from": "2026-12-02", "to": "2026-12-03", "where": [{"q": "condition"}], "measure": "weight"})
    result = reports.run(clinic, request, limit=None, include_codes=True)
    rows = list(csv.DictReader(reports.csv_bytes(result).decode("utf-8-sig").splitlines()))
    row = rows[0]
    assert row["Other health problem is recorded · code"] == ""
    assert row["Weight (kg) · first code"] == "3141-9"
    assert row["Weight (kg) · latest code"] == ""
    request["from"] = "2026-12-01"
    request["to"] = "2026-12-02"
    earlier = reports.run(clinic, request, limit=None, include_codes=True)["patients"][0]
    assert earlier["shown"][0]["code"] == "E11.9"
    assert earlier["readings"][0] == ["2026-12-01", 68.0, ""]
