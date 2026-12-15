"""R8g: the emergency service register (HMIS 8.3, printed 2082/83) as a library form, marked as the emergency register
so its visits count under Emergency Services and section 18a of the HMIS sheet (R8e). Made-up patients only."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from register import accounts, builder, entries, hmis
from test_production_builder import clinic  # noqa: F401

pytestmark = pytest.mark.directive("33")
LIBRARY = Path(__file__).resolve().parents[1] / "forms/library/emergency_service_register.aangan.form.v1.json"
MANGSIR = (2083, 8)


def package():
    return json.loads(LIBRARY.read_text(encoding="utf-8"))


def questions(form):
    return [c for s in form["sections"] for c in s["concepts"]]


def test_the_register_columns_in_their_order_with_their_own_code_lists():
    form = package()["form"]
    assert form["service"] == "emergency" and form["kind"] == "visit"
    assert [c["name_en"] for c in questions(form)] == [
        "Time of registration (AM/PM)", "Caste/Ethnicity code", "Guardian: name", "Guardian: contact number",
        "Source of admission", "Referred in: name of health facility",
        "Signs and symptoms (main complaints on admission)", "Brought dead", "Investigations", "Diagnosis",
        "Treatment / medicines prescribed", "Observation",
        "Other health problem",  # column 23: the clinic's shared health-problem question, coded once by the owner
        "Date of discharge", "Time of discharge (AM/PM)", "Outcome code", "If died: immediate cause",
        "If died: underlying cause", "Cost exemption", "Total cost exempted", "Cost exemption code",
        "Gender violence", "Police case"]
    by = {c["id"]: c for c in questions(form)}
    assert by["q_er_caste"]["answers"] == ["Dalit (1)", "Janajati (2)", "Madhesi (3)", "Muslim (4)",
                                           "Brahman/Chhetri (5)", "Other (6)"]
    assert by["q_er_outcome"]["answers"] == ["Recovered (1)", "Stable (2)", "Referred (3)", "DOR/LAMA/DAMA (4)",
                                             "Absconded (5)", "Admitted (6)", "Death (7)"]
    assert by["q_er_exemption_code"]["answers"] == ["Destitute (1)", "Poor (2)", "Disabled (3)",
                                                    "Senior citizen >60 years (4)", "FCHV (5)", "Others (6)"]
    assert all(set(c.get("answers_ne", {})) == set(c["answers"]) for c in questions(form)
               if c["datatype"] == "Coded" and c["id"] != "condition")
    assert by["q_er_cause_immediate"]["show_if"]["conditions"][0]["value"] == "Death (7)"


def test_nothing_is_pre_coded():
    for c in questions(package()["form"]):
        assert not c.get("icd10") and not c.get("icd11") and not c.get("loinc"), c["id"]


def test_the_register_does_not_ask_again_what_the_patient_register_holds():
    ids = {c["id"] for c in questions(package()["form"])}
    assert not ids & {"name", "first_name", "last_name", "national_id", "sex", "dob", "age_stated", "district",
                      "municipality", "ward", "tole"}


def test_an_emergency_register_visit_counts_in_section_18a(clinic):  # noqa: F811
    owner, _ = accounts.bootstrap(clinic, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "425613"})
    draft = builder.import_form(clinic, package(), owner)
    form = deepcopy(draft["definition"])
    assert form["service"] == "emergency"
    for c in questions(form):
        if c["id"] == "condition":
            c["icd11"] = {"Asthma": "CA23.32"}  # the owner's own code; a test value only
    saved = builder.save_draft(clinic, form, draft["revision"], owner)
    version = builder.publish(clinic, form["name"], saved["revision"], owner)["version"]
    first = entries.save(clinic, {"form": "first_visit", "date": "2026-11-20", "values": {
        "name": "SAMPLE Patient", "sex": "Female", "dob": "1990-01-01"}}, actor=owner)
    assert "errors" not in first, first
    visit = entries.save(clinic, {
        "form": form["name"], "date": "2026-11-21", "patient_key": first["patient_key"], "form_version": version,
        "values": {"q_er_time": "10:30 PM", "q_er_source": "Self", "q_er_outcome": "Recovered (1)",
                   "q_er_symptoms": "SAMPLE · नमूना"},
        "rows": {"s_er_icd": [{"condition": "Asthma"}]}}, actor=owner)
    assert "errors" not in visit, visit
    clinic.commit()
    sheet = hmis.month(clinic, *MANGSIR, form="9.4")
    assert sum(sheet["emergency_totals"]["all"].values()) == 1
    assert sum(sheet["outpatient_totals"]["all"].values()) == 1  # the first visit only
    rows = {r["code"]: r for r in sheet["emergency_morbidity"]}
    assert rows["CA23.32"]["Female"] == 1 and [r["sn"] for r in rows["CA23.32"]["form_rows"]] == ["3"]
    assert sheet["morbidity"] == []


@pytest.mark.parametrize("width", [1280, 390])
def test_the_owner_adds_the_register_and_an_emergency_visit_reaches_the_hmis_sheet(tmp_path, width):
    import datetime as dt
    import shutil
    import threading
    from http.server import ThreadingHTTPServer
    from fixtures import seed_clinic
    from register import app, bs, db, formdefs, server
    chrome = app.browser() or shutil.which("chromium") or shutil.which("google-chrome")
    if not chrome:
        pytest.skip("no Chrome or Chromium")
    playwright = pytest.importorskip("playwright.sync_api")
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    year, month, _ = bs.to_bs(dt.date.today())
    try:
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.set_default_timeout(10_000)
            page.on("dialog", lambda d: d.accept())
            page.goto(url)
            page.get_by_label("Full name", exact=True).fill("Test Owner")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("New PIN (6 to 12 digits)", exact=True).fill("483027")
            page.get_by_label("Repeat PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Create owner account").click()
            page.goto(url + "/#admin/builder")
            page.get_by_role("button", name="Use these", exact=True).click()
            library = page.get_by_role("region", name="Add from the library")
            item = library.locator(".item", has_text="Emergency service register (HMIS 8.3)")
            item.get_by_role("button").click()
            page.get_by_role("button", name="Form settings").click()
            setting = page.locator("[data-service] select")
            assert setting.input_value() == "emergency"
            page.screenshot(path=str(tmp_path / f"er-builder-{width}.png"), full_page=True)
            with page.expect_response(lambda r: r.url.endswith("/api/admin/builder/publish")) as resp:
                page.get_by_role("button", name="Publish", exact=True).click()
            assert resp.value.json().get("version") == 1
            page.goto(url)
            page.locator("#q").fill("Sita Maharjan")
            page.locator(".r-name").filter(has_text="Sita Maharjan").click()
            page.get_by_role("link", name="+ Emergency service register (HMIS 8.3)", exact=True).click()
            source = page.locator("label.f", has_text="Source of admission")
            source.locator("button.opt", has_text="Referred in").click()
            page.locator("label", has_text="Referred in: name of health facility").locator("input").fill("SAMPLE Health Post")
            page.locator("label.f", has_text="Outcome code").locator("button.opt", has_text="Recovered (1)").click()
            page.screenshot(path=str(tmp_path / f"er-visit-{width}.png"), full_page=True)
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("Emergency service register (HMIS 8.3) · entered by Test Owner").wait_for()
            page.goto(url + "/#reports")
            page.get_by_label("HMIS form").select_option("9.4")
            page.get_by_label("Nepali year").select_option(str(year))
            page.get_by_label("Nepali month").select_option(str(month))
            page.get_by_role("button", name="Make the HMIS sheet").click()
            table = page.locator("table").filter(has_text="Emergency Services, Total Clients Served")
            table.wait_for()
            assert table.locator("tr.total").inner_text().split()[1:3] in (["1", "·"], ["·", "1"])
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        formdefs.load(db.connect(":memory:"))
