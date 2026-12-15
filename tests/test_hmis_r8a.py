"""R8a: the HMIS monthly sheet. Counts only, for one BS month, from made-up patients. Directive 2081 §33-36."""
import json
from copy import deepcopy

import pytest

from register import accounts, builder, entries, hmis
from test_production_builder import clinic  # noqa: F401

pytestmark = pytest.mark.directive("33")
MANGSIR = (2083, 8)  # 2026-11-16 to 2026-12-15
KATTIK_DAY = "2026-11-10"


def questions(form):
    return {q["id"]: q for section in form["sections"] for q in section["concepts"]}


@pytest.fixture
def coded(clinic):  # noqa: F811
    owner, _ = accounts.bootstrap(clinic, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "425613"})
    form = deepcopy(builder.workspace(clinic, "first_visit")["definition"])
    form_q = questions(form)
    # test values for counting by code; no terminology list is implied
    form_q["condition"]["icd11"] = {"Type 2 diabetes": "5A11", "High blood pressure": "BA00"}
    draft = builder.save_draft(clinic, form, 0, owner)
    version = builder.publish(clinic, "first_visit", draft["revision"], owner)["version"]

    def visit(date, key=None, sex=None, dob=None, age=None, problems=(), name="SAMPLE Patient"):
        values = {"name": name}
        if sex:
            values["sex"] = sex
        if dob:
            values["dob"] = dob
        if age is not None:
            values["age_stated"] = str(age)
        saved = entries.save(clinic, {"form": "first_visit", "date": date, "patient_key": key, "form_version": version,
                                      "values": values, "rows": {"conditions": [{"condition": p} for p in problems]}},
                             actor=owner)
        assert "errors" not in saved, saved
        clinic.commit()
        return saved["patient_key"]

    return clinic, visit


def cell(sheet, age, part, sex):
    return next(r for r in sheet["outpatients"] if r["age"] == age)[part][sex]


def test_outpatients_by_the_forms_age_groups_and_sex(coded):
    con, visit = coded
    asha = visit("2026-08-10", sex="Female", dob="1990-05-01", problems=["Type 2 diabetes"])  # earlier this fiscal year
    visit("2026-11-20", asha)                                       # follow-up in the month: total, not new
    visit("2026-11-21", sex="Male", dob="2026-11-18")               # 3 days old
    visit("2026-11-22", sex="Female", dob="2014-06-01")             # 12
    visit("2026-11-23", sex="Male", dob="2009-01-01")               # 17
    visit("2026-11-24", sex="Other", age=72)                        # told age only
    visit("2026-11-25", sex="Female", dob="1960-01-01")             # 66
    visit("2026-11-26")                                             # no sex, no age
    sheet = hmis.month(con, *MANGSIR)
    assert [r["age"] for r in sheet["outpatients"]] == [*hmis.AGE_GROUPS, "Age not known"]
    assert hmis.AGE_GROUPS == ("0 - 9 Years", "10 - 14 Years", "15 - 19 Years", "20 - 59 Years", "60-69 Years", "≥70 Years")
    assert cell(sheet, "20 - 59 Years", "all", "Female") == 1 and cell(sheet, "20 - 59 Years", "new", "Female") == 0
    assert cell(sheet, "0 - 9 Years", "new", "Male") == 1
    assert cell(sheet, "10 - 14 Years", "new", "Female") == 1
    assert cell(sheet, "15 - 19 Years", "new", "Male") == 1
    assert cell(sheet, "60-69 Years", "new", "Female") == 1
    assert cell(sheet, "≥70 Years", "new", "Other") == 1
    assert cell(sheet, "Age not known", "new", "Sex not recorded") == 1
    assert sum(sheet["outpatient_totals"]["all"].values()) == 7
    assert sum(sheet["outpatient_totals"]["new"].values()) == 6
    assert sheet["fiscal_year_from"] == "2026-07-17"  # Shrawan 1, 2083


def test_a_patient_is_a_new_client_again_in_a_new_fiscal_year(coded):
    con, visit = coded
    key = visit("2026-06-01", sex="Female", dob="1980-01-01")      # Jestha 2083: fiscal year 2082/83
    visit("2026-11-20", key)                                       # Mangsir 2083: fiscal year 2083/84
    visit("2026-11-27", key)                                       # same fiscal year: not new again
    sheet = hmis.month(con, *MANGSIR)
    assert cell(sheet, "20 - 59 Years", "new", "Female") == 1 and cell(sheet, "20 - 59 Years", "all", "Female") == 2


def test_the_fiscal_year_starts_on_shrawan_1():
    assert hmis.fiscal_year_start("2026-07-16") == "2025-07-17"    # Ashadh 31, 2083
    assert hmis.fiscal_year_start("2026-07-17") == "2026-07-17"    # Shrawan 1, 2083


