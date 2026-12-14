"""R2: the patient's IDs and who pays, as Nepal's EMR directive 2081 §18 asks. Made-up people only."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from fixtures import WHO  # noqa: E402
from register import accounts, db, entries, formdefs, search, server  # noqa: E402
from register import dictionary as dic  # noqa: E402

IDS = ["Health insurance card", "National identity card", "Citizenship certificate", "Voter ID card",
       "Driving licence", "Senior citizen card"]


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
    assert {"health_id", "id_document_type", "id_document_number", "payer", "name", "weight"} <= allowed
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

def test_adding_health_id_to_registration_keeps_clinic_number_and_follow_up(tmp_path):
    con = _clinic(tmp_path)
    registration = {"form": "first_visit", "date": "2026-12-01", "entered_by": WHO,
                    "values": {"name": "SAMPLE Asha Gurung", "id_document_type": "Citizenship certificate",
                               "id_document_number": "SAMPLE-OLD-ID"}}
    first = entries.save(con, registration)
    assert not first.get("errors"), first
    key, pid = first["patient_key"], first["patient_id"]
    clinic_id = server.patient(con, pid)["clinic_id"]
    later = entries.save(con, {"form": "follow_up", "date": "2026-12-02", "entered_by": WHO,
                              "patient_key": key, "values": {"weight": 60}})
    assert not later.get("errors"), later
    previous = next(e for e in entries.encounters_for(con, key) if e["date"] == "2026-12-02")

    registration["values"]["health_id"] = "SAMPLE-NEW-HID"
    corrected = entries.save(con, registration, encounter_id=first["encounter_id"])
    assert not corrected.get("errors"), corrected
    assert corrected == first
    assert server.patient(con, pid)["clinic_id"] == clinic_id
    assert search.search(con, "SAMPLE-NEW-HID")[0]["name"] == "SAMPLE Asha Gurung"
    visits = entries.encounters_for(con, key)
    assert len(visits) == 2
    assert next(e for e in visits if e["date"] == "2026-12-02") == previous
    con.close()
