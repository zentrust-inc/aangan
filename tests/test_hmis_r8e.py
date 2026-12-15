"""R8e: the HMIS monthly sheet for government facilities. HMIS 9.3 (basic health facilities) and HMIS 9.4 (public
hospitals) beside HMIS 9.5, each from its 2082/83 edition, with section 18a and the Emergency Services table counted
from visits saved with a form the owner marked as the emergency service form (HMIS 8.3). Made-up patients only.
Directive 2081 §33-36."""
import re
from copy import deepcopy

import pytest

from register import accounts, builder, entries, hmis
from test_production_builder import clinic  # noqa: F401

pytestmark = pytest.mark.directive("33")
MANGSIR = (2083, 8)  # 2026-11-16 to 2026-12-15
ICD11 = re.compile(r"[0-9A-HJ-NP-Z][A-HJ-NP-Z][0-9][0-9A-HJ-NP-Z](\.[0-9A-HJ-NP-Z]{1,2})*")


# --- the row lists, as printed on each form (register/dictionary/hmis9X_section18[a].csv) ---

@pytest.mark.parametrize("form", ["9.3", "9.4", "9.5"])
def test_section_18_has_every_printed_row_once_in_order(form):
    rows = hmis.form_rows(form, "18")
    assert len(rows) == 295 and [int(r["row"]) for r in rows] == list(range(1, 296))
    sns = [int(r["sn"]) for r in rows]
    assert sorted(set(sns)) == list(range(1, 294))
    assert sorted(n for n in set(sns) if sns.count(n) > 1) == [164, 165]  # each form prints these two numbers twice
    assert [g.split(".")[0] for g in dict.fromkeys(r["group"] for r in rows)] == list("ABCDEFGHIJKLMNOPQRSTU")
    assert all(ICD11.fullmatch(r["icd11"]) for r in rows if r["icd11"])
    assert {r["only"] for r in rows} <= {"", "Female", "Male"}
    assert [r["sn"] for r in rows if r["only"] == "Male"] == ["039", "044", "055", "166"]


@pytest.mark.parametrize("form", ["9.3", "9.4", "9.5"])
def test_printed_slips_are_kept_and_explained(form):
    odd = {r["sn"]: (r["icd11_printed"], r["icd11"]) for r in hmis.form_rows(form, "18") if r["icd11_printed"] != r["icd11"]}
    assert odd == {"033": ("029", ""), "070": ("1GOO", "1G00"), "088": ("CAOA", "CA0A"), "253": ("DB10.", "DB10"),
                   "254": ("DC12.", "DC12"), "255": ("DC11.", "DC11"), "256": ("DZD5", "")}
    assert all(r["note"] for r in hmis.form_rows(form, "18") if r["sn"] in odd)


def test_the_government_forms_share_one_list_that_differs_from_hmis_9_5_in_four_rows():
    key = lambda r: (r["sn"], r["icd11_printed"], r["name"], r["group"], r["only"])  # noqa: E731
    assert [key(r) for r in hmis.form_rows("9.3")] == [key(r) for r in hmis.form_rows("9.4")]
    differ = {a["sn"]: (a["icd11"], a["name"], b["icd11"], b["name"])
              for a, b in zip(hmis.form_rows("9.4"), hmis.form_rows("9.5")) if key(a) != key(b)}
    assert differ == {
        "178": ("6A00", "Intellectual Disability", "6A00", "Mental retardation"),
        "186": ("2C77", "Cervical/ uteri cancer", "2C77", "Cervical/ uterine cancer"),
        "217": ("PA9Z", "Drowning", "MB4D", "Headache"),
        "221": ("ND56", "Cut Injuries", "MD81.4", "Abdominal Pain"),
    }


def test_two_rows_of_the_first_hmis_9_5_list_are_corrected_from_the_printed_form():
    """R8c read GA0Z as GA02 and missed the shaded male column of row 043; both official copies print it so."""
    row = {r["sn"]: r for r in hmis.form_rows("9.5")}
    assert (row["054"]["icd11"], row["054"]["only"]) == ("GA0Z", "Female")
    assert row["043"]["only"] == "Female"
    assert hmis.rows_for("GA02") == []


