"""R4a: a saved visit is corrected only with a reason and the owner's permission (directive 2081, §35).

§35: a record made in the system may not be amended, except where the patient's own details change (on the patient's
application, with evidence) or something was entered by mistake; then the head of the institution permits it, on the
recommendation of the person concerned. Made-up people only."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from fixtures import WHO  # noqa: E402
from register import accounts, corrections, db, entries, formdefs, saving  # noqa: E402

pytestmark = pytest.mark.directive("35")
MISTAKE = {"kind": "entry_mistake", "reason": "SAMPLE weight typed as 16 instead of 61"}


@pytest.fixture
def clinic(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    doctor = accounts.create(con, owner, {"username": "doc", "display_name": "SAMPLE Doctor", "pin": "160285",
                                          "role": "doctor"})
    staff = accounts.create(con, owner, {"username": "staff", "display_name": "SAMPLE Staff", "pin": "105739",
                                         "role": "staff"})
    saved = saving.apply(con, "/api/encounter", {"form": "follow_up", "date": "2026-12-14",
                                                 "patient_key": _patient(con), "values": {"weight": 16}}, None, actor=doctor)
    assert not saved.get("errors"), saved
    yield con, owner, doctor, staff, saved
    con.close()


def _patient(con):
    res = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": WHO,
                             "values": {"name": "SAMPLE Asha Gurung"}})
    con.commit()
    return res["patient_key"]


def _weight(con, eid):
    row = con.execute("SELECT value FROM entries WHERE encounter_id=? AND concept='weight' AND voided=0", (eid,)).fetchone()
    return row[0] if row else None


def _edit(con, eid, actor, correction=MISTAKE, weight=61):
    body = {"form": "follow_up", "date": "2026-12-14", "values": {"weight": weight}}
    if correction is not None:
        body["correction"] = correction
    return saving.apply(con, f"/api/encounter/{eid}", body, None, actor=actor)


def test_a_saved_visit_cannot_be_changed_without_a_kind_and_a_reason(clinic):
    con, owner, doctor, _staff, saved = clinic
    eid = saved["encounter_id"]
    for bad in (None, {}, {"kind": "entry_mistake", "reason": ""}, {"kind": "because", "reason": "SAMPLE typo"},
                {"kind": "patient_details", "reason": "SAMPLE new surname"}):  # patient's details need evidence
        assert _edit(con, eid, owner, bad)["errors"], bad
    assert _weight(con, eid) == "16.0"
    assert con.execute("SELECT COUNT(*) FROM corrections").fetchone()[0] == 0


def test_a_doctors_correction_waits_and_changes_nothing_until_the_owner_approves(clinic):
    con, owner, doctor, _staff, saved = clinic
    eid = saved["encounter_id"]
    res = _edit(con, eid, doctor)
    assert res["pending_correction"] and "owner" in res["message"]
    assert _weight(con, eid) == "16.0"  # the record stays as it was
    assert _edit(con, eid, doctor)["errors"]  # one waiting correction per visit
    waiting = corrections.pending(con)
    assert [w["patient_name"] for w in waiting] == ["SAMPLE Asha Gurung"]
    # only the owner decides
    assert corrections.decide(con, res["pending_correction"], True, "", doctor, lambda *a: {})["errors"]
    done = corrections.decide(con, res["pending_correction"], True, "", owner,
                              lambda a, e, b: saving.carry_out(con, a, e, b, owner))
    assert done == {"ok": True, "status": "approved"}
    assert _weight(con, eid) == "61.0"
    # the old value is kept in the record, voided and replaced, never overwritten
    old = con.execute("SELECT voided, replaced_by FROM entries WHERE encounter_id=? AND concept='weight' AND value='16.0'",
                      (eid,)).fetchone()
    assert old["voided"] == 1 and old["replaced_by"]
    row = con.execute("SELECT * FROM corrections").fetchone()
    assert (row["status"], row["requested_by"], row["decided_by"]) == ("approved", "SAMPLE Doctor", "SAMPLE Owner")
    actions = [r[0] for r in con.execute("SELECT action FROM clinic_audit WHERE action LIKE 'correction.%' ORDER BY id")]
    assert actions == ["correction.requested", "correction.approved"]


def test_the_owner_may_decline_with_a_reason_and_nothing_changes(clinic):
    con, owner, doctor, _staff, saved = clinic
    eid = saved["encounter_id"]
    cid = _edit(con, eid, doctor)["pending_correction"]
    assert corrections.decide(con, cid, False, "", owner, lambda *a: {})["errors"]  # say why
    assert corrections.decide(con, cid, False, "SAMPLE: the paper says 16", owner, lambda *a: {})["status"] == "declined"
    assert _weight(con, eid) == "16.0"
    assert corrections.pending(con) == []
    assert _edit(con, eid, doctor)["pending_correction"]  # may be asked again


def test_the_owners_own_correction_applies_at_once_and_is_kept(clinic):
    con, owner, _doctor, _staff, saved = clinic
    eid = saved["encounter_id"]
    res = _edit(con, eid, owner)
    assert res["encounter_id"] == eid and res["correction"]
    assert _weight(con, eid) == "61.0"
    key = con.execute("SELECT patient_key FROM encounters WHERE id=?", (eid,)).fetchone()[0]
    kept = corrections.for_patient(con, key)[eid][0]
    assert kept["status"] == "approved" and kept["reason"] == MISTAKE["reason"]
    assert kept["kind_text"] == "A mistake when it was entered"


def test_patient_details_need_evidence_and_are_kept_with_it(clinic):
    con, owner, _doctor, _staff, _saved = clinic
    key = con.execute("SELECT key FROM patients").fetchone()[0]
    eid = con.execute("SELECT id FROM encounters WHERE patient_key=? AND form='first_visit'", (key,)).fetchone()[0]
    res = saving.apply(con, f"/api/encounter/{eid}", {"form": "first_visit", "date": "2026-12-01",
                       "values": {"name": "SAMPLE Asha Tamang"}, "correction": {
                           "kind": "patient_details", "reason": "SAMPLE surname changed after marriage",
                           "evidence": "SAMPLE marriage certificate seen"}}, None, actor=owner)
    assert not res.get("errors"), res
    row = con.execute("SELECT kind, evidence FROM corrections").fetchone()
    assert tuple(row) == ("patient_details", "SAMPLE marriage certificate seen")
    assert con.execute("SELECT name FROM patients").fetchone()[0] == "SAMPLE Asha Tamang"


def test_removing_a_visit_is_a_correction_too(clinic):
    con, owner, doctor, _staff, saved = clinic
    eid = saved["encounter_id"]
    assert saving.apply(con, f"/api/encounter/{eid}/void", {"reason": "SAMPLE wrong patient"}, None, actor=doctor)["errors"]
    res = saving.apply(con, f"/api/encounter/{eid}/void", {"correction": {
        "kind": "entry_mistake", "reason": "SAMPLE saved on the wrong patient"}}, None, actor=doctor)
    assert res["pending_correction"]
    assert con.execute("SELECT voided FROM encounters WHERE id=?", (eid,)).fetchone()[0] == 0
    corrections.decide(con, res["pending_correction"], True, "", owner, lambda a, e, b: saving.carry_out(con, a, e, b, owner))
    void = con.execute("SELECT voided, void_reason FROM encounters WHERE id=?", (eid,)).fetchone()
    assert void["voided"] == 1 and "SAMPLE saved on the wrong patient" in void["void_reason"]


def test_new_visits_need_no_correction(clinic):
    con, _owner, doctor, _staff, _saved = clinic
    key = con.execute("SELECT key FROM patients").fetchone()[0]
    res = saving.apply(con, "/api/encounter", {"form": "follow_up", "date": "2026-12-15", "patient_key": key,
                                               "values": {"weight": 60}}, None, actor=doctor)
    assert res["encounter_id"]


def test_a_single_user_install_applies_the_correction_and_keeps_its_reason(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    res = entries.save(con, {"form": "follow_up", "date": "2026-12-14", "entered_by": WHO, "patient_key": _patient(con),
                             "values": {"weight": 16}})
    con.commit()
    assert _edit(con, res["encounter_id"], None, None)["errors"]  # still needs the reason
    body = {"form": "follow_up", "date": "2026-12-14", "entered_by": WHO, "values": {"weight": 61}, "correction": MISTAKE}
    done = saving.apply(con, f"/api/encounter/{res['encounter_id']}", body, None)
    assert done["encounter_id"] and _weight(con, res["encounter_id"]) == "61.0"
    assert con.execute("SELECT status FROM corrections").fetchone()[0] == "applied"
    con.close()


def test_an_older_register_gains_the_corrections_table(tmp_path):
    import sqlite3
    path = tmp_path / "register.db"
    con = db.connect(str(path))
    con.execute("DROP TABLE corrections")
    con.execute("PRAGMA user_version=2")
    con.commit()
    con.close()
    con = db.connect(str(path))
    assert con.execute("PRAGMA user_version").fetchone()[0] == 5
    assert con.execute("SELECT COUNT(*) FROM corrections").fetchone()[0] == 0
    con.close()
    assert sqlite3.connect(path).execute("PRAGMA integrity_check").fetchone()[0] == "ok"
