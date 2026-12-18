"""Correcting the details of a patient whose record came from an import, and keeping many dated patient photos.

An imported patient's name, phones and address were written once by the import and could not be changed in Aangan.
Now they are corrected like any saved record (directive 2081, §35): with a kind and a reason, at once by the owner,
waiting for the owner when anyone else asks. The import's own tables are not changed; the old values stay in the
record. A patient photo is a picture kept as its own dated document, so a patient can have many. Made-up people only.
"""
import base64
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from fixtures import make_jpg  # noqa: E402
from register import accounts, corrections, db, documents, entries, fhir, formdefs, reports, saving, search, server  # noqa: E402

pytestmark = pytest.mark.directive("35")
NEW_NUMBER = {"kind": "patient_details", "reason": "SAMPLE new mobile number", "evidence": "SAMPLE told at the desk"}
TYPO = {"kind": "entry_mistake", "reason": "SAMPLE surname typed wrongly in the old register"}


@pytest.fixture
def clinic(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    doctor = accounts.create(con, owner, {"username": "doc", "display_name": "SAMPLE Doctor", "pin": "160285",
                                          "role": "doctor"})
    staff = accounts.create(con, owner, {"username": "staff", "display_name": "SAMPLE Staff", "pin": "105739",
                                         "role": "staff"})
    reader = accounts.create(con, owner, {"username": "reader", "display_name": "SAMPLE Reader", "pin": "250913",
                                          "role": "read_only"})
    key, pid = _imported_patient(con)
    yield {"con": con, "owner": owner, "doctor": doctor, "staff": staff, "reader": reader, "key": key, "pid": pid,
           "docs": str(tmp_path / "documents")}
    con.close()


def _imported_patient(con):
    """A patient as an import left them: details in the patients row, lab values from the import (source_id 5), and
    search rows the import made."""
    key = "sample imported patient|0000002"
    pid = con.execute(
        "INSERT INTO patients(key, name, mobile, phones, sex, dob, address, profession, first_visit, last_visit, n_visits) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (key, "SAMPLE Sita Shrestah", "9800000011", "9800000011, 01-0000000", "F", "1970", "SAMPLE Chabahil, Kathmandu",
         "SAMPLE teacher", "2020-02-24", "2024-07-25", 2)).lastrowid
    con.executemany("INSERT INTO observations VALUES (?,?,?,?,?,?,?)",
                    [(pid, "2020-02-24", "hba1c", 7.1, None, "%", 5), (pid, "2024-07-25", "hba1c", 6.4, None, "%", 5)])
    con.executemany("INSERT INTO search(patient_id, field, display, weight, raw, skel) VALUES (?,?,?,?,?,?)",
                    [(pid, "name", "SAMPLE Sita Shrestah", 10, "sample sita shrestah", "sampl sita srsta"),
                     (pid, "history", "SAMPLE walks every morning", 3, "sample walks every morning", "sampl walks every morning")])
    con.commit()
    return key, pid


def _correct(c, actor, values, correction=TYPO):
    """What the patient page sends: the whole details form, with the kind and reason of the correction."""
    enc = entries.details_encounter(c["con"], c["key"])
    body = {"form": "details", "patient_key": c["key"], "values": values}
    if correction is not None:
        body["correction"] = correction
    path = f"/api/encounter/{enc['id']}" if enc else "/api/encounter"
    return saving.apply(c["con"], path, body, None, actor=actor)


def _row(c):
    return c["con"].execute("SELECT * FROM patients WHERE id=?", (c["pid"],)).fetchone()


def _values(c):
    """The details form as it opens: the details record's values."""
    enc = entries.details_encounter(c["con"], c["key"])
    return {} if not enc else {r["concept"]: r["value"] for r in c["con"].execute(
        "SELECT concept, value FROM entries WHERE encounter_id=? AND voided=0", (enc["id"],))}


