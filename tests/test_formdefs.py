"""The Forms screen: the superadmin changes forms, sections and questions; every change is a kept version."""
import json
import os
import sys
import threading
import urllib.error
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import build_clinic  # noqa: E402
from register import db, entries, formdefs, importer, search, server  # noqa: E402
from register import dictionary as dic  # noqa: E402

ME = {"saved_by": "Dr Test"}


@pytest.fixture()
def clinic(tmp_path):
    info = build_clinic(str(tmp_path), xls=False)
    dbp = str(tmp_path / "register.db")
    importer.run(dbp, info["patients_dir"], info["labs_dir"], progress=lambda m: None)
    con = db.connect(dbp)
    formdefs.load(con)
    yield con
    dic.set_overlay({})  # the overlay is per program; the next test starts from the CSV files
    formdefs._TOKENS.clear()
    formdefs._FAILS.update(n=0, until=0.0)


def test_pin_setup_login_and_lockout(clinic):
    assert not formdefs.has_pin(clinic)
    assert formdefs.setup_pin(clinic, "12")["errors"]                       # too short
    tok = formdefs.setup_pin(clinic, "246810")["token"]
    assert formdefs.check(tok)
    assert formdefs.setup_pin(clinic, "135790")["errors"]                   # only once
    stored = clinic.execute("SELECT v FROM meta WHERE k='admin_pin'").fetchone()[0]
    assert "246810" not in stored and stored.startswith("pbkdf2$")
    for _ in range(5):
        assert formdefs.login(clinic, "000000")["errors"] == ["wrong PIN"]
    assert "too many" in formdefs.login(clinic, "246810")["errors"][0]      # five wrong PINs wait five minutes
    formdefs._FAILS.update(n=0, until=0.0)
    assert formdefs.login(clinic, "246810")["token"]
    formdefs.logout(tok)
    assert not formdefs.check(tok)
    formdefs.reset_pin(clinic)
    assert not formdefs.has_pin(clinic)


def test_edit_wording_and_choices_keeps_old_answers_valid(clinic):
    assert dic.concepts()["smoking"]["datatype"] == "Coded"
    old = list(dic.concepts()["smoking"]["answers"])
    res = formdefs.save_concept(clinic, "smoking", {**ME, "name_en": "Smoking or tobacco", "name_ne": "धुम्रपान वा सुर्ती",
                                                    "answers": old[1:] + ["Chews tobacco"]})
    assert res["version"] == 1, res
    c = dic.concepts()["smoking"]
    assert c["name_en"] == "Smoking or tobacco" and "Chews tobacco" in c["answers"]
    assert c["answers_old"] == [old[0]]
    assert dic.validate("smoking", old[0]) == (old[0], None)               # a visit that used the old choice still saves
    assert dic.validate("smoking", "Chews tobacco")[1] is None
    assert formdefs.save_concept(clinic, "smoking", {**ME, "name_en": "x", "datatype": "Text"})["errors"]
    assert formdefs.save_concept(clinic, "fp_A1", {**ME, "name_en": "x"})["errors"]   # Four Pillars stays as Abhilekh's
    # every version is kept and an older one can be put back
    formdefs.save_concept(clinic, "smoking", {**ME, "name_en": "Smoking", "answers": old})
    assert [h["version"] for h in formdefs.history(clinic, "concept", "smoking")] == [2, 1]
    formdefs.restore(clinic, {**ME, "kind": "concept", "key": "smoking", "version": 1})
    assert dic.concepts()["smoking"]["name_en"] == "Smoking or tobacco"


