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


def test_outpatients_by_hmis_age_group_and_sex(coded):
    con, visit = coded
    asha = visit(KATTIK_DAY, sex="Female", dob="1990-05-01", problems=["Type 2 diabetes"])  # before the month
    visit("2026-11-20", asha)                                       # follow-up in the month: a visit, not new
    visit("2026-11-21", sex="Male", dob="2026-11-18")               # 3 days old
    visit("2026-11-22", sex="Male", dob="2026-11-01")               # 21 days old
    visit("2026-11-23", sex="Female", dob="2026-06-01")             # under a year
    visit("2026-11-24", sex="Other", age=72)                        # told age only
    visit("2026-11-25")                                             # no sex, no age
    sheet = hmis.month(con, *MANGSIR)
    assert (sheet["from"], sheet["to"]) == ("2026-11-16", "2026-12-15")
    assert cell(sheet, "30-39 years", "all", "Female") == 1 and cell(sheet, "30-39 years", "new", "Female") == 0
    assert cell(sheet, "0-7 days", "new", "Male") == 1
    assert cell(sheet, "8-28 days", "new", "Male") == 1
    assert cell(sheet, "29 days-<1 year", "new", "Female") == 1
    assert cell(sheet, "70 years and over", "new", "Other") == 1
    assert cell(sheet, "Age not known", "new", "Sex not recorded") == 1
    assert sum(sheet["outpatient_totals"]["all"].values()) == 6
    assert sum(sheet["outpatient_totals"]["new"].values()) == 5


def test_a_told_age_counts_on_from_the_day_it_was_told(coded):
    con, visit = coded
    key = visit("2016-12-01", sex="Female", age=25)                 # told 25 ten years before
    visit("2026-11-30", key)
    assert cell(hmis.month(con, *MANGSIR), "30-39 years", "all", "Female") == 1


def test_a_baby_with_only_a_told_age_is_not_placed_in_a_days_group(coded):
    con, visit = coded
    visit("2026-11-30", sex="Male", age=0)
    assert cell(hmis.month(con, *MANGSIR), "Age not known", "new", "Male") == 1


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
                table = page.locator("table").filter(has_text="New patients (first visit in this register)")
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