def test_the_owner_corrects_an_imported_patients_details_at_once_and_the_old_values_stay(clinic):
    c = clinic
    res = _correct(c, c["owner"], {"name": "SAMPLE Sita Shrestha", "mobile": "9800000011", "phone_other": "01-0000000",
                                   "sex": "Female", "address_text": "SAMPLE Chabahil, Kathmandu", "profession": "SAMPLE teacher"})
    assert not res.get("errors"), res
    p = _row(c)
    assert p["name"] == "SAMPLE Sita Shrestha"
    assert p["phones"] == "9800000011, 01-0000000" and p["profession"] == "SAMPLE teacher"
    assert p["dob"] == "1970"  # not written as a date, so not in the form: it stays as imported
    # the details record keeps the import's spelling, voided and replaced, never overwritten
    old = c["con"].execute("SELECT e.value, e.voided, e.entered_by FROM entries e JOIN encounters x ON x.id=e.encounter_id "
                           "WHERE x.patient_key=? AND x.form='details' AND e.concept='name' ORDER BY e.id", (c["key"],)).fetchall()
    assert [(r["value"], r["voided"]) for r in old] == [("SAMPLE Sita Shrestah", 1), ("SAMPLE Sita Shrestha", 0)]
    assert old[0]["entered_by"] == entries.IMPORTED_BY
    assert [x["new_value"] for x in entries.history_of_changes(c["con"], c["key"])] == ["SAMPLE Sita Shrestha"]
    # who did it is in the audit trail; the correction is kept with its kind and reason
    acts = [r[0] for r in c["con"].execute("SELECT action FROM clinic_audit ORDER BY id")]
    assert {"patient.details_record", "correction.requested", "correction.approved", "visit.edited"} <= set(acts)
    kept = corrections.for_patient(c["con"], c["key"])
    assert [x["status"] for xs in kept.values() for x in xs] == ["approved"]
    # search finds the corrected name, and the import's other search rows (the History note) are still there
    assert [r["name"] for r in search.search(c["con"], "Shrestha")] == ["SAMPLE Sita Shrestha"]
    assert [r["name"] for r in search.search(c["con"], "walks morning")] == ["SAMPLE Sita Shrestha"]
    # the import's lab values and visit count are as they were: corrected details are not a visit
    assert (p["n_visits"], p["first_visit"], p["last_visit"]) == (2, "2020-02-24", "2024-07-25")
    assert c["con"].execute("SELECT COUNT(*) FROM observations WHERE patient_id=? AND source_id=5", (c["pid"],)).fetchone()[0] == 2


def test_a_later_correction_changes_only_what_was_corrected(clinic):
    c = clinic
    assert not _correct(c, c["owner"], {**_baseline_values(c), "name": "SAMPLE Sita Shrestha"}).get("errors")
    vals = _values(c)
    vals.update(mobile="9800000022", district="Kathmandu", municipality="Kathmandu", ward="7", tole="SAMPLE Chabahil")
    vals.pop("address_text")  # cleared: the address is made from the parts now
    res = _correct(c, c["owner"], vals, NEW_NUMBER)
    assert not res.get("errors"), res
    p = _row(c)
    assert p["mobile"] == "9800000022" and p["phones"] == "9800000022, 01-0000000"
    assert p["address"] == "SAMPLE Chabahil, Kathmandu-7, Kathmandu"
    assert p["name"] == "SAMPLE Sita Shrestha"
    assert [r["name"] for r in search.search(c["con"], "9800000022")] == ["SAMPLE Sita Shrestha"]
    # one details record, however many corrections
    assert c["con"].execute("SELECT COUNT(*) FROM encounters WHERE patient_key=? AND form='details'", (c["key"],)).fetchone()[0] == 1


def _baseline_values(c):
    entries.details_baseline(c["con"], c["key"])
    c["con"].commit()
    return _values(c)


def test_a_doctors_or_staff_correction_waits_for_the_owner(clinic):
    c = clinic
    for who in ("doctor", "staff"):
        res = _correct(c, c[who], {**_baseline_values(c), "name": f"SAMPLE Sita ({who})"})
        assert res.get("pending_correction"), res
        assert _row(c)["name"] == "SAMPLE Sita Shrestah"  # unchanged until the owner decides
        waiting = corrections.pending(c["con"])
        assert len(waiting) == 1 and waiting[0]["requested_by"] == c[who]["display_name"]
        # only one waits at a time
        assert _correct(c, c[who], {**_values(c), "name": "SAMPLE again"})["errors"]
        if who == "doctor":
            out = corrections.decide(c["con"], waiting[0]["id"], False, "SAMPLE the old spelling is right", c["owner"],
                                     lambda a, e, b: saving.carry_out(c["con"], a, e, b, c["owner"]))
            assert out["status"] == "declined" and _row(c)["name"] == "SAMPLE Sita Shrestah"
        else:
            out = corrections.decide(c["con"], waiting[0]["id"], True, "", c["owner"],
                                     lambda a, e, b: saving.carry_out(c["con"], a, e, b, c["owner"]))
            assert out["status"] == "approved" and _row(c)["name"] == "SAMPLE Sita (staff)"


def test_a_correction_needs_a_kind_and_a_reason_and_a_role_that_may_save(clinic):
    c = clinic
    for bad in (None, {}, {"kind": "entry_mistake", "reason": ""}, {"kind": "patient_details", "reason": "SAMPLE moved"}):
        assert _correct(c, c["owner"], {"name": "SAMPLE X"}, bad)["errors"], bad
    assert entries.details_encounter(c["con"], c["key"]) is None  # a refused correction leaves nothing behind
    assert _correct(c, c["reader"], {"name": "SAMPLE X"})["errors"]
    assert _row(c)["name"] == "SAMPLE Sita Shrestah"