def test_new_form_section_and_question_used_in_a_visit(clinic):
    sec = formdefs.new_section(clinic, {**ME, "label_en": "Knee pain", "label_ne": "घुँडा दुखाइ"})
    q1 = formdefs.new_concept(clinic, {**ME, "set": sec["key"], "type": "Number", "name_en": "Pain today (0 to 10)",
                                       "name_ne": "आजको दुखाइ (० देखि १०)", "absolute_low": 0, "absolute_high": 10})
    q2 = formdefs.new_concept(clinic, {**ME, "set": sec["key"], "type": "Choice", "name_en": "Which knee",
                                       "answers": ["Left", "Right", "Both"]})
    assert not q1.get("errors") and not q2.get("errors"), (q1, q2)
    assert formdefs.new_concept(clinic, {**ME, "set": "medicines", "type": "Text", "name_en": "x"})["errors"]
    assert formdefs.new_concept(clinic, {**ME, "set": sec["key"], "type": "Choice", "name_en": "x", "answers": ["one"]})["errors"]
    f = formdefs.new_form(clinic, {**ME, "label_en": "Knee clinic", "kind": "visit"})
    res = formdefs.save_form(clinic, f["name"], {**ME, "label_en": "Knee clinic", "label_ne": "घुँडा क्लिनिक", "kind": "visit",
                                                 "items": ["vitals", sec["key"], "doctor_note"]})
    assert res["version"] == 2, res
    form = dic.form(f["name"])
    assert [s["set"] for s in form["sections"]] == ["vitals", sec["key"], "doctor_note"]
    assert form["sections"][1]["en"] == "Knee pain" and [c["id"] for c in form["sections"][1]["concepts"]] == [q1["id"], q2["id"]]
    # the order inside a section can change
    formdefs.save_section(clinic, sec["key"], {**ME, "label_en": "Knee pain", "order": [q2["id"], q1["id"]]})
    assert [c["id"] for c in dic.form(f["name"])["sections"][1]["concepts"]] == [q2["id"], q1["id"]]
    assert f["name"] in [x["name"] for x in formdefs.forms_list()]
    # a visit on the new form: checked, saved with the form's version, and searchable
    key = clinic.execute("SELECT key FROM patients LIMIT 1").fetchone()[0]
    bad = entries.save(clinic, {"form": f["name"], "date": "2026-12-05", "entered_by": "Dr Test", "patient_key": key,
                                "values": {q1["id"]: "14"}})
    assert "typing mistake" in bad["errors"][0]
    ok = entries.save(clinic, {"form": f["name"], "date": "2026-12-05", "entered_by": "Dr Test", "patient_key": key,
                               "values": {q1["id"]: "6", q2["id"]: "Left"}})
    assert not ok.get("errors"), ok
    assert clinic.execute("SELECT form_version FROM encounters WHERE id=?", (ok["encounter_id"],)).fetchone()[0] == 2
    assert search.search(clinic, "which knee left")
    # a form that starts a new patient must ask who they are
    assert formdefs.save_form(clinic, f["name"], {**ME, "label_en": "Knee clinic", "kind": "first", "items": ["vitals"]})["errors"]
    assert formdefs.save_form(clinic, "first_visit", {**ME, "label_en": "First", "kind": "visit", "items": ["identity"]})["errors"]


def test_retired_question_and_removed_section_keep_old_visits(clinic):
    key = clinic.execute("SELECT key FROM patients LIMIT 1").fetchone()[0]
    saved = entries.save(clinic, {"form": "follow_up", "date": "2026-12-01", "entered_by": "Dr Test", "patient_key": key,
                                  "values": {"sleep_hours": "6", "life_event": "moved house"}})
    assert not saved.get("errors"), saved
    info = dic.form_info("follow_up")
    items = [k for k in info["items"] if k != "life_event"]
    assert formdefs.save_form(clinic, "follow_up", {**ME, "label_en": "Follow-up visit", "kind": "visit", "items": items})["version"] == 1
    assert "life_event" not in [s["set"] for s in dic.form("follow_up")["sections"]]
    # editing the old visit without the removed question keeps its answer
    entries.save(clinic, {"form": "follow_up", "date": "2026-12-01", "entered_by": "Dr Test", "values": {"sleep_hours": "7"}},
                 encounter_id=saved["encounter_id"])
    vals = entries.encounters_for(clinic, key)[0]["values"]
    assert vals["life_event"] == "moved house" and vals["sleep_hours"] in ("7", "7.0")
    # shown on the edit screen and cleared there: then it is voided like any other answer
    entries.save(clinic, {"form": "follow_up", "date": "2026-12-01", "entered_by": "Dr Test", "values": {"sleep_hours": "7"},
                          "shown": ["life_event"]}, encounter_id=saved["encounter_id"])
    assert "life_event" not in entries.encounters_for(clinic, key)[0]["values"]
    # the follow-up can go back to forms.csv
    formdefs.restore(clinic, {**ME, "kind": "form", "key": "follow_up", "version": 0})
    assert "life_event" in [s["set"] for s in dic.form("follow_up")["sections"]]
    r = formdefs.save_concept(clinic, "sleep_hours", {**ME, "name_en": "Hours of sleep", "retired": True})
    assert dic.concepts()["sleep_hours"]["retired"] and r["version"] == 1