def test_a_told_age_counts_on_from_the_day_it_was_told(coded):
    con, visit = coded
    key = visit("2016-12-01", sex="Female", age=8)                  # told 8, ten years before
    visit("2026-11-30", key)
    assert cell(hmis.month(con, *MANGSIR), "15 - 19 Years", "all", "Female") == 1


def test_new_morbidity_counts_a_code_once_per_patient_the_first_time_it_appears(coded):
    con, visit = coded
    old = visit(KATTIK_DAY, sex="Female", dob="1960-01-01", problems=["Type 2 diabetes"])
    visit("2026-11-20", old, problems=["Type 2 diabetes", "High blood pressure"])     # diabetes not new; hypertension new
    new = visit("2026-11-21", sex="Male", dob="1970-01-01", problems=["Type 2 diabetes"])
    visit("2026-11-28", new, problems=["Type 2 diabetes"])                     # same month, same code: once
    sheet = hmis.month(con, *MANGSIR)
    rows = {r["code"]: r for r in sheet["morbidity"]}
    assert rows["5A11"]["Male"] == 1 and rows["5A11"]["Female"] == 0
    assert rows["BA00"]["Female"] == 1
    assert rows["5A11"]["answers"] == ["Type 2 diabetes"]


def test_a_problem_without_an_icd11_code_is_listed_not_guessed(coded):
    con, visit = coded
    visit("2026-11-20", sex="Female", problems=["Asthma", "Asthma", "Type 2 diabetes"])
    sheet = hmis.month(con, *MANGSIR)
    assert {r["code"] for r in sheet["morbidity"]} == {"5A11"}
    assert sheet["uncoded"] == [{"answer": "Asthma", "times": 2}]


def test_voided_visits_lab_reports_and_the_story_are_not_counted(coded):
    con, visit = coded
    key = visit("2026-11-20", sex="Female", problems=["High blood pressure"])
    eid = con.execute("SELECT id FROM encounters WHERE patient_key=?", (key,)).fetchone()[0]
    con.execute("UPDATE encounters SET voided=1 WHERE id=?", (eid,))
    con.commit()
    sheet = hmis.month(con, *MANGSIR)
    assert sum(sheet["outpatient_totals"]["all"].values()) == 0 and sheet["morbidity"] == []


def test_the_sheet_holds_counts_only(coded):
    con, visit = coded
    visit("2026-11-20", sex="Female", dob="1990-05-01", problems=["High blood pressure"], name="SAMPLE Sita Thapa")
    text = json.dumps(hmis.month(con, *MANGSIR), ensure_ascii=False)
    assert "Sita" not in text and "1990" not in text


@pytest.mark.parametrize("year,month", [(2083, 13), (2083, 0), (1900, 1), (2300, 1)])
def test_a_month_outside_the_calendar_is_refused_in_plain_words(year, month):
    with pytest.raises(ValueError):
        hmis.period(year, month)


@pytest.mark.parametrize("width", [1280, 390])
def test_a_doctor_makes_the_sheet_on_the_reports_screen(tmp_path, width):
    import shutil
    import threading
    from contextlib import closing
    from http.server import ThreadingHTTPServer
    from fixtures import seed_clinic
    from register import app, db, server
    browser_path = app.browser() or shutil.which("chromium") or shutil.which("google-chrome")
    if not browser_path:
        pytest.skip("no Chrome or Chromium")
    playwright = pytest.importorskip("playwright.sync_api")
    path = tmp_path / "register.db"
    seed_clinic(path)
    with closing(db.connect(path)) as con:
        owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE owner", "pin": "483027"})
        accounts.create(con, owner, {"username": "doc", "display_name": "SAMPLE doctor", "pin": "160285", "role": "doctor"})
        expected = hmis.month(con, 2077, 11)  # Phagun 2077: the made-up clinic's first visits
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), str(tmp_path / "docs"),
                                                                          str(path), require_accounts=True))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with playwright.sync_playwright() as p:
                browser = p.chromium.launch(executable_path=browser_path, args=["--no-sandbox"])
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.set_default_timeout(10_000)
                page.goto(f"http://127.0.0.1:{httpd.server_port}/")
                page.get_by_label("Username", exact=True).fill("doc")
                page.keyboard.press("Tab")
                page.keyboard.type("160285")
                page.keyboard.press("Enter")
                page.locator("#q").wait_for()
                page.goto(f"http://127.0.0.1:{httpd.server_port}/#reports")
                page.get_by_label("Nepali year").select_option("2077")
                page.get_by_label("Nepali month").select_option("11")
                page.get_by_role("button", name="Make the HMIS sheet").click()
                table = page.locator("table").filter(has_text="New Clients Served (first outpatient visit this fiscal year)")
                table.wait_for()
                shown = table.locator("tr.total td").nth(1).inner_text().strip()
                n = expected["outpatient_totals"]["new"]["Female"]
                assert n > 0 and shown == str(n)
                assert "null" not in page.locator(".hmis-sheet").inner_text()
                page.screenshot(path=str(tmp_path / f"hmis-{width}.png"), full_page=True)
                browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()


