"""B1: the printed visit page. Answers only, in the order the visit's form asked them.

The page is drawn from register/static/visit-page.js (visitPageModel), the same file the screens load; here it runs
in Node on visits saved through Aangan's own saving code. Every patient and value is made up."""
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixtures import seed_clinic  # noqa: E402
from register.app import browser as windows_browser
from register import builder, db, entries, formdefs, server  # noqa: E402
from register import dictionary as dic  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CHROME = windows_browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
NODE = shutil.which("node")
TEMPLATES = {t["label_en"]: t["package"] for t in builder.templates()}


@pytest.fixture
def clinic(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    try:
        yield con
    finally:
        con.close()
        formdefs.load(db.connect(":memory:"))


def page(enc, form=None):
    """visitPageModel from visit-page.js, run in Node."""
    script = """
const vm = require("vm"), fs = require("fs");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + ";globalThis.visitPageModel = visitPageModel;", ctx);
const [enc, concepts, form] = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(JSON.stringify(ctx.visitPageModel(enc, { concepts, form, date: (d) => "D:" + d })));
"""
    done = subprocess.run([NODE, "-e", script, str(ROOT / "register/static/visit-page.js")],
                          input=json.dumps([enc, dic.concepts(), form], ensure_ascii=False),
                          capture_output=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def answers(block):
    return [(i["en"], i["text"]) for i in block["items"] if i["kind"] == "answer"]


def publish(con, label):
    draft = builder.import_form(con, TEMPLATES[label], "Test Owner")
    name = draft["definition"]["name"]
    return builder.publish(con, name, draft["revision"], "Test Owner") | {"name": name}


pytestmark = pytest.mark.skipif(not NODE, reason="no Node here")


def test_a_built_in_form_prints_in_its_own_order_with_blanks_left_off(clinic):
    saved = entries.save(clinic, {"form": "first_visit", "date": "2026-12-10", "entered_by": "Test Nurse", "values": {
        "name": "Fictional Patient", "sex": "Female", "address_text": "Made-up Tole", "weight": 61.5, "sbp": 130, "dbp": 80,
        "chief_complaint": "Tiredness", "assessment": "Written by the doctor", "plan": "Come back with the report"},
        "rows": {"medicines": [{"medicine": "Metformin", "medicine_strength": "500 mg", "dose_pattern": "1-0-1-0-0",
                                "dose_unit": "tablet", "food_timing": "After food", "medicine_for": "sugar"}],
                 "allergies": [{"allergen": "Penicillin", "allergy_reaction": "Rash"}]}})
    assert not saved.get("errors"), saved
    enc = entries.encounters_for(clinic, saved["patient_key"])[0]
    assert enc["form_schema"]["version"] == 0  # as installed, frozen when saved with its codes
    m = page(enc, dic.form("first_visit"))
    # every printed answer comes in the form's own order
    asked = [q["id"] for s in dic.form("first_visit")["sections"] for q in s["concepts"]]
    printed = [i["id"] for b in m["blocks"] for i in b.get("items", []) if i["kind"] == "answer"]
    assert printed == sorted(printed, key=asked.index)
    assert printed == ["sex", "address_text", "weight", "sbp", "dbp", "chief_complaint", "assessment", "plan"]
    vitals = next(b for b in m["blocks"] if any(i.get("id") == "weight" for i in b.get("items", [])))
    assert answers(vitals) == [("Weight", "61.5 kg"), ("Systolic BP", "130 mmHg"), ("Diastolic BP", "80 mmHg")]
    # a section asking one question of its own name (Main complaint) prints without a second heading
    assert ("Main complaint", "Tiredness") in answers(next(b for b in m["blocks"] if b.get("untitled")))
    text = json.dumps(m, ensure_ascii=False)
    assert "29463-7" not in text and "8480-6" not in text
    assert "Fictional Patient" not in text  # the name is in the page heading, not repeated
    assert "Height" not in text and "Pulse" not in text  # unanswered questions are left off
    meds = next(b for b in m["blocks"] if b["kind"] == "medicines")
    assert meds["rows"] == [{"medicine": "Metformin", "detail": "500 mg", "take": "1-0-1-0-0 tablet · After food",
                             "for": "sugar", "dates": "", "stopped": "", "source": ""}]
    allergies = next(b for b in m["blocks"] if b["kind"] == "table")
    assert [c["en"] for c in allergies["columns"]] == ["Allergic to", "What happened"]
    assert allergies["rows"] == [["Penicillin", "Rash"]]
    assert m["form"]["en"] == "New patient" and m["entered_by"] == "Test Nurse" and not m["signed_at"]


def test_a_built_form_prints_answers_only_and_keeps_its_wording_after_the_form_changes(clinic):
    person = entries.save(clinic, {"form": "first_visit", "date": "2026-11-01", "entered_by": "Test Nurse",
                                   "values": {"name": "Fictional Patient"}})
    habits, family = publish(clinic, "Habits checklist"), publish(clinic, "Family history")

    def visit(f, values, rows=None):
        r = entries.save(clinic, {"form": f["name"], "form_version": f["version"], "patient_key": person["patient_key"],
                                  "entered_by": "Test Doctor", "date": "2026-12-10", "values": values, "rows": rows or {}})
        assert not r.get("errors"), r
        return next(e for e in entries.encounters_for(clinic, person["patient_key"]) if e["id"] == r["encounter_id"])

    h = visit(habits, {"q_habits": ["Smoking"], "q_smoking_per_day": "10", "q_smoking_years": "15",
                       "q_alcohol_detail": "hidden: Alcohol not ticked"})
    m = page(h)
    flat = [(b["en"], answers(b)) for b in m["blocks"]]
    text = json.dumps(flat, ensure_ascii=False)
    assert "7.5" in text and "hidden" not in text  # calculated pack-years printed; a hidden answer was never saved
    assert [t for _, t in sum((a for _, a in flat), [])][:1] == ["Smoking"]
    # nothing the visit did not record: no warning ranges, limits or flags
    assert not any(w in json.dumps(m) for w in ("warning", "absolute", "high", "low", "normal"))

    f = visit(family, {"q_family_illness_any": "Yes"}, {"s_family_relatives": [
        {"q_family_relative": "Mother", "q_family_illnesses": ["Diabetes"], "q_family_onset_age": "52"},
        {"q_family_relative": "Father", "q_family_illnesses": ["Other"], "q_family_illness_other": "Gout",
         "q_family_died_of_it": "Yes"}]})
    m = page(f)
    table = next(b for b in m["blocks"] if b["kind"] in {"table", "rows"})
    form_order = [q["id"] for s in f["form_schema"]["sections"] if s.get("repeating") for q in s["concepts"]]
    ids = [c["id"] for c in table["columns"]]
    assert ids == [k for k in form_order if k in ids]  # columns in the form's order, answered ones only
    assert len(table["rows"]) == 2 and table["rows"][0][ids.index("q_family_illnesses")] == "Diabetes"

    # reword a question and publish again: the old visit still prints the wording it was asked with
    draft = builder.workspace(clinic, habits["name"])
    definition = draft["definition"]
    for s in definition["sections"]:
        for q in s["concepts"]:
            if q["id"] == "q_habits":
                old_wording, q["name_en"] = q["name_en"], "Habits now (reworded)"
    saved = builder.save_draft(clinic, definition, draft["revision"], "Test Owner")
    assert not saved.get("errors"), saved
    builder.publish(clinic, habits["name"], saved["revision"], "Test Owner")
    again = next(e for e in entries.encounters_for(clinic, person["patient_key"]) if e["id"] == h["id"])
    words = json.dumps(page(again), ensure_ascii=False)
    assert old_wording in words and "reworded" not in words


def test_an_old_visit_prints_every_answer_even_without_its_form():
    enc = {"form": "imported", "date": "2019-06-01", "entered_by": "Excel import",
           "values": {"weight": "70.0", "doctor_note": "Written on paper", "next_visit": "2019-07-01"},
           "rows": {"medicines": [{"medicine": "Amlodipine", "dose_morning": "1", "medicine_stop": "2019-09-01",
                                   "medicine_stop_reason": "Changed"}],
                    "other": [{"legacy_answer": "Sample first row"}, {"legacy_answer": "Sample second row"}]}}
    m = page(enc)
    assert [b["kind"] for b in m["blocks"]] == ["medicines", "table", "section"]
    assert m["blocks"][0]["rows"][0]["take"] == "morning 1" and m["blocks"][0]["rows"][0]["stopped"] == "D:2019-09-01 (Changed)"
    assert m["blocks"][1]["rows"] == [["Sample first row"], ["Sample second row"]]
    printed = dict(answers(m["blocks"][2]))
    assert printed["Weight"] == "70 kg" and printed[dic.concepts()["next_visit"]["name_en"]] == "D:2019-07-01"
    assert m["blocks"][2]["en"] == "Recorded on this visit"


# ---------------------------------------------------------------- in a browser

@pytest.mark.skipif(not CHROME, reason="no browser here")
def test_print_opens_the_visit_page_and_prints_only_the_page(tmp_path):
    from playwright.sync_api import sync_playwright
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            p = browser.new_page()
            p.set_default_timeout(10_000)
            p.goto(url)
            p.get_by_label("Full name", exact=True).fill("Test Owner")
            p.get_by_label("Username", exact=True).fill("owner")
            p.get_by_label("New PIN (6 to 12 digits)", exact=True).fill("483027")
            p.get_by_label("Repeat PIN", exact=True).fill("483027")
            p.get_by_role("button", name="Create owner account").click()
            p.locator("#q").fill("Sita Maharjan")
            p.locator(".r-name").filter(has_text="Sita Maharjan").click()
            p.locator(".enc").filter(has_text="entered by Test Nurse").filter(has_text="New patient").get_by_role("link", name="Print").click()
            page_ = p.locator(".vpage")
            page_.get_by_text("Clinic number", exact=True).wait_for()
            text = page_.inner_text()
            assert "Sita Maharjan" in text and "New patient" in text and "BS)" in text
            assert "61.5 kg" in text and "Teacher" in text and "Kalimati" in text
            assert "Entered by Test Nurse." in text and "Not signed." in text
            assert "Height" not in text  # not answered on this visit
            assert "Sita Maharjan · New patient · 2021-03-02" == p.title()
            p.emulate_media(media="print")
            assert not p.locator("header").is_visible() and not p.locator(".vpage-bar").is_visible()
            assert page_.is_visible()
            p.pdf(path=str(tmp_path / "visit.pdf"))
            assert (tmp_path / "visit.pdf").stat().st_size > 1000
            p.emulate_media(media="screen")
            p.get_by_role("button", name="← Back").click()
            p.locator(".enc").first.wait_for()
            assert "Sita Maharjan ·" not in p.title()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        formdefs.load(db.connect(":memory:"))

def test_public_to_patient_visit_model_omits_official_ids_in_all_layouts():
    values = {"health_id": "SAMPLE-HID", "id_document_type": "Citizenship certificate",
              "id_document_number": "SAMPLE-ID-NUMBER", "payer": "Health insurance"}
    for form in (None, dic.form("first_visit")):
        result = page({"form": "first_visit", "date": "2026-12-01", "values": values,
                       "rows": {"example": [{"id_document_number": "SAMPLE-ROW-ID"}]}}, form)
        rendered = json.dumps(result)
        for field in ("SAMPLE-HID", "SAMPLE-ID-NUMBER", "SAMPLE-ROW-ID", "Citizenship certificate"):
            assert field not in rendered
        assert "Health insurance" in rendered