def test_a_patient_registered_in_aangan_is_corrected_on_their_first_visit_instead(clinic):
    c = clinic
    made = entries.save(c["con"], {"form": "first_visit", "date": "2026-12-01", "entered_by": "SAMPLE Owner",
                                   "values": {"name": "SAMPLE Asha Gurung"}})
    res = saving.apply(c["con"], "/api/encounter", {"form": "details", "patient_key": made["patient_key"],
                                                    "values": {"name": "SAMPLE Asha"}, "correction": TYPO}, None, actor=c["owner"])
    assert res["errors"] and "first visit" in res["errors"][0]


def test_corrected_details_are_not_a_visit_in_reports_or_the_fhir_file(clinic):
    c = clinic
    assert not _correct(c, c["owner"], {**_baseline_values(c), "name": "SAMPLE Sita Shrestha"}).get("errors")
    c["con"].execute("INSERT OR IGNORE INTO registry(key, clinic_id, origin, created_at) VALUES (?,?,?,?)",
                     (c["key"], "SAMPLE-2", "import", "2026-12-18T10:00:00"))
    c["con"].commit()
    assert not [v for v in reports._visits(c["con"]) if v["form"] == "details"]
    resources = [e["resource"] for e in fhir.bundle(c["con"], c["key"])[0]["entry"]]
    assert not [r for r in resources if r["resourceType"] == "Encounter"]
    assert [r for r in resources if r["resourceType"] == "Patient"][0]["name"][0]["text"] == "SAMPLE Sita Shrestha"
    page = server.patient(c["con"], c["pid"])
    assert [e["form"] for e in page["encounters"]] == ["details"]  # shown on the page with its correction


def test_starting_aangan_keeps_corrected_details(clinic):
    c = clinic
    assert not _correct(c, c["owner"], {**_baseline_values(c), "name": "SAMPLE Sita Shrestha"}).get("errors")
    c["con"].execute("UPDATE patients SET name='SAMPLE Sita Shrestah' WHERE id=?", (c["pid"],))  # as a re-import writes it
    c["con"].commit()
    entries.refresh_imported(c["con"])
    assert _row(c)["name"] == "SAMPLE Sita Shrestha"


# ---------------------------------------------------------------- patient photos
def _photo(c, actor, date, data=None, doc_type=documents.PHOTO):
    raw = data or open(make_jpg(os.path.join(c["docs"] + "-src.jpg")), "rb").read()
    os.makedirs(c["docs"], exist_ok=True)
    return saving.apply(c["con"], "/api/document", {"patient_key": c["key"], "doc_type": doc_type, "date_written": date,
                                                     "note": "SAMPLE · नमूना",
                                                     "pages": [{"name": "photo.jpg", "data": base64.b64encode(raw).decode()}]},
                        c["docs"], actor=actor)


def test_a_patient_keeps_many_dated_photos_and_staff_may_add_them(clinic):
    c = clinic
    dates = [f"2026-{m:02d}-01" for m in range(1, 13)]
    for i, d in enumerate(dates):
        res = _photo(c, c["staff"] if i % 2 else c["doctor"], d)
        assert not res.get("errors"), res
    docs = [d for d in documents.for_patient(c["con"], c["key"]) if d["type"] == documents.PHOTO]
    assert [d["date"] for d in docs] == sorted(dates, reverse=True)  # newest first: the one shown at the top
    # staff may not add other papers; a read-only account adds nothing
    assert _photo(c, c["staff"], "2026-12-18", doc_type="Lab report")["errors"]
    assert _photo(c, c["reader"], "2026-12-18")["errors"]
    # a photo is a picture, not a PDF, and is not a search hit or a visit
    assert _photo(c, c["owner"], "2026-12-18", data=b"%PDF-1.4 SAMPLE")["errors"]
    assert not search.search(c["con"], "Patient photo")
    assert _row(c)["n_visits"] == 2
    # removing one keeps it in the record, hidden, with who and why
    gone = saving.apply(c["con"], f"/api/document/{docs[0]['id']}/void", {"reason": "SAMPLE blurred"}, None, actor=c["doctor"])
    assert not gone.get("errors"), gone
    assert len([d for d in documents.for_patient(c["con"], c["key"]) if d["type"] == documents.PHOTO]) == 11
    assert c["con"].execute("SELECT void_reason FROM documents WHERE id=?", (docs[0]["id"],)).fetchone()[0].endswith("SAMPLE blurred")
