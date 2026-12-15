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


@pytest.mark.directive("23")
@pytest.mark.directive("35")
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


@pytest.mark.directive("14")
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


def _publish_access(con, owner, name, access):
    form = builder._public_definition(name)
    form["access"] = access
    revision = builder.save_draft(con, form, 0, owner)["revision"]
    return builder.publish(con, name, revision, owner, "who fills it")


@pytest.mark.directive("14")
def test_each_form_says_which_roles_may_fill_it(clinic):
    """B3: the owner chooses per form whether doctors and staff may record with it; the owner always may."""
    con = clinic
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "425613"})
    staff = accounts.create(con, owner, {"username": "staff", "display_name": "Test Staff", "role": "staff", "pin": "105739"})
    doctor = accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "role": "doctor", "pin": "160285"})
    viewer = accounts.create(con, owner, {"username": "visitor", "display_name": "Test Viewer", "role": "read_only", "pin": "340184"})

    # before anything is set, the app behaves as it did: doctors fill every form, staff only Vitals and lab reports
    assert dictionary.form_info("follow_up")["access"] == {"doctor": True, "staff": False}
    assert dictionary.form_info("vitals_only")["access"] == {"doctor": True, "staff": True}
    assert dictionary.form("lab_report")["access"] == {"doctor": True, "staff": True}
    assert {f["name"]: f["access"] for f in formdefs.forms_list()}["first_visit"] == {"doctor": True, "staff": False}

    patient = saving.apply(con, "/api/encounter", {"form": "first_visit", "values": {"name": "Fictional patient"}}, None,
                           actor=doctor)["patient_key"]
    visit = {"form": "follow_up", "patient_key": patient, "values": {"chief_complaint": "Test"},
             "form_version": dictionary.form("follow_up")["version"]}
    assert saving.apply(con, "/api/encounter", visit, None, actor=staff)["errors"]

    # the owner gives Follow-up to staff and takes it from doctors
    _publish_access(con, owner, "follow_up", {"doctor": False, "staff": True})
    assert dictionary.form("follow_up")["access"] == {"doctor": False, "staff": True}
    visit["form_version"] = dictionary.form("follow_up")["version"]
    saved = saving.apply(con, "/api/encounter", visit, None, actor=staff)
    assert "encounter_id" in saved, saved
    assert saving.apply(con, "/api/encounter", visit, None, actor=doctor)["errors"]
    assert saving.apply(con, "/api/encounter", visit, None, actor=viewer)["errors"]
    assert "encounter_id" in saving.apply(con, "/api/encounter", visit, None, actor=owner)
    edit = {**visit, "values": {"chief_complaint": "Changed"},
            "correction": {"kind": "entry_mistake", "reason": "SAMPLE typo"}}  # directive 2081 §35
    assert saving.apply(con, f"/api/encounter/{saved['encounter_id']}", edit, None, actor=doctor)["errors"]
    # staff may ask for the correction on a form they may fill; it waits for the owner (R4)
    assert saving.apply(con, f"/api/encounter/{saved['encounter_id']}", edit, None, actor=staff)["pending_correction"]
    # signing is still a clinician's act, whoever filled the form
    assert entries.sign(con, saved["encounter_id"], staff)["errors"]
    assert entries.sign(con, saved["encounter_id"], doctor)["ok"]
    assert con.execute("SELECT COUNT(*) FROM clinic_audit WHERE action='form.published' AND record_key='follow_up'").fetchone()[0] == 1

    # a new-patient form: without Staff, staff register only (Who, address, vitals); with Staff, the whole form
    full = {"form": "first_visit", "values": {"name": "Second fictional patient", "chief_complaint": "Test"}}
    assert saving.apply(con, "/api/encounter", full, None, actor=staff)["errors"]
    assert "encounter_id" in saving.apply(con, "/api/encounter", {**full, "values": {"name": "Third"}}, None, actor=staff)
    _publish_access(con, owner, "first_visit", {"doctor": True, "staff": True})
    full["form_version"] = dictionary.form("first_visit")["version"]
    saved = saving.apply(con, "/api/encounter", full, None, actor=staff)
    assert "encounter_id" in saved, saved
    assert con.execute("SELECT value FROM entries WHERE encounter_id=? AND concept='chief_complaint'",
                       (saved["encounter_id"],)).fetchone()[0] == "Test"

    # the setting travels with export and import, and putting back the installed version restores the default
    assert builder.export_form(con, "follow_up")["form"]["access"] == {"doctor": False, "staff": True}
    imported = builder.import_form(con, builder.export_form(con, "follow_up"), owner)["definition"]
    assert imported["access"] == {"doctor": False, "staff": True}
    builder.restore(con, "follow_up", 0, owner)
    assert dictionary.form_info("follow_up")["access"] == {"doctor": True, "staff": False}
    builder.restore(con, "follow_up", 1, owner)
    assert dictionary.form_info("follow_up")["access"] == {"doctor": False, "staff": True}


