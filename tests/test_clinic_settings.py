"""Aangan's code names no clinic: the clinic's name, number prefix and Google account are settings in config.ini."""
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import seed_clinic  # noqa: E402
from register import __main__ as main, clinic, db, entries, mirror, server  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_fresh_install_names_nobody(tmp_path):
    clinic.configure(main.load_config(str(tmp_path / "none.ini")))
    assert (clinic.NAME, clinic.PREFIX, clinic.GOOGLE_ACCOUNT) == ("", "C-", "")
    cfg = main.load_config(str(tmp_path / "none.ini"))
    assert "patients_dir" not in cfg and "labs_dir" not in cfg and cfg["drug_index"] == ""


def test_example_config_is_for_any_clinic():
    clinic.configure(main.load_config(os.path.join(ROOT, "config.example.ini")))
    assert (clinic.NAME, clinic.PREFIX, clinic.GOOGLE_ACCOUNT) == ("", "C-", "")


def test_settings_are_read_and_a_bad_prefix_is_refused(tmp_path):
    ini = tmp_path / "c.ini"
    ini.write_text("[register]\nclinic_name = Hill Clinic\nclinic_prefix = HC-\ngoogle_account = clinic@example.org\n",
                   encoding="utf-8")
    clinic.configure(main.load_config(str(ini)))
    assert (clinic.NAME, clinic.PREFIX, clinic.GOOGLE_ACCOUNT) == ("Hill Clinic", "HC-", "clinic@example.org")
    for bad in ("", "H C", "TOO-LONG-", "<b>"):
        clinic.configure({"clinic_prefix": bad})
        assert clinic.PREFIX == "C-"


def test_clinic_numbers_use_the_prefix_and_keep_counting_after_a_change(tmp_path):
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)  # C-00001 .. C-00004
    con = db.connect(dbp)
    clinic.configure({"clinic_prefix": "HC-"})
    res = entries.save(con, {"form": "first_visit", "date": "2026-01-02", "entered_by": "x", "values": {"name": "Maya Gurung"}})
    ids = [r[0] for r in con.execute("SELECT clinic_id FROM registry ORDER BY created_at, key")]
    assert ids[:4] == ["C-00001", "C-00002", "C-00003", "C-00004"]
    assert con.execute("SELECT clinic_id FROM registry WHERE key=?", (res["patient_key"],)).fetchone()[0] == "HC-00005"


def test_status_tells_the_screens_the_settings(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    clinic.configure({"clinic_name": "Hill Clinic", "google_account": "clinic@example.org"})
    st = server._status(con)
    assert st["clinic_name"] == "Hill Clinic" and st["clinic_prefix"] == "C-" and st["google_account"] == "clinic@example.org"
    assert "own_lab" not in st and "status_sheet" not in st


def test_google_sign_in_names_only_the_clinics_own_account(tmp_path):
    (tmp_path / mirror.CLIENT_FILE).write_text('{"installed": {"client_id": "test-client"}}', encoding="utf-8")
    dr = mirror.Drive(str(tmp_path))
    q = urllib.parse.parse_qs(urllib.parse.urlparse(dr.auth_url("http://127.0.0.1:1/cb", "s", "v")).query)
    assert "login_hint" not in q
    clinic.configure({"google_account": "clinic@example.org"})
    q = urllib.parse.parse_qs(urllib.parse.urlparse(dr.auth_url("http://127.0.0.1:1/cb", "s", "v")).query)
    assert q["login_hint"] == ["clinic@example.org"]
