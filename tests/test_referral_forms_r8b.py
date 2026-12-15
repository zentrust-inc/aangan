"""R8b: the referral slip and the feedback referral slip of the Patient Referral National Directive 2081 (Department of
Health Services), Annexes 2 and 3, as library forms. Every field is a question, in the slip's order; the patient's
details print from the register, and the signature and stamp boxes print as lines. Made-up patients only."""
import json
import os
import shutil
import sys
import threading
from http.server import ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from register import accounts, app, builder, db, entries, formdefs, server  # noqa: E402

pytestmark = pytest.mark.directive("Referral Directive 2081, Annexes 2-3")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANNEX_2 = [  # the slip's own fields, in its order (the patient's details come from the register)
    "Referral", "Address of this health institution", "Referral No.", "Department", "Focal person: name",
    "Focal person: contact no.", "Stable or unstable", "BP", "Wt.", "Oxygen saturation", "Neurological status: GCS",
    "Neurological status", "Chief complaints", "Relevant clinical findings", "Provisional diagnosis",
    "Relevant lab findings", "Radiological findings", "Treatment received (medicines, procedures, operation etc.)",
    "Special instructions", "Reasons for referral", "Service to be received: specialist / department",
    "Referrer: name", "Referrer: post", "Referrer: council regd. no.", "Name", "Address", "Focal person name",
    "Contact number", "Person attending the client: name", "Person attending the client: relation", "Counselling",
    "Informed consent attached", "Type of transportation", "Transportation: category", "Name of driver",
    "Driver: contact no.", "Accompanied health professional: name", "Accompanied health professional: contact no.",
    "Referred date", "Referred time"]
ANNEX_3 = [
    "Address", "Contact no.", "Date referred", "Referred from referrer HF", "Received in this facility",
    "Received time", "Medicines", "Procedures / operations", "Investigations / diagnostics", "Final diagnosis",
    "Continuation and additional treatment / services / special instructions if any to be provided",
    "Name", "Address", "Contact person", "Name", "Post / specialty", "Contact no.", "Date", "Time", "Name", "Relation",
    "Level of satisfaction"]


def package(name):
    with open(os.path.join(ROOT, f"forms/library/{name}.aangan.form.v1.json"), encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("name,fields", [("referral_slip", ANNEX_2), ("feedback_referral_slip", ANNEX_3)])
def test_every_field_is_asked_in_the_slips_order_with_nepali(name, fields):
    form = package(name)["form"]
    questions = [q for s in form["sections"] for q in s["concepts"]]
    assert [q["name_en"] for q in questions] == fields
    assert all(q["name_ne"] for q in questions) and all(s["ne"] for s in form["sections"])
    for q in questions:
        if q["answers"]:
            assert set(q.get("answers_ne", {})) == set(q["answers"]), q["id"]
    assert form["metadata"]["licence"] == "CC BY 4.0" and "Referral National Directive 2081" in form["metadata"]["description"]


def test_the_slip_keeps_the_directives_choices():
    qs = {q["id"]: q for s in package("referral_slip")["form"]["sections"] for q in s["concepts"]}
    assert qs["q_rf_urgency"]["answers"] == ["Routine", "Urgent", "Emergency"]
    assert qs["q_rf_avpu"]["answers"] == ["Alert", "Responds to verbal stimuli", "Responds to pain", "Unresponsive"]
    assert qs["q_rf_transport"]["answers"] == ["Ambulance", "Others"]
    assert qs["q_rf_weight"]["units"] == "kg" and qs["q_rf_spo2"]["units"] == "%"


def test_the_generator_writes_the_same_files(tmp_path):
    before = {n: package(n) for n in ("referral_slip", "feedback_referral_slip")}
    import runpy
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        runpy.run_path(os.path.join(ROOT, "tools", "make_referral_forms.py"))
    finally:
        os.chdir(cwd)
        formdefs.load(db.connect(":memory:"))
    assert {n: package(n) for n in before} == before


def published(con, name):
    owner = {"id": None, "display_name": "SAMPLE Owner", "role": "owner"}
    draft = builder.import_form(con, package(name), "SAMPLE Owner")["definition"]
    return draft["name"], builder.publish(con, draft["name"], 1, owner)["version"]


@pytest.mark.directive("21")
def test_a_clinic_imports_both_and_records_a_referral_and_its_feedback(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    try:
        slip, slip_v = published(con, "referral_slip")
        back, back_v = published(con, "feedback_referral_slip")
        first = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": "SAMPLE Doctor",
                                   "values": {"name": "SAMPLE Asha Gurung"}})
        base = {"date": "2026-12-15", "entered_by": "SAMPLE Doctor", "patient_key": first["patient_key"]}
        assert entries.save(con, {**base, "form": slip, "form_version": slip_v, "values": {}})["errors"]
        made = entries.save(con, {**base, "form": slip, "form_version": slip_v, "values": {
            "q_rf_urgency": "Urgent", "q_rf_diagnosis": "SAMPLE provisional diagnosis",
            "q_rf_reasons": "SAMPLE reason", "q_rf_referrer": "SAMPLE Doctor", "q_rf_to_name": "SAMPLE Hospital",
            "q_rf_referred_on": "2026-12-15", "q_rf_weight": "52", "q_rf_avpu": "Alert"}})
        assert not made.get("errors"), made
        fed = entries.save(con, {**base, "form": back, "form_version": back_v, "values": {
            "q_rb_received_on": "2026-12-15", "q_rb_diagnosis": "SAMPLE final diagnosis",
            "q_rb_to_name": "SAMPLE Clinic", "q_rb_by_name": "SAMPLE Doctor", "q_rb_by_date": "2026-12-16"}})
        assert not fed.get("errors"), fed
        con.commit()
        saved = {r["concept"]: r["value"] for r in con.execute(
            "SELECT concept, value FROM entries WHERE encounter_id=? AND voided=0", (made["encounter_id"],))}
        assert saved["q_rf_urgency"] == "Urgent" and saved["q_rf_to_name"] == "SAMPLE Hospital"
    finally:
        con.close()
        formdefs.load(db.connect(":memory:"))