def test_form_access_rejects_odd_values_and_survives_the_older_editor(clinic):
    form = builder.blank(label="Odd access")
    form["access"] = {"doctor": "yes", "staff": True, "read_only": True, "owner": False}
    assert builder.normalize(form)["access"] == {"doctor": True, "staff": True}
    form["access"] = None
    assert builder.normalize(form)["access"] == {"doctor": True, "staff": False}
    # the older Forms screen (usual or blank start) keeps whatever was set
    assert all("access" in f for f in formdefs.forms_list())


def test_choices_carry_nepali_a_limit_and_several_clearing_choices(clinic):
    """Choices can have Nepali wording; a checklist can allow at most N ticks and have more than one choice that clears
    the others. The saved answer is always the English choice."""
    c = clinic
    person = entries.save(c, {"form": "first_visit", "date": "2026-11-01", "entered_by": "Test user",
                              "values": {"name": "Fictional patient"}})
    form = builder.blank(label="Choice test")
    form["sections"] = [{"set": "s_choice", "en": "Choices", "concepts": [
        question("q_scale", "Coded", "How often?", answers=["1 Never", "2 Rarely"], answers_ne={"1 Never": "१ कहिल्यै", "Gone": "x"}),
        question("q_pick", "Multi", "What helped?", answers=["Tea", "Coffee", "Milk", "Not sure", "Skip"],
                 answers_ne={"Tea": "चिया"}, exclusive=["Not sure", "Skip"], max_choices=2),
    ]}]
    saved = builder.normalize(form)["sections"][0]["concepts"]
    assert saved[0]["answers_ne"] == {"1 Never": "१ कहिल्यै"}  # Nepali for a choice that is not listed is dropped
    assert saved[1]["exclusive"] == ["Not sure", "Skip"] and saved[1]["max_choices"] == 2
    for bad, match in ((dict(exclusive=["Juice"]), "clears the others"), (dict(max_choices=5), "between 1 and 4"),
                       (dict(max_choices="two"), "whole number")):
        broken = json.loads(json.dumps(form))
        broken["sections"][0]["concepts"][1].update(bad)
        with pytest.raises(ValueError, match=match):
            builder.normalize(broken)
    name = form["name"]
    v1 = builder.publish(c, name, builder.save_draft(c, form, 0, "Test owner")["revision"], "Test owner")
    payload = {"form": name, "form_version": v1["version"], "patient_key": person["patient_key"],
               "entered_by": "Test doctor", "date": "2026-12-01"}
    assert "at most 2" in entries.save(c, {**payload, "values": {"q_pick": ["Tea", "Coffee", "Milk"]}})["errors"][0]
    assert "exclusive" in entries.save(c, {**payload, "values": {"q_pick": ["Tea", "Skip"]}})["errors"][0]
    assert "exclusive" in entries.save(c, {**payload, "values": {"q_pick": ["Not sure", "Skip"]}})["errors"][0]
    assert "errors" not in entries.save(c, {**payload, "values": {"q_scale": "1 Never", "q_pick": ["Tea", "Coffee"]}})
    chart = entries.encounters_for(c, person["patient_key"])[0]
    assert chart["values"]["q_scale"] == "1 Never" and chart["values"]["q_pick"] == ["Tea", "Coffee"]
    # "Use existing" copies the Nepali, the limit and the clearing choices with the question
    reused = next(q for q in builder.catalog() if q["id"] == "q_pick")
    assert reused["answers_ne"] == {"Tea": "चिया"} and reused["max_choices"] == 2 and reused["exclusive"] == ["Not sure", "Skip"]