def test_section_18a_as_printed_on_each_form():
    numbers = {f: [r["sn"] for r in hmis.form_rows(f, "18a")] for f in hmis.FORMS}
    assert numbers["9.5"] == [str(n) for n in range(1, 101)]
    government = [str(n) for n in range(1, 100) if n not in (34, 52, 69)]
    for form in ("9.3", "9.4"):
        assert [n for n in numbers[form] if n] == government  # 34, 69 and 100 are not on these forms
        unnumbered = [r for r in hmis.form_rows(form, "18a") if not r["sn"]]
        assert [(r["icd11"], r["name"]) for r in unnumbered] == [("JA60.0", "Hypermesis Gravidraum")]
        assert unnumbered[0]["note"] == "printed without a serial number"
    for form in hmis.FORMS:
        rows = hmis.form_rows(form, "18a")
        assert all(ICD11.fullmatch(r["icd11"]) and r["icd11"] == r["icd11_printed"] for r in rows)
        assert {r["only"] for r in rows} == {""}
    under = {r["sn"]: r["group"] for r in hmis.form_rows("9.5", "18a")}
    assert under["40"] == "D. Gastrointestinal Emergencies"  # 9.5 prints no "E." title; its rows 40-44 sit under D
    assert {r["sn"]: r["group"] for r in hmis.form_rows("9.4", "18a")}["40"] == "E. Genitourinary Emergencies"


def test_a_code_finds_its_row_on_the_chosen_form_and_section():
    assert [r["name"] for r in hmis.rows_for("PA9Z", "9.4")] == ["Drowning"]
    assert hmis.rows_for("PA9Z", "9.5") == []
    assert [r["sn"] for r in hmis.rows_for("NE61", "9.4", "18a")] == ["86", "87", "88"]
    assert hmis.rows_for("KB06", "9.3", "18a") == [] and [r["sn"] for r in hmis.rows_for("KB06", "9.5", "18a")] == ["100"]
    with pytest.raises(ValueError):
        hmis.form_rows("9.9")


# --- the HMIS register setting on a form ---

def test_the_hmis_register_setting_is_kept_checked_and_travels_with_the_form():
    form = builder.blank(label="SAMPLE Emergency")
    assert form["service"] == ""
    form["service"] = "emergency"
    assert builder.normalize(form)["service"] == "emergency"
    assert builder.normalize({**form, "service": "inpatient"})["service"] == ""


@pytest.fixture
def two_registers(clinic):  # noqa: F811
    owner, _ = accounts.bootstrap(clinic, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "425613"})
    first = deepcopy(builder.workspace(clinic, "first_visit")["definition"])
    # test values for counting by code; no terminology list is implied
    codes = {"Type 2 diabetes": "5A11", "High blood pressure": "BA00", "Asthma": "CA23.32", "Stroke (past)": "8B20"}
    for section in first["sections"]:
        for q in section["concepts"]:
            if q["id"] == "condition":
                q["icd11"] = codes
    draft = builder.save_draft(clinic, first, 0, owner)
    opd = builder.publish(clinic, "first_visit", draft["revision"], owner)["version"]
    emergency = deepcopy(first)
    emergency.update(name="f_sample_emergency", label_en="SAMPLE Emergency visit", service="emergency")
    draft = builder.save_draft(clinic, emergency, 0, owner)
    er = builder.publish(clinic, "f_sample_emergency", draft["revision"], owner)["version"]

    def visit(date, form="first_visit", key=None, sex="Female", dob="1990-01-01", problems=()):
        saved = entries.save(clinic, {
            "form": form, "date": date, "patient_key": key, "form_version": opd if form == "first_visit" else er,
            "values": {"name": "SAMPLE Patient", "sex": sex, "dob": dob},
            "rows": {"conditions": [{"condition": p} for p in problems]}}, actor=owner)
        assert "errors" not in saved, saved
        clinic.commit()
        return saved["patient_key"]

    return clinic, owner, visit


def cell(table, age, part, sex):
    return next(r for r in table if r["age"] == age)[part][sex]


def test_emergency_visits_count_apart_from_outpatients(two_registers):
    con, _, visit = two_registers
    key = visit("2026-11-20", problems=["High blood pressure"])                                    # outpatient
    visit("2026-11-21", "f_sample_emergency", key, problems=["High blood pressure", "Asthma"])  # emergency
    visit("2026-11-22", "f_sample_emergency", sex="Male", dob="1950-01-01", problems=["Stroke (past)"])
    sheet = hmis.month(con, *MANGSIR, form="9.4")
    assert sum(sheet["outpatient_totals"]["all"].values()) == 1
    assert cell(sheet["outpatients"], "20 - 59 Years", "new", "Female") == 1
    assert sum(sheet["emergency_totals"]["all"].values()) == 2
    assert cell(sheet["emergency"], "20 - 59 Years", "all", "Female") == 1
    assert cell(sheet["emergency"], "≥70 Years", "all", "Male") == 1
    assert [r["code"] for r in sheet["morbidity"]] == ["BA00"]
    er = {r["code"]: r for r in sheet["emergency_morbidity"]}
    assert set(er) == {"BA00", "CA23.32", "8B20"}  # the same code is new in each register
    assert [r["name"] for r in er["CA23.32"]["form_rows"]] == ["Bronchial Asthma"]
    assert [r["name"] for r in er["8B20"]["form_rows"]] == ["Cerebrovascular Accidents"] and er["8B20"]["Male"] == 1
    assert er["BA00"]["form_rows"] == []  # hypertension is not on 18a's list
    assert sheet["section18_totals"]["new"]["Female"] == 1 and sheet["emergency_forms"] is True


