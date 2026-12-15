"""R4c: the discharge summary of the Public Health Service Regulations 2077, Schedule 6 (Rule 8), as a library form.
Every field the schedule lists is a question, in the schedule's order; the patient's details print from the register."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from register import builder, db, entries, formdefs  # noqa: E402

pytestmark = pytest.mark.directive("PHS Regulations 2077, Schedule 6")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEDULE_6 = [  # the schedule's own field labels, in its order (patient details come from the register)
    "Hospital ward", "Unit", "IP number / hospital registration number", "Treating consultant's name",
    "Date of admission", "Time of admission", "Date of discharge", "Time of discharge",
    "Provisional diagnosis at the time of admission", "Final diagnosis at the time of discharge",
    "ICD-10 code(s) for the final diagnosis", "ICD-11 code(s) for the final diagnosis",
    "Summary of presenting illness", "Significant past medical and surgical history", "Significant clinical findings",
    "Summary of key investigations with major results", "Summary of treatment", "Speciality consultations, if any",
    "Blood transfusion, if any", "Adverse reactions of medicines and transfusion", "Condition / outcome at discharge",
    "Further treatment and advice", "Follow up", "Discharge summary prepared by (doctor's name)",
    "Preparing doctor's NMC number", "Consultant's NMC number"]
OUTCOMES = ["Cured", "Improved", "Referred out", "Discharge on request", "Absconded", "Left against medical advice", "Died"]


def package():
    with open(os.path.join(ROOT, "forms/library/discharge_summary.aangan.form.v1.json"), encoding="utf-8") as f:
        return json.load(f)


def test_every_schedule_6_field_is_asked_in_its_order_with_nepali():
    form = package()["form"]
    questions = [q for s in form["sections"] for q in s["concepts"]]
    assert [q["name_en"] for q in questions] == SCHEDULE_6
    assert all(q["name_ne"] for q in questions) and all(s["ne"] for s in form["sections"])
    outcome = next(q for q in questions if q["id"] == "q_ds_outcome")
    assert outcome["answers"] == OUTCOMES and set(outcome["answers_ne"]) == set(OUTCOMES)
    assert form["metadata"]["licence"] == "CC BY 4.0" and "Schedule 6" in form["metadata"]["description"]


def published(con):
    owner = {"id": None, "display_name": "SAMPLE Owner", "role": "owner"}
    draft = builder.import_form(con, package(), "SAMPLE Owner")["definition"]
    version = builder.publish(con, draft["name"], 1, owner)["version"]
    return draft["name"], version


def test_a_clinic_imports_it_and_records_a_discharge(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    try:
        name, version = published(con)
        first = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": "SAMPLE Doctor",
                                   "values": {"name": "SAMPLE Asha Gurung"}})
        missing = entries.save(con, {"form": name, "date": "2026-12-15", "entered_by": "SAMPLE Doctor",
                                     "form_version": version, "patient_key": first["patient_key"], "values": {}})
        assert missing["errors"]  # the schedule's essentials are required
        res = entries.save(con, {"form": name, "date": "2026-12-15", "entered_by": "SAMPLE Doctor", "form_version": version,
                                 "patient_key": first["patient_key"], "values": {
                                     "q_ds_admitted_on": "2026-12-10", "q_ds_discharged_on": "2026-12-15",
                                     "q_ds_final": "SAMPLE final diagnosis", "q_ds_outcome": "Improved",
                                     "q_ds_prepared_by": "SAMPLE Doctor", "q_ds_prepared_nmc": "NMC 00000"}})
        assert not res.get("errors"), res
        con.commit()
        saved = {r["concept"]: r["value"] for r in con.execute(
            "SELECT concept, value FROM entries WHERE encounter_id=? AND voided=0", (res["encounter_id"],))}
        assert saved["q_ds_outcome"] == "Improved" and saved["q_ds_prepared_nmc"] == "NMC 00000"
    finally:
        con.close()
        formdefs.load(db.connect(":memory:"))
