import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import build_clinic  # noqa: E402
from register import db, importer, search  # noqa: E402
from register.excel_reader import read_workbook  # noqa: E402
from register.textnorm import skeleton, translit  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module", params=["xlsx", "xls"])
def clinic(request, tmp_path_factory):
    root = tmp_path_factory.mktemp(request.param)
    info = build_clinic(str(root), xls=request.param == "xls")
    if request.param == "xls" and not all(f.endswith(".xls") for f in info["files"]):
        pytest.skip("LibreOffice not available to make .xls files")
    before = {f: os.stat(f).st_mtime for f in info["files"]}
    dbp = str(root / "register.db")
    rep = importer.run(dbp, info["patients_dir"], info["labs_dir"], progress=lambda m: None)
    info.update(db=db.connect(dbp), report=rep, mtimes=before)
    return info


def names(con, q):
    return [r["name"] for r in search.search(con, q)]


def test_skeleton_variants():
    assert skeleton("Shrestha") == skeleton("Shresta") == skeleton("Sresta")
    assert skeleton("Tuladhar") == skeleton("Tuladar")
    assert skeleton("Vikram") == skeleton("Bikram")
    assert skeleton(translit("कालीमाटी")) == skeleton("Kalimati")


def test_all_layouts_read(clinic):
    for f in clinic["files"]:
        wb = read_workbook(f)
        assert wb.header.get("name"), f
        assert wb.visits, f
        assert not wb.problems, (f, wb.problems)
        for v in wb.visits:
            assert 99.9 not in [x[0] for x in v.values.values()], "calculated block leaked into labs"


def test_import_counts(clinic):
    c = clinic["report"].counts
    assert c["workbooks found"] == 5
    assert c["patients"] == 4  # two files of one person merged by name + phone
    assert c["patients merged from several files"] == 1
    assert c["review: possible same person (groups)"] == 1
    assert c["photos linked"] == 2


def test_sources_unchanged(clinic):
    for f, m in clinic["mtimes"].items():
        assert os.stat(f).st_mtime == m


def test_universal_search(clinic):
    con = clinic["db"]
    assert names(con, "sita") == ["Sita Maharjan"]
    assert names(con, "seeta") == ["Sita Maharjan"]
    assert names(con, "कालीमाटी") == ["Sita Maharjan"]
    assert names(con, "00011") == ["Sita Maharjan"]
    assert names(con, "ramesh") == ["Sita Maharjan"]          # referred by
    assert names(con, "hari") == ["Sita Maharjan"]            # accompanied by / history
    assert names(con, "kalimati glycomet") == ["Sita Maharjan"]
    assert names(con, "kalimati glimepiride") == []
    assert names(con, "tuladhar") == ["Kamala Tuladar"]
    assert names(con, "lives alone") == ["Kamala Tuladar"]
    assert set(names(con, "shrestha")) == {"Bikram Shresta", "Bikram Shrestha"}
    assert names(con, "tick") == ["Sita Maharjan"]            # a cell on another sheet


def test_formula_messages_not_indexed(clinic):
    con = clinic["db"]
    assert names(con, "obese") == []
    assert con.execute("SELECT COUNT(*) FROM patients WHERE email LIKE '%Obese%'").fetchone()[0] == 0


def test_blank_stays_blank(clinic):
    con = clinic["db"]
    pid = con.execute("SELECT id FROM patients WHERE name='Sita Maharjan'").fetchone()[0]
    rows = con.execute("SELECT date FROM observations WHERE patient_id=? AND code='urine_protein'", (pid,)).fetchall()
    assert [r[0] for r in rows] == ["2021-03-02"]  # second visit had no value: no row, not a zero


def test_pdf_linking(clinic):
    con = clinic["db"]
    linked = con.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    assert linked == 5


def test_lab_pdf_values(clinic):
    con = clinic["db"]

    def obs(name, date):
        pid = con.execute("SELECT id FROM patients WHERE name=?", (name,)).fetchone()[0]
        return {r["code"]: r["value_num"] for r in con.execute(
            "SELECT o.code, o.value_num FROM observations o JOIN sources s ON s.id=o.source_id "
            "WHERE o.patient_id=? AND o.date=? AND s.kind='lab pdf'", (pid, date))}

    assert obs("Sita Maharjan", "2022-09-15") == {"tg": 182, "hdl": 41.5, "hba1c": 7.6}
    assert obs("Kamala Tuladar", "2024-02-10") == {"tg": 120, "hdl": 43.5, "uric_acid": 5.2, "creatinine": 0.9, "alt": 26}
    assert obs("Sita Maharjan", "2022-03-09") == {}  # Excel has HbA1c that day: Excel wins, the PDF is only compared
    assert clinic["report"].counts["lab PDF values: same as Excel"] == 2

    from register import server
    pid = con.execute("SELECT id FROM patients WHERE name='Sita Maharjan'").fetchone()[0]
    d = server.patient(con, pid)
    tg = next(r for r in d["labs"] if r["code"] == "tg")
    doc = con.execute("SELECT id FROM docs WHERE path LIKE '%report_0044.pdf'").fetchone()[0]
    assert tg["values"]["2022-09-15"] == 182 and tg["pdf"] == {"2022-09-15": doc}
    hba1c = next(r for r in d["labs"] if r["code"] == "hba1c")
    assert "2022-03-09" not in hba1c["pdf"]


def test_no_patient_files_in_repo():
    out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True).stdout.split()
    banned = (".xls", ".xlsx", ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".db", ".sqlite", ".csv")
    allowed = ("register/dictionary/", "codes/labs.csv")  # code lists: definitions only, no patients
    assert not [f for f in out if f.lower().endswith(banned) and not f.startswith(allowed)]