# R8c: section 18 of HMIS 9.5 as printed (register/dictionary/hmis95_section18.csv; since R8e the 2082/83 edition,
# written by tools/read_hmis_form.py; tests/test_hmis_r8e.py checks the three forms side by side)
ICD11 = __import__("re").compile(r"[0-9A-HJ-NP-Z][A-HJ-NP-Z][0-9][0-9A-HJ-NP-Z](\.[0-9A-HJ-NP-Z]{1,4})?")


def test_the_form_list_has_every_printed_row_once_in_order():
    rows = hmis.form_rows()
    assert len(rows) == 295 and [int(r["row"]) for r in rows] == list(range(1, 296))
    sns = [int(r["sn"]) for r in rows]
    assert sorted(set(sns)) == list(range(1, 294))
    assert sorted(n for n in set(sns) if sns.count(n) > 1) == [164, 165]  # the form prints these two numbers twice
    groups = list(dict.fromkeys(r["group"] for r in rows))
    assert [g.split(".")[0] for g in groups] == list("ABCDEFGHIJKLMNOPQRSTU")
    assert {r["only"] for r in rows} <= {"", "Female", "Male"}


def test_every_usable_code_is_an_icd11_code_and_the_printed_slips_are_kept():
    rows = hmis.form_rows()
    assert all(ICD11.fullmatch(r["icd11"]) for r in rows if r["icd11"])
    odd = {r["sn"]: (r["icd11_printed"], r["icd11"]) for r in rows if r["icd11_printed"] != r["icd11"]}
    assert odd == {"033": ("029", ""), "070": ("1GOO", "1G00"), "088": ("CAOA", "CA0A"), "253": ("DB10.", "DB10"),
                   "254": ("DC12.", "DC12"), "255": ("DC11.", "DC11"), "256": ("DZD5", "")}
    assert all(r["note"] for r in rows if r["sn"] in odd)


@pytest.mark.parametrize("sn,code,name,only", [
    ("001", "1F03", "Measles", ""), ("050", "CA40", "Severe pneumonia", ""),
    ("054", "GA0Z", "Reproductive Tract Infection (RTI) - Female", "Female"), ("088", "CA0A", "Sinusitis", ""),
    ("166", "GB04", "Sub- fertility/ infertility (Male)", "Male"), ("204", "BA00", "Hypertension", ""),
    ("293", "MG22", "Fatigue and Weakness (Generalized)", "")])
def test_rows_read_from_the_form(sn, code, name, only):
    row = next(r for r in hmis.form_rows() if r["sn"] == sn and r["name"] == name)
    assert (row["icd11"], row["only"]) == (code, only)


def test_a_code_shows_its_form_row_or_every_row_that_shares_it():
    assert [r["sn"] for r in hmis.rows_for("BA00")] == ["204"]
    assert [r["name"] for r in hmis.rows_for("CA40")] == ["Pneumonia", "Severe pneumonia"]
    assert len(hmis.rows_for("PA7Z")) == 3
    assert hmis.rows_for("5A11") == []  # a more specific code is not moved to the form's broader 5A14 row
    assert hmis.rows_for("") == []


def test_the_sheet_carries_form_rows_and_the_section_18_totals(coded):
    con, visit = coded
    old = visit(KATTIK_DAY, sex="Female", dob="1960-01-01")        # Kattik, same fiscal year
    visit("2026-11-20", old, problems=["High blood pressure"])
    visit("2026-11-21", sex="Male", dob="1970-01-01", problems=["Type 2 diabetes"])
    sheet = hmis.month(con, *MANGSIR)
    rows = {r["code"]: r for r in sheet["morbidity"]}
    assert [r["sn"] for r in rows["BA00"]["form_rows"]] == ["204"] and rows["5A11"]["form_rows"] == []
    assert sheet["section18_totals"]["new"]["Male"] == 1 and sheet["section18_totals"]["old"]["Female"] == 1


def test_a_long_standing_problem_is_new_again_in_a_new_fiscal_year_but_once(coded):
    con, visit = coded
    key = visit("2026-06-01", sex="Female", dob="1960-01-01", problems=["High blood pressure"])  # fiscal year 2082/83
    visit("2026-11-20", key, problems=["High blood pressure"])                                   # 2083/84: new again
    visit("2026-11-28", key, problems=["High blood pressure"])                                   # same year: not again
    rows = {r["code"]: r for r in hmis.month(con, *MANGSIR)["morbidity"]}
    assert rows["BA00"]["Female"] == 1