def test_an_emergency_code_is_new_once_per_patient_in_the_fiscal_year(two_registers):
    con, _, visit = two_registers
    key = visit("2026-10-01", "f_sample_emergency", problems=["Asthma"])  # Asoj, same fiscal year
    visit("2026-11-20", "f_sample_emergency", key, problems=["Asthma"])
    sheet = hmis.month(con, *MANGSIR, form="9.5")
    assert sheet["emergency_morbidity"] == [] and sum(sheet["emergency_totals"]["all"].values()) == 1


def test_changing_the_setting_later_never_moves_an_earlier_visit(two_registers):
    con, owner, visit = two_registers
    visit("2026-11-20", "f_sample_emergency", problems=["Asthma"])
    form = deepcopy(builder.workspace(con, "f_sample_emergency")["definition"])
    form["service"] = ""
    draft = builder.save_draft(con, form, 0, owner)
    builder.publish(con, "f_sample_emergency", draft["revision"], owner)
    sheet = hmis.month(con, *MANGSIR, form="9.4")
    assert sum(sheet["emergency_totals"]["all"].values()) == 1 and sum(sheet["outpatient_totals"]["all"].values()) == 0


def test_each_form_names_itself_and_only_hospitals_have_the_emergency_table(two_registers):
    con, _, _ = two_registers
    for form, table in (("9.3", False), ("9.4", True), ("9.5", True)):
        sheet = hmis.month(con, *MANGSIR, form=form)
        assert sheet["form_id"] == form and sheet["form"].startswith(f"HMIS {form} ") and "2082/83" in sheet["form"]
        assert sheet["emergency_table"] is table
    assert hmis.month(con, *MANGSIR)["form_id"] == "9.5"
    with pytest.raises(ValueError):
        hmis.month(con, *MANGSIR, form="9.1")


def test_without_an_emergency_form_every_visit_stays_an_outpatient_visit(clinic):  # noqa: F811
    sheet = hmis.month(clinic, *MANGSIR, form="9.4")
    assert sheet["emergency_forms"] is False and sheet["emergency_morbidity"] == []


@pytest.mark.parametrize("width", [1280, 390])
def test_a_doctor_makes_the_hospital_sheet_with_the_emergency_tables(tmp_path, width):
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
        expected = hmis.month(con, 2077, 11, form="9.4")  # Phagun 2077: the made-up clinic's first visits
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
                page.get_by_label("HMIS form").select_option("9.4")
                page.get_by_label("Nepali year").select_option("2077")
                page.get_by_label("Nepali month").select_option("11")
                page.get_by_role("button", name="Make the HMIS sheet").click()
                table = page.locator("table").filter(has_text="HMIS 9.4, page 1: New Clients Served")
                table.wait_for()
                assert table.locator("tr.total td").nth(1).inner_text().strip() == str(expected["outpatient_totals"]["new"]["Female"])
                sheet = page.locator(".hmis-sheet")
                assert page.locator("table").filter(has_text="Emergency Services, Total Clients Served").count() == 1
                assert "section 18a" in sheet.inner_text() and "No form is marked as an Emergency service" in sheet.inner_text()
                assert "null" not in sheet.inner_text() and "undefined" not in sheet.inner_text()
                page.screenshot(path=str(tmp_path / f"hmis94-{width}.png"), full_page=True)
                page.get_by_label("HMIS form").select_option("9.3")
                page.get_by_role("button", name="Make the HMIS sheet").click()
                page.locator("table").filter(has_text="HMIS 9.3, page 1: Total Clients Served").wait_for()
                assert page.locator("table").filter(has_text="Emergency Services, Total Clients Served").count() == 0
                assert "referred in" in sheet.inner_text()
                if width == 390:  # nothing wider than the phone screen except inside the scrolling tables
                    assert page.evaluate("document.documentElement.scrollWidth") <= 392
                page.screenshot(path=str(tmp_path / f"hmis93-{width}.png"), full_page=True)
                browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()
