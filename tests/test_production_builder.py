import json

import pytest

from register import accounts, builder, db, dictionary, entries, formdefs, outbox, saving


def question(code, datatype, label, **options):
    return {"id": code, "datatype": datatype, "name_en": label, **options}


@pytest.fixture
def clinic(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    try:
        yield con
    finally:
        con.close()
        with db.connect(":memory:") as empty:
            formdefs.load(empty)
        empty.close()


def form_definition():
    form = builder.blank(label="Test follow-up")
    rule = {"join": "ALL", "conditions": [{"field": "q_gate", "op": "is", "value": "Yes"}]}
    form["sections"] = [
        {"set": "s_test", "en": "Review", "concepts": [
            question("q_gate", "YesNo", "Record symptoms?", required=True),
            question("q_check", "Multi", "Symptoms", answers=["A", "B", "None"], none_choice="None", show_if=rule, required=True),
            question("q_a", "Numeric", "Input A"),
            question("q_b", "Numeric", "Input B"),
            question("q_total", "Calculated", "Total", calculation={"operation": "sum", "fields": ["q_a", "q_b"]}),
        ]},
        {"set": "s_repeated", "en": "Family", "repeating": True, "show_if": rule, "concepts": [
            question("q_relation", "Text", "Relationship", required=True),
        ]},
    ]
    return form


def test_drafts_publish_and_visits_keep_the_published_snapshot(clinic):
    c = clinic
    person = entries.save(c, {"form": "first_visit", "date": "2026-11-01", "entered_by": "Test user",
                              "values": {"name": "Fictional patient"}})
    form = form_definition()
    name = form["name"]
    draft = builder.save_draft(c, form, 0, "Test owner")
    assert dictionary.form(name) is None
    with pytest.raises(ValueError, match="another window"):
        builder.save_draft(c, form, 0, "Another window")
    v1 = builder.publish(c, name, draft["revision"], "Test owner")
    payload = {"form": name, "form_version": v1["version"], "patient_key": person["patient_key"],
               "entered_by": "Test doctor", "date": "2026-12-01"}
    assert "Record symptoms?" in entries.save(c, payload)["errors"][0]
    assert "exclusive" in entries.save(c, {**payload, "values": {"q_gate": "Yes", "q_check": ["B", "None"]}})["errors"][0]
    saved = entries.save(c, {**payload, "values": {"q_gate": "Yes", "q_check": ["A", "B"], "q_a": "5", "q_b": "6", "q_total": "999"},
                            "rows": {"s_repeated": [{"q_relation": "Parent"}, {"q_relation": "Sibling"}]}})
    assert "errors" not in saved
    edited = entries.save(c, {**payload, "values": {"q_gate": "No", "q_check": ["None"]}}, encounter_id=saved["encounter_id"])
    assert "errors" not in edited
    chart = entries.encounters_for(c, person["patient_key"])[0]
    assert chart["values"]["q_check"] == ["A", "B"]
    assert len(chart["rows"]["s_repeated"]) == 2
    assert "q_total" not in chart["values"]
    hidden = entries.save(c, {**payload, "date": "2026-12-02", "values": {"q_gate": "No", "q_check": ["A"], "q_a": "5", "q_b": "6"},
                             "rows": {"s_repeated": [{"q_relation": "Parent"}]}})
    assert "errors" not in hidden
    chart = entries.encounters_for(c, person["patient_key"])[0]
    assert chart["values"] == {"q_gate": "No", "q_a": "5.0", "q_b": "6.0", "q_total": "11.0"}
    assert chart["rows"] == {}
    form["sections"][0]["concepts"][1]["name_en"] = "Symptoms reviewed"
    draft2 = builder.save_draft(c, form, 0, "Test owner")
    assert dictionary.form(name)["sections"][0]["concepts"][1]["name_en"] == "Symptoms"
    builder.publish(c, name, draft2["revision"], "Test owner")
    assert "changed" in entries.save(c, {**payload, "values": {"q_gate": "No"}})["errors"][0]
    historical = entries.encounters_for(c, person["patient_key"])[0]
    assert historical["form_schema"]["sections"][0]["concepts"][1]["name_en"] == "Symptoms"
    assert builder.restore(c, name, 1, "Test owner") == {"name": name, "version": 3}


def test_form_export_import_and_conflicting_codes(clinic):
    form = form_definition()
    draft = builder.save_draft(clinic, form, 0, "Test owner")
    package = builder.export_form(clinic, form["name"], use_draft=True)
    assert package["format"] == "aangan.form.v1"
    assert "patient_key" not in json.dumps(package)
    imported = builder.import_form(clinic, package, "Test owner")["definition"]
    assert imported["name"] != form["name"] and imported["sections"] == draft["definition"]["sections"]
    builder.publish(clinic, form["name"], draft["revision"], "Test owner")
    package["form"]["sections"][0]["concepts"][0]["name_en"] = "Review gate"
    imported = builder.import_form(clinic, package, "Test owner")["definition"]
    changed = imported["sections"][0]["concepts"][0]["id"]
    assert changed != "q_gate"
    assert imported["sections"][0]["concepts"][1]["show_if"]["conditions"][0]["field"] == changed


def test_named_accounts_revoke_access_and_attribute_visits(clinic):
    con = clinic
    owner, token = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "425613"})
    assert accounts.session(con, token)["id"] == owner["id"]
    assert con.execute("SELECT token_hash FROM clinic_sessions").fetchone()[0] != token
    staff = accounts.create(con, owner, {"username": "staff", "display_name": "Test Staff", "role": "staff", "pin": "105739"})
    viewer = accounts.create(con, owner, {"username": "visitor", "display_name": "Test Viewer", "role": "read_only", "pin": "340184"})
    clinician = accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "role": "doctor", "pin": "160285"})
    payload = {"form": "first_visit", "entered_by": "Untrusted name", "values": {"name": "Fictional patient"}}
    assert saving.apply(con, "/api/encounter", payload, None, actor=viewer)["errors"]
    assert saving.apply(con, "/api/encounter", {**payload, "values": {"name": "Test", "chief_complaint": "Test"}},
                        None, actor=staff)["errors"]
    result = saving.apply(con, "/api/encounter", payload, None, actor=staff)
    visit_id = result["encounter_id"]
    assert entries.sign(con, visit_id, staff)["errors"]
    assert entries.sign(con, visit_id, clinician)["ok"]
    assert con.execute("SELECT entered_by,signed_by FROM encounters WHERE id=?", (visit_id,)).fetchone()[:] == ("Test Staff", "Test Doctor")
    assert con.execute("SELECT COUNT(*) FROM clinic_audit WHERE record_key=? AND action IN ('visit.created','visit.signed')",
                       (str(visit_id),)).fetchone()[0] == 2
    note = {"path": "/api/encounter", "body": payload}
    assert outbox.apply_note(con, note, None)["status"] == "held"
    _, staff_token = accounts.login(con, {"username": "staff", "pin": "105739"})
    accounts.update(con, owner, staff["id"], {"disabled": True})
    assert accounts.session(con, staff_token) is None
    with pytest.raises(ValueError, match="own account"):
        accounts.update(con, owner, owner["id"], {"disabled": True})


def test_import_with_a_name_in_use_is_marked_and_calculations_round(clinic):
    form = form_definition()
    builder.publish(clinic, form["name"], builder.save_draft(clinic, form, 0, "Test owner")["revision"], "Test owner")
    package = builder.export_form(clinic, form["name"])
    assert builder.import_form(clinic, package, "Test owner")["definition"]["label_en"] == "Test follow-up (imported)"
    package["form"]["label_en"] = "A name nobody uses"
    assert builder.import_form(clinic, package, "Test owner")["definition"]["label_en"] == "A name nobody uses"
    assert builder._calculate({"operation": "quotient", "fields": ["a", "b"]}, {"a": 10, "b": 3}) == 3.333
