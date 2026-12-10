"""B6 records selected terms through the same checklist path as other visit questions."""

from copy import deepcopy

import pytest

from register import builder, entries
from test_production_builder import clinic  # noqa: F401


def library_package():
    return next(t["package"] for t in builder.templates() if t["label_en"] == "Symptoms by body region")


def test_symptom_picker_keeps_regions_in_form_versions_and_exports(clinic):
    package = library_package()
    original = package["form"]["sections"][0]["concepts"][0]
    assert len(original["regions"]) == 10
    assert len(original["answers"]) == 53
    assert all(part["name_ne"] and all(a["name_ne"] for a in part["answers"]) for part in original["regions"])
    assert not original.get("icd10")
    imported = builder.import_form(clinic, package, "Test Owner")
    name = imported["definition"]["name"]
    published = builder.publish(clinic, name, imported["revision"], "Test Owner")
    export = builder.export_form(clinic, name)
    question = export["form"]["sections"][0]["concepts"][0]
    assert question["regions"] == original["regions"]
    new = entries.save(clinic, {"form": "first_visit", "entered_by": "Test Doctor", "values": {"name": "Sample person"}})
    visit = {"form": name, "form_version": published["version"], "patient_key": new["patient_key"], "entered_by": "Test Doctor"}
    wrong = entries.save(clinic, {**visit, "values": {question["id"]: ["Unlisted value"]}})
    assert "choose listed options" in wrong["errors"][0]
    chosen = ["Headache", "Cough"]
    saved = entries.save(clinic, {**visit, "values": {question["id"]: chosen}})
    assert not saved.get("errors"), saved
    later = deepcopy(export["form"])
    later["sections"][0]["concepts"][0]["regions"].pop(0)
    draft = builder.save_draft(clinic, later, 0, "Test Owner")
    builder.publish(clinic, name, draft["revision"], "Test Owner")
    historical = next(e for e in entries.encounters_for(clinic, new["patient_key"]) if e["id"] == saved["encounter_id"])
    assert historical["values"][question["id"]] == chosen
    assert historical["form_schema"]["sections"][0]["concepts"][0]["regions"] == original["regions"]


def test_region_choices_are_derived_and_can_be_shared_across_regions():
    form = deepcopy(library_package()["form"])
    question = form["sections"][0]["concepts"][0]
    question["answers"] = ["Unexpected option"]
    question["regions"][1]["answers"].append(deepcopy(question["regions"][0]["answers"][0]))
    normalized = builder.normalize(form)["sections"][0]["concepts"][0]
    assert normalized["answers"].count("Headache") == 1
    assert "Unexpected option" not in normalized["answers"]
    question["regions"][1]["name_en"] = question["regions"][0]["name_en"].upper()
    with pytest.raises(ValueError, match="different English name"):
        builder.normalize(form)