BROWSER = app.browser() or shutil.which("chromium") or shutil.which("google-chrome")


@pytest.mark.skipif(not BROWSER, reason="no Chrome or Chromium")
@pytest.mark.parametrize("width", [1280, 390])
def test_the_referral_slip_prints_with_the_patients_details_and_lines_to_sign(tmp_path, width):
    playwright = pytest.importorskip("playwright.sync_api")
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    pages = {}
    try:
        first = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": "SAMPLE Owner", "values": {
            "name": "SAMPLE Asha Gurung", "dob": "1980-04-13", "sex": "Female", "mobile": "9800000000",
            "address_text": "SAMPLE Tole, Ward 3"}})
        for name, values in (("referral_slip", {
                "q_rf_urgency": "Emergency", "q_rf_diagnosis": "SAMPLE provisional diagnosis", "q_rf_reasons": "SAMPLE reason",
                "q_rf_referrer": "SAMPLE Owner", "q_rf_to_name": "SAMPLE Hospital", "q_rf_referred_on": "2026-12-15"}),
                ("feedback_referral_slip", {"q_rb_received_on": "2026-12-15", "q_rb_diagnosis": "SAMPLE final diagnosis",
                                            "q_rb_to_name": "SAMPLE Clinic", "q_rb_by_name": "SAMPLE Owner",
                                            "q_rb_by_date": "2026-12-16"})):
            draft = builder.import_form(con, package(name), "SAMPLE Owner")["definition"]
            version = builder.publish(con, draft["name"], 1, owner)["version"]
            made = entries.save(con, {"form": draft["name"], "date": "2026-12-15", "entered_by": "SAMPLE Owner",
                                      "form_version": version, "patient_key": first["patient_key"], "values": values})
            assert not made.get("errors"), made
            pages[name] = made["encounter_id"]
        con.commit()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{httpd.server_port}"
        try:
            with playwright.sync_playwright() as p:
                browser = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.set_default_timeout(10_000)
                page.goto(url)
                page.get_by_label("Username", exact=True).fill("owner")
                page.get_by_label("PIN", exact=True).fill("483027")
                page.get_by_role("button", name="Sign in", exact=True).click()
                page.locator("#q").wait_for()
                expected = {"referral_slip": ("Referrer: signature", "Stamp / signature of focal person", "Emergency",
                                              "SAMPLE Hospital"),
                            "feedback_referral_slip": ("Person referring back: signature", "Client attending person: signature",
                                                       "Stamp / seal of the referring institution", "SAMPLE final diagnosis")}
                for name, eid in pages.items():
                    page.goto(f"{url}/#print/{first['patient_id']}/{eid}")
                    page.reload()
                    page.locator(".vpage").first.wait_for()
                    text = page.locator(".vpage").inner_text()
                    for word in ("Age", "46 years", "Address", "SAMPLE Tole, Ward 3", "Phone", "9800000000", *expected[name]):
                        assert word in text, (name, word)
                    page.emulate_media(media="print")
                    page.screenshot(path=tmp_path / f"{name}-{width}.png", full_page=True)
                    page.emulate_media(media="screen")
                browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()
    finally:
        con.close()
        formdefs.load(db.connect(":memory:"))