def test_overlay_survives_a_restart(clinic):
    formdefs.save_concept(clinic, "referred_by", {**ME, "name_en": "Who sent them", "name_ne": "कसले पठाउनुभयो"})
    dic.set_overlay({})
    assert dic.concepts()["referred_by"]["name_en"] != "Who sent them"
    formdefs.load(clinic)
    assert dic.concepts()["referred_by"]["name_en"] == "Who sent them"


def test_admin_api_needs_the_pin(clinic):
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(clinic, threading.Lock()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(path, body=None, token=None):
        h = {"Content-Type": "application/json", "Origin": base}
        if token:
            h["X-Admin-Token"] = token
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        assert call("/api/admin/status")[1] == {"has_pin": False, "signed_in": False}
        assert call("/api/admin/forms")[0] == 401
        assert call("/api/admin/concept/smoking", {**ME, "name_en": "x"})[0] == 401
        tok = call("/api/admin/setup", {"pin": "246810"})[1]["token"]
        st, forms = call("/api/admin/forms", token=tok)
        assert st == 200 and [f["name"] for f in forms] == ["first_visit", "follow_up"]
        st, detail = call("/api/admin/form/follow_up", token=tok)
        assert st == 200 and detail["sections"][0]["key"] == "vitals"
        assert any(s["key"] == "four_pillars" and s["locked"] for s in detail["sections"])
        st, res = call("/api/admin/concept/smoking", {**ME, "name_en": "Smoking", "answers": ["Never", "Past", "Now"]}, token=tok)
        assert st == 200 and res["version"] == 1
        assert call("/api/concepts")[1]["smoking"]["answers"] == ["Never", "Past", "Now"]
        assert [f["name"] for f in call("/api/forms")[1]] == ["first_visit", "follow_up"]
    finally:
        srv.shutdown()


def test_four_pillars_wording_and_lists_are_the_clinics_to_change(clinic):
    from register import pillars

    key = clinic.execute("SELECT key FROM patients LIMIT 1").fetchone()[0]
    a1 = pillars.bank()["questions"][0]
    first = a1["bands"]["circumstances"]["choices"][0]["en"]
    saved = entries.save(clinic, {"form": "follow_up", "date": "2026-12-01", "entered_by": "Dr Test", "patient_key": key,
                                  "values": {"fp_A1": "2", "fp_A1_follow": first}})
    assert not saved.get("errors"), saved
    new_choices = [{"en": "Whatever was in the kitchen", "ne": "भान्सामा जे थियो"}] + a1["bands"]["circumstances"]["choices"][1:]
    res = formdefs.save_bank(clinic, {**ME, "questions": [{"id": "A1", "title": {"en": "Deciding what to eat", "ne": "के खाने निर्णय"},
                                                          "bands": {"circumstances": {"choices": new_choices}}}]})
    assert res["version"] == 1, res
    b = pillars.bank()
    assert b["questions"][0]["title"]["en"] == "Deciding what to eat"
    assert b["questions"][0]["bands"]["circumstances"]["choices_old"] == [first]
    assert b["questions"][1] == pillars.base_bank()["questions"][1]           # questions not sent stay as they were
    assert dic.concepts()["fp_A1"]["name_en"] == "A1 Deciding what to eat"
    # the old visit, which picked the reworded choice, still saves; the new choice works on a new visit
    again = entries.save(clinic, {"form": "follow_up", "date": "2026-12-01", "entered_by": "Dr Test",
                                  "values": {"fp_A1": "2", "fp_A1_follow": first}}, encounter_id=saved["encounter_id"])
    assert not again.get("errors"), again
    assert not pillars.check({"fp_A1": "1", "fp_A1_follow": "Whatever was in the kitchen"})
    assert formdefs.save_bank(clinic, {**ME, "questions": [{"id": "A1", "bands": {"circumstances": {"choices": [{"en": "only one"}]}}}]})["errors"]
    formdefs.restore(clinic, {**ME, "kind": "bank", "key": "four_pillars", "version": 0})
    assert pillars.bank()["questions"][0]["title"] == pillars.base_bank()["questions"][0]["title"]
    assert dic.concepts()["fp_A1"]["name_en"] == "A1 Choosing what to eat"
