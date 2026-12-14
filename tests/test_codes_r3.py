"""R3: codes the directive 2081 §22(3)–(4) asks for. Made-up people only."""
import csv
import io
import os
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from register import accounts, clinic, db, entries, formdefs, reports, version  # noqa: E402


@pytest.fixture
def con(tmp_path):
    c = db.connect(str(tmp_path / "register.db"))
    formdefs.load(c)
    yield c
    c.close()


def test_a_v1_0_0_register_opens_and_keeps_everything(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript((Path(__file__).parent / "old_versions" / "v1.0.0.sql").read_text(encoding="utf-8"))
    before = {t: old.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
              for t in ("encounters", "entries", "registry", "dict_versions", "clinic_audit")}
    users = old.execute("SELECT id, username, display_name, role, pin_hash FROM clinic_users ORDER BY id").fetchall()
    assert old.execute("PRAGMA user_version").fetchone()[0] == 1
    old.close()
    snapshot = version.before_update(path)  # what the app does before it opens a register from an older release
    assert snapshot and sqlite3.connect(snapshot).execute("PRAGMA user_version").fetchone()[0] == 1
    con = db.connect(str(path))
    try:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 3
        for table, rows in before.items():
            assert [tuple(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY 1")] == rows, table
        assert [tuple(r) for r in con.execute(
            "SELECT id, username, display_name, role, pin_hash FROM clinic_users ORDER BY id")] == users
        assert {r["council_no"] for r in con.execute("SELECT council_no FROM clinic_users")} == {""}
        assert con.execute("SELECT signed_by FROM encounters").fetchone()[0] == "SAMPLE Doctor"  # never rewritten
    finally:
        con.close()
    con = db.connect(str(path))  # opening again changes nothing
    assert con.execute("PRAGMA user_version").fetchone()[0] == 3
    con.close()


def test_a_note_is_signed_with_the_council_number(con):
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    doctor = accounts.create(con, owner, {"username": "doctor", "display_name": "SAMPLE Doctor", "pin": "160285",
                                          "role": "doctor", "council_no": " NMC   12345 "})
    assert doctor["council_no"] == "NMC 12345"
    with pytest.raises(ValueError):
        accounts.create(con, owner, {"username": "other", "display_name": "SAMPLE Other", "pin": "160285",
                                     "role": "doctor", "council_no": "<b>"})
    res = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": "SAMPLE Doctor",
                             "values": {"name": "SAMPLE Patient"}})
    eid = con.execute("SELECT id FROM encounters WHERE patient_key=?", (res["patient_key"],)).fetchone()[0]
    actor = next(u for u in accounts.users(con) if u["username"] == "doctor")
    assert entries.sign(con, eid, actor)["signed_by"] == "SAMPLE Doctor (NMC 12345)"
    assert con.execute("SELECT signed_by FROM encounters WHERE id=?", (eid,)).fetchone()[0] == "SAMPLE Doctor (NMC 12345)"
    # a later change of the number never rewrites a signed note
    accounts.update(con, owner, actor["id"], {"council_no": "NMC 99999"})
    assert con.execute("SELECT signed_by FROM encounters WHERE id=?", (eid,)).fetchone()[0] == "SAMPLE Doctor (NMC 12345)"
    owner_row = next(u for u in accounts.users(con) if u["username"] == "owner")
    assert accounts.signature(owner_row) == "SAMPLE Owner"  # no number, no brackets


def test_the_facility_code_setting(monkeypatch):
    monkeypatch.setattr(clinic, "FACILITY_CODE", "")
    clinic.configure({"facility_code": "12345"})
    assert clinic.public()["facility_code"] == "12345"
    clinic.configure({"facility_code": "not a code!"})
    assert clinic.public()["facility_code"] == ""
    clinic.configure({})


def test_the_reports_csv_carries_the_facility_code(con, monkeypatch):
    monkeypatch.setattr(clinic, "FACILITY_CODE", "12345")
    entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": "SAMPLE Nurse",
                       "values": {"name": "SAMPLE Patient"}})
    result = reports.run(con, reports.parse({"from": "2026-01-01", "to": "2026-12-31"}))
    rows = list(csv.reader(io.StringIO(reports.csv_bytes(result).decode("utf-8-sig"))))
    assert rows[-1] == ["Health Facility Registry code: 12345"]


def test_a_medicine_carries_its_atc_code(con):
    res = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": "SAMPLE Nurse",
                             "values": {"name": "SAMPLE Patient"},
                             "rows": {"medicines": [{"medicine": "metformin", "dose_morning": "1"}]}})
    timeline = entries.medicine_timeline(con, res["patient_key"])
    assert [(m["name"], m["atc"]) for m in timeline["history"]] == [("metformin", "A10BA02")]
    assert [(m["medicine"], m["atc"]) for m in timeline["now"]] == [("metformin", "A10BA02")]
