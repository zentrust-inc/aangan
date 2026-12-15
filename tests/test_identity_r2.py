"""R2: the patient's IDs and who pays, as Nepal's EMR directive 2081 §18 asks. Made-up people only."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from fixtures import WHO  # noqa: E402
from register import accounts, db, entries, formdefs, search, server  # noqa: E402
from register import dictionary as dic  # noqa: E402

IDS = ["Health insurance card", "Citizenship certificate", "Voter ID card", "Driving licence", "Senior citizen card"]


def _clinic(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    return con


def test_the_questions_and_where_they_sit(tmp_path):
    con = _clinic(tmp_path)
    cs = dic.concepts()
    assert cs["health_id"]["datatype"] == "Text" and cs["health_id"]["set"] == "id_documents"
    assert list(cs["id_document_type"]["answers"]) == IDS
    assert list(cs["payer"]["answers"]) == ["Self", "Health insurance", "Social Security Fund", "Other"]
    assert dic.form_info("first_visit")["items"][:3] == ["identity", "id_documents", "payment"]
    assert dic.form_info("follow_up")["items"][0] == "payment"
    assert dic.section_label("id_documents") == ("ID documents", "परिचयपत्र")
    con.close()


def test_the_front_desk_may_record_ids_and_who_pays(tmp_path):
    con = _clinic(tmp_path)
    allowed = accounts.staff_fields(dic.build_form("first_visit", dic.form_info("first_visit")["items"]), "first_visit")
    assert {"national_id", "health_id", "id_document_type", "id_document_number", "payer", "name", "weight"} <= allowed
    assert "assessment" not in allowed
    con.close()


def test_health_id_and_id_number_find_the_patient(tmp_path):
    con = _clinic(tmp_path)
    res = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": WHO, "values": {
        "name": "SAMPLE Asha Gurung", "health_id": "HID-0000-7731", "id_document_type": "Citizenship certificate",
        "id_document_number": "27-01-00-99999", "payer": "Health insurance"}})
    assert not res.get("errors"), res
    con.commit()
    for q in ("HID-0000-7731", "27-01-00-99999"):
        found = search.search(con, q)
        assert found and found[0]["name"] == "SAMPLE Asha Gurung", (q, found)
    pid = con.execute("SELECT id FROM patients WHERE key=?", (res["patient_key"],)).fetchone()[0]
    page = server.patient(con, pid)
    assert page["clinic_id"] and "clinic_qr" not in page            # the synced copy carries no QR images
    assert server._clinic_qr(page["clinic_id"]).startswith("<svg")
    con.close()


def test_none_of_it_is_required(tmp_path):
    """A clinic without IDs or payment details can still register and record visits."""
    con = _clinic(tmp_path)
    res = entries.save(con, {"form": "first_visit", "date": "2026-11-01", "entered_by": WHO,
                             "values": {"name": "SAMPLE No IDs"}})
    assert not res.get("errors"), res
    r = entries.save(con, {"form": "follow_up", "date": "2026-11-02", "entered_by": WHO,
                           "patient_key": res["patient_key"], "values": {"weight": 60}})
    assert not r.get("errors"), r
    con.close()


# ---------------------------------------------------------------- the National ID number (NIN)
# Nepal's Health Insurance Board asks for the NIN to enrol, renew or use health insurance from 16 Dec 2026 (age 16+).

DESK = {"id": None, "display_name": "SAMPLE Front desk"}


def _register(con, name, nin=None, **more):
    values = {"name": name, **more}
    if nin is not None:
        values["national_id"] = nin
    res = entries.save(con, {"form": "first_visit", "date": "2026-12-14", "entered_by": WHO, "values": values}, actor=DESK)
    con.commit()
    return res


@pytest.mark.directive("18")
def test_national_id_is_its_own_first_question(tmp_path):
    con = _clinic(tmp_path)
    form = dic.build_form("first_visit", dic.form_info("first_visit")["items"])
    ids = next(s for s in form["sections"] if s["set"] == "id_documents")
    assert [c["id"] for c in ids["concepts"]][:2] == ["national_id", "health_id"]
    assert "National identity card" not in dic.concepts()["id_document_type"]["answers"]  # no second place for it
    con.close()


@pytest.mark.directive("18")
@pytest.mark.parametrize("typed", ["1234567890", "123-456-7890", " 123 456 7890 ", "१२३४५६७८९०"])
def test_national_id_is_kept_as_its_ten_digits(typed):
    assert dic.validate("national_id", typed) == ("1234567890", None)


@pytest.mark.directive("18")
@pytest.mark.parametrize("typed", ["12345", "12345678901", "ABC1234567", "1234567890X"])
def test_a_national_id_that_is_not_ten_digits_is_refused_in_plain_words(typed, tmp_path):
    value, err = dic.validate("national_id", typed)
    assert value is None and "10 digits" in err
    con = _clinic(tmp_path)
    assert _register(con, "SAMPLE Typo", typed)["errors"]
    con.close()


@pytest.mark.directive("18")
def test_national_id_finds_the_patient(tmp_path):
    con = _clinic(tmp_path)
    _register(con, "SAMPLE Asha Gurung", "123-456-7890")
    for q in ("1234567890", "123 456 7890", "123-456-7890"):
        found = search.search(con, q)
        assert found and found[0]["name"] == "SAMPLE Asha Gurung", (q, found)
    con.close()


@pytest.mark.directive("46(11)")
@pytest.mark.directive("18")
def test_the_same_national_id_on_a_second_patient_is_flagged_and_audited(tmp_path):
    con = _clinic(tmp_path)
    first = _register(con, "SAMPLE Asha Gurung", "1234567890")
    assert "same_national_id" not in first
    second = _register(con, "SAMPLE Asha Gurung Tamang", "123-456-7890")
    assert not second.get("errors")                              # saved: the front desk may be right
    assert [p["patient_id"] for p in second["same_national_id"]] == [first["patient_id"]]
    audit = con.execute("SELECT detail FROM clinic_audit WHERE action='patient.same_national_id'").fetchall()
    assert len(audit) == 1
    # the check the form makes before saving, and its own patient never counts
    assert [p["patient_id"] for p in entries.national_id_owners(con, "1234567890")] == \
        sorted([first["patient_id"], second["patient_id"]])
    assert entries.national_id_owners(con, "1234567890", except_key=first["patient_key"])[0]["patient_id"] == \
        second["patient_id"]
    assert entries.national_id_owners(con, "9999999999") == []
    assert entries.national_id_owners(con, "not a nin") == []
    con.close()


@pytest.mark.directive("18")
def test_a_corrected_national_id_frees_the_old_one(tmp_path):
    con = _clinic(tmp_path)
    first = _register(con, "SAMPLE Asha Gurung", "1234567890")
    r = entries.save(con, {"form": "follow_up", "date": "2026-12-15", "entered_by": WHO,
                           "patient_key": first["patient_key"], "values": {"weight": 61}}, )
    assert not r.get("errors")
    eid = first["encounter_id"]
    r = entries.save(con, {"form": "first_visit", "date": "2026-12-14", "entered_by": WHO,
                           "values": {"name": "SAMPLE Asha Gurung", "national_id": "1234567891"}}, encounter_id=eid)
    assert not r.get("errors"), r
    con.commit()
    assert entries.national_id_owners(con, "1234567890") == []
    assert len(entries.national_id_owners(con, "1234567891")) == 1
    con.close()
