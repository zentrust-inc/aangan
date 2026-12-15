"""A7: the three remaining usual forms (Family history, Habits checklist, Diabetes symptoms checklist).

The owner builds each from nothing in the builder, with no code change, and records a visit with it. The same forms
ship as export files in forms/library/ and open from "Add from the library"."""
import json
import os
import re
import shutil
import sys
import threading
from http.server import ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixtures import seed_clinic  # noqa: E402
from register.app import browser as windows_browser
from register import builder, db, entries, formdefs, server  # noqa: E402

CHROME = windows_browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
USUAL_FORMS = {"New patient", "Follow-up visit", "Vitals only"}
TEMPLATE_LABELS = {"Diabetes symptoms checklist", "Family history", "Habits checklist"}
LIBRARY = {t["label_en"]: t["package"] for t in builder.templates()}
TEMPLATES = {label: package for label, package in LIBRARY.items() if label in TEMPLATE_LABELS}


@pytest.fixture
def clinic(tmp_path):
    con = db.connect(str(tmp_path / "register.db"))
    formdefs.load(con)
    try:
        yield con
    finally:
        con.close()
        formdefs.load(db.connect(":memory:"))


def shape(package):
    """A form with its codes replaced by their wording, to compare two builds of the same form."""
    form = package["form"]
    names = {s["set"]: "S:" + s["en"] for s in form["sections"]}
    names |= {q["id"]: "Q:" + q["name_en"] for s in form["sections"] for q in s["concepts"]}
    text = json.dumps({k: form[k] for k in ("label_en", "label_ne", "kind", "sections")}, ensure_ascii=False, sort_keys=True)
    for code in sorted(names, key=len, reverse=True):
        text = text.replace(code, names[code])
    return json.loads(text)


# ---------------------------------------------------------------- the shipped files

def test_the_three_usual_forms_ship_as_data_with_readable_codes():
    assert sorted(TEMPLATES) == ["Diabetes symptoms checklist", "Family history", "Habits checklist"]
    for package in TEMPLATES.values():
        assert package["format"] == "aangan.form.v1"
        text = json.dumps(package, ensure_ascii=False)
        assert not re.search(r'"[fqs]_[0-9a-f]{16,}"', text), "random codes"
        assert "patient_key" not in text and "SAMPLE" not in text
        for s in package["form"]["sections"]:
            assert s["en"] and s["ne"]
            for q in s["concepts"]:
                assert q["name_en"] and q["name_ne"], q["id"]
    js = open(os.path.join(os.path.dirname(builder.__file__), "static", "form-builder.js"), encoding="utf-8").read()
    assert "builderTemplates" not in js  # the forms live in one place only: the data files


def test_every_library_form_opens_as_a_draft_with_sharing_details(clinic):
    assert set(LIBRARY) == USUAL_FORMS | TEMPLATE_LABELS | {"Symptoms by body region", "Discharge summary (Schedule 6)",
                                                            "Referral slip (Referral Directive 2081, Annex 2)",
                                                            "Feedback referral slip (Referral Directive 2081, Annex 3)",
                                                            "Emergency service register (HMIS 8.3)"}
    for label, package in LIBRARY.items():
        form = package["form"]
        metadata = form["metadata"]
        assert metadata["author"] == "Aangan project"
        assert metadata["licence"] == "CC BY 4.0"
        assert metadata["description"]
        if label in USUAL_FORMS:
            assert builder.export_form(clinic, form["name"]) == package
        imported = builder.import_form(clinic, package, "Test Owner")
        draft = imported["definition"]
        assert draft["name"] != form["name"]
        assert imported["revision"] == 1 and draft["metadata"] == metadata
        workspace = builder.workspace(clinic, draft["name"])
        assert workspace["published"] is None
        assert builder.export_form(clinic, draft["name"], use_draft=True)["form"]["metadata"] == metadata


def test_sharing_details_follow_published_versions_and_legacy_imports(clinic):
    old_package = {"format": builder.FORMAT, "form": dict(TEMPLATES["Family history"]["form"])}
    old_package["form"].pop("metadata")
    imported = builder.import_form(clinic, old_package, "Test Owner")
    draft = imported["definition"]
    assert draft["metadata"] == {"author": "", "licence": "CC BY 4.0", "description": ""}
    name = draft["name"]
    original = {"author": "Test Author", "licence": "CC BY-SA 4.0", "description": "Description for sharing."}
    draft["metadata"] = original.copy()
    v1 = builder.save_draft(clinic, draft, imported["revision"], "Test Owner")
    builder.publish(clinic, name, v1["revision"], "Test Owner")
    assert builder.export_form(clinic, name)["form"]["metadata"] == original
    draft["metadata"]["description"] = "A revised description."
    v2 = builder.save_draft(clinic, draft, 0, "Test Owner")
    builder.publish(clinic, name, v2["revision"], "Test Owner")
    assert builder.export_form(clinic, name)["form"]["metadata"] == draft["metadata"]
    builder.restore(clinic, name, 1, "Test Owner")
    assert builder.export_form(clinic, name)["form"]["metadata"] == original


def test_each_usual_form_imports_publishes_and_saves_a_visit(clinic):
    person = entries.save(clinic, {"form": "first_visit", "date": "2026-11-01", "entered_by": "Test user",
                                   "values": {"name": "Fictional patient"}})
    made = {}
    for label, package in TEMPLATES.items():
        draft = builder.import_form(clinic, package, "Test Owner")
        name = draft["definition"]["name"]
        made[label] = builder.publish(clinic, name, draft["revision"], "Test Owner") | {"name": name}
        assert shape(builder.export_form(clinic, name)) == shape(package)  # the round trip is identical

    def visit(label, values, rows=None):
        f = made[label]
        return entries.save(clinic, {"form": f["name"], "form_version": f["version"], "patient_key": person["patient_key"],
                                     "entered_by": "Test Doctor", "date": "2026-12-10", "values": values, "rows": rows or {}})

    assert "required" in visit("Family history", {})["errors"][0]
    rows = {"s_family_relatives": [
        {"q_family_relative": "Mother", "q_family_illnesses": ["Diabetes"], "q_family_onset_age": "52"},
        {"q_family_relative": "Father", "q_family_illnesses": ["Other"], "q_family_illness_other": "Gout", "q_family_died_of_it": "Yes"}]}
    assert "errors" not in visit("Family history", {"q_family_illness_any": "Yes"}, rows)
    assert "errors" not in visit("Family history", {"q_family_illness_any": "No"}, rows)  # rows hidden: not saved

    assert "exclusive" in visit("Habits checklist", {"q_habits": ["Smoking", "None of these"]})["errors"][0]
    assert "errors" not in visit("Habits checklist", {"q_habits": ["Smoking"], "q_smoking_per_day": "10", "q_smoking_years": "15",
                                                       "q_alcohol_detail": "hidden: Alcohol not ticked"})
    assert "errors" not in visit("Diabetes symptoms checklist", {"q_dm_symptoms": ["None of these"], "complaint_duration": "hidden"})

    by_form = {}
    for e in entries.encounters_for(clinic, person["patient_key"]):
        by_form.setdefault(e["form"], []).append(e)
    family = by_form[made["Family history"]["name"]]
    assert sorted(len(e["rows"].get("s_family_relatives", [])) for e in family) == [0, 2]
    habits = by_form[made["Habits checklist"]["name"]][0]["values"]
    assert habits["q_pack_years"] == "7.5" and "q_alcohol_detail" not in habits
    diabetes = by_form[made["Diabetes symptoms checklist"]["name"]][0]["values"]
    assert diabetes == {"q_dm_symptoms": ["None of these"]}


# ---------------------------------------------------------------- in a browser

class Builder:
    def __init__(self, page):
        self.page = page
        self.canvas = page.get_by_label("Form canvas", exact=True)
        self.insp = page.get_by_label("Form properties", exact=True)

    def new_form(self, en, ne):
        p = self.page
        p.get_by_role("link", name="Forms", exact=True).click()
        p.get_by_role("button", name="Create form", exact=True).click()
        p.get_by_label("Form name in English", exact=True).fill(en)
        p.get_by_label("Form name in Nepali", exact=True).fill(ne)
        # a new visit form starts with Vitals; these forms do not ask vitals
        self.canvas.locator(".author-section").first.locator(".author-configure").first.click()
        self.insp.get_by_role("button", name="Remove section", exact=True).click()

    def section(self, en, ne, repeat=False):
        p = self.page
        p.get_by_role("button", name="+ Add section", exact=True).click()
        sec = self.canvas.locator(".author-section.author-selected")
        sec.get_by_label("Section title in English", exact=True).fill(en)
        sec.get_by_label("Section title in Nepali", exact=True).fill(ne)
        if repeat:
            self.canvas.locator(".author-section.author-selected .author-configure").first.click()
            self.insp.get_by_role("checkbox", name="Repeat this section", exact=True).check()
        return sec

    def question(self, en, ne, kind, choices=None, none=None, required=False, unit=None, help_text=None, reuse=False):
        p = self.page
        p.get_by_role("button", name="+ Add question", exact=True).last.click()
        p.get_by_label("Add a question", exact=True).fill(en)
        p.get_by_label("Answer type", exact=True).select_option(kind)
        p.get_by_role("button", name="Add new question", exact=True).click()
        if reuse:
            p.get_by_role("button", name="Use existing: " + en, exact=True).click()
            return self.canvas.locator(".author-field.author-selected")
        if p.get_by_text("A question like this already exists.", exact=False).count():
            p.get_by_role("button", name="Add new question", exact=True).click()
        q = self.canvas.locator(".author-field.author-selected")
        q.get_by_label("Question in Nepali", exact=True).fill(ne)
        if choices:
            self.insp.get_by_label("Choices, one per line", exact=True).fill("\n".join(choices))
        if none:
            self.insp.get_by_label("Choices that clear the others (optional), one per line", exact=True).fill(none)
        if unit:
            self.insp.get_by_label("Unit", exact=True).fill(unit)
        if help_text:
            self.insp.get_by_label("Help text", exact=True).fill(help_text)
        if required:
            self.insp.get_by_role("checkbox", name="Required", exact=True).check()
        return q

    def rule(self, conditions, join="ALL", section=False):
        """conditions: [(earlier question name, comparison value, value)]"""
        p = self.insp
        p.locator("summary", has_text="Show section when" if section else "Show question when").click()
        p.get_by_role("button", name="Add rule", exact=True).click()
        for i, (field, op, value) in enumerate(conditions):
            if i:
                p.get_by_role("button", name="Add condition", exact=True).click()
            row = p.locator(".builder-rules .grid").nth(i)
            row.get_by_label("Earlier question", exact=True).select_option(label=field)
            row.get_by_label("Comparison", exact=True).select_option(op)
            if value is not None:
                p.locator(".builder-rules .grid").nth(i).get_by_label("Value", exact=True).fill(value)
        if join != "ALL":
            p.get_by_label("Match", exact=True).select_option(join)

    def formula(self, text):
        self.insp.get_by_label("Operation", exact=True).select_option("formula")
        self.insp.get_by_label("Formula", exact=True).fill(text)
        return self.insp.locator("p[role=status]").inner_text()

    def save_preview_publish(self, title):
        p = self.page
        p.get_by_role("button", name="Save draft", exact=True).click()
        p.get_by_text("Draft saved.", exact=True).wait_for()
        p.get_by_role("button", name="Preview", exact=True).click()
        p.get_by_role("heading", name="Preview · " + title, exact=True).wait_for()
        p.get_by_role("button", name="Phone width", exact=True).click()
        assert p.locator(".form-preview-phone").is_visible()
        p.get_by_role("button", name="Back to editor", exact=True).click()
        with p.expect_response(lambda r: r.url.endswith("/api/admin/builder/publish")) as resp:
            p.get_by_role("button", name="Publish", exact=True).click()
        out = resp.value.json()
        assert out.get("version") == 1, out


@pytest.mark.skipif(not CHROME, reason="no browser here")
def test_owner_builds_the_three_usual_forms_from_nothing_and_records_visits(tmp_path):
    """Done-when for A7: each form is built in the builder with no code change; the result matches the shipped file."""
    from playwright.sync_api import sync_playwright
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    problems = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.on("dialog", lambda d: d.accept())
            page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
            page.goto(url)
            page.get_by_label("Full name", exact=True).fill("Test Owner")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("New PIN (6 to 12 digits)", exact=True).fill("483027")
            page.get_by_label("Repeat PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Create owner account").click()
            page.get_by_role("link", name="Forms", exact=True).click()
            page.get_by_role("button", name="Use these", exact=True).click()
            b = Builder(page)

            print("1. Family history")
            b.new_form("Family history", "पारिवारिक इतिहास")
            b.section("Family history", "पारिवारिक इतिहास")
            b.question("Illness in parents, brothers, sisters or children", "आमाबुबा, दाजुभाइ, दिदीबहिनी वा छोराछोरीमा रोग",
                       "Coded", ["Yes", "No", "Not known"], required=True)
            b.section("Relatives with an illness", "रोग भएका नातेदार", repeat=True)
            b.rule([("Illness in parents, brothers, sisters or children", "is", "Yes")], section=True)
            b.question("Relative", "नातेदार", "Coded",
                       ["Father", "Mother", "Brother", "Sister", "Son", "Daughter", "Grandparent", "Other relative"], required=True)
            b.question("Illnesses", "रोगहरू", "Multi",
                       ["Diabetes", "High blood pressure", "Heart disease", "Stroke", "Kidney disease", "Cancer",
                        "Asthma", "Thyroid disease", "Mental illness", "Other"], required=True)
            b.question("Other illness or details", "अन्य रोग वा विवरण", "Text")
            b.question("Age when it started", "सुरु हुँदाको उमेर", "Numeric", unit="years")
            b.question("Died of it", "यसैबाट मृत्यु", "YesNo")
            b.save_preview_publish("Family history")
            b.new_form("Habits checklist", "बानीको सूची")
            b.section("Habits", "बानी")
            b.question("Habits", "बानीहरू", "Multi",
                       ["Smoking", "Chewing tobacco", "Alcohol", "Betel nut", "None of these"],
                       none="None of these", required=True, help_text="Cigarettes, bidi, hookah; khaini, surti, gutkha")
            b.question("Cigarettes or bidis a day", "दिनको चुरोट वा बिँडी", "Numeric")
            b.rule([("Habits", "has_any", "Smoking")])
            b.question("Years of smoking", "धूम्रपान गरेको वर्ष", "Numeric", unit="years")
            b.rule([("Habits", "has_any", "Smoking")])
            b.question("Pack-years", "प्याक-वर्ष", "Calculated")
            assert "Blank if any of them is blank" in b.formula("round({Cigarettes or bidis a day} / 20 * {Years of smoking}, 1)")
            b.rule([("Habits", "has_any", "Smoking")])
            b.question("Chewing tobacco: what and how often", "सुर्ती: के र कति पटक", "Text")
            b.rule([("Habits", "has_any", "Chewing tobacco")])
            b.question("Alcohol: what and how much", "मदिरा: के र कति", "Text")
            b.rule([("Habits", "has_any", "Alcohol")])
            b.question("Stopped a habit", "छोडेको बानी", "Text", help_text="Which, and when")
            b.save_preview_publish("Habits checklist")
            b.new_form("Diabetes symptoms checklist", "मधुमेहका लक्षणहरूको सूची")
            b.section("Symptoms", "लक्षणहरू")
            b.question("Symptoms reported", "बताइएका लक्षण", "Multi",
                       ["Increased thirst", "Passing urine often", "Passing urine at night", "Weight loss without trying",
                        "Increased hunger", "Tiredness", "Blurred vision", "Slow-healing wounds",
                        "Tingling or numbness in hands or feet", "Itching or infections in the genital area", "None of these"],
                       none="None of these", required=True)
            b.question("Since when", "कहिलेदेखि", "Text", reuse=True)
            b.rule([("Symptoms reported", "filled", None), ("Symptoms reported", "has_none", "None of these")])
            b.question("Other symptoms or details", "अन्य लक्षण वा विवरण", "Text", help_text="In the patient's words")
            b.save_preview_publish("Diabetes symptoms checklist")

            # ---- visits
            def open_patient():
                page.goto(url)
                page.locator("#q").fill("Sita Maharjan")
                page.locator(".r-name").filter(has_text="Sita Maharjan").click()

            def visit_text(title):
                page.get_by_text(title + " · entered by Test Owner").wait_for()
                return page.locator(".enc", has_text=title + " · entered by").first.inner_text()
            open_patient()
            page.get_by_role("link", name="+ Family history", exact=True).click()
            assert page.get_by_text("Relatives with an illness").count() == 0 or not page.get_by_text("Relatives with an illness").first.is_visible()
            page.get_by_role("button", name="Save", exact=True).click()
            page.wait_for_timeout(600)
            page.locator(".choice").first.locator("button.opt", has_text="Yes").click()
            for i, (rel, ills, age, other) in enumerate([("Mother", ["Diabetes", "High blood pressure"], "52", ""),
                                                          ("Father", ["Stroke", "Other"], "61", "Gout")]):
                page.get_by_role("button", name="Add row").click()
                row = page.locator(".form-repeat-row").nth(i)
                row.locator(".choice").first.locator("button.opt", has_text=rel).click()
                for ill in ills:
                    row.get_by_label(ill, exact=True).check()
                row.locator("label", has_text="Age when it started").locator("input").fill(age)
                if other:
                    row.locator("label", has_text="Other illness").locator("input").fill(other)
            page.locator(".form-repeat-row").nth(1).locator("button.opt", has_text="Yes").click()
            page.get_by_role("button", name="Save", exact=True).click()
            t = visit_text("Family history")
            for needed in ["Mother", "Diabetes", "52", "Father", "Gout", "61"]:
                if needed not in t:
                    problems.append(f"Family history visit lacks {needed!r}")
            open_patient()
            page.get_by_role("link", name="+ Habits checklist", exact=True).click()
            if page.locator("label", has_text="Cigarettes or bidis a day").first.is_visible():
                problems.append("smoking follow-ups visible before Smoking is ticked")
            page.get_by_label("Smoking", exact=True).check()
            page.get_by_label("Alcohol", exact=True).check()
            page.locator("label", has_text="Cigarettes or bidis a day").locator("input").fill("10")
            page.locator("label", has_text="Years of smoking").locator("input").fill("15")
            out = page.locator("output").first.inner_text()
            if out != "7.5":
                problems.append(f"pack-years shown {out!r}, expected 7.5")
            page.locator("label", has_text="Alcohol: what").locator("input").fill("Raksi, twice a week")
            if page.locator("label", has_text="Chewing tobacco: what").first.is_visible():
                problems.append("chewing follow-up visible though not ticked")
            page.get_by_role("button", name="Save", exact=True).click()
            t = visit_text("Habits checklist")
            for needed in ["Smoking", "Alcohol", "10", "15", "7.5", "Raksi"]:
                if needed not in t:
                    problems.append(f"Habits visit lacks {needed!r}")
            open_patient()
            page.get_by_role("link", name="+ Diabetes symptoms checklist", exact=True).click()
            if page.locator("label", has_text="Since when").first.is_visible():
                problems.append("Since when visible with nothing ticked")
            page.get_by_label("Increased thirst", exact=True).check()
            since = page.locator("label", has_text="Since when")
            if not since.first.is_visible():
                problems.append("Since when hidden after a symptom is ticked")
            page.get_by_label("None of these", exact=True).check()
            ticked = [l for l in ["Increased thirst", "None of these"] if page.get_by_label(l, exact=True).is_checked()]
            if ticked != ["None of these"]:
                problems.append("None of these did not clear the other ticks")
            if since.first.is_visible():
                problems.append("Since when still shown with None of these")
            page.get_by_label("Increased thirst", exact=True).check()
            page.get_by_label("Passing urine at night", exact=True).check()
            if page.get_by_label("None of these", exact=True).is_checked():
                problems.append("ticking a symptom did not clear None of these")
            since.locator("input").first.fill("3 months")
            page.get_by_role("button", name="Save", exact=True).click()
            t = visit_text("Diabetes symptoms checklist")
            for needed in ["Increased thirst", "Passing urine at night", "3 months"]:
                if needed not in t:
                    problems.append(f"Diabetes visit lacks {needed!r}")

            # edit the family history visit: rows come back
            fam = page.locator(".enc", has_text="Family history · entered by").first
            edit = fam.get_by_role("link", name="Edit")
            if edit.count():
                edit.first.click()
                page.get_by_role("button", name="Save", exact=True).wait_for()
                page.wait_for_timeout(800)
                rows = page.locator(".form-repeat-row").count()
                if rows != 2:
                    problems.append(f"Family history edit shows {rows} rows, expected 2")
            else:
                problems.append("no Edit link on the Family history visit")

            browser.close()
        built = {f["label_en"]: builder.export_form(con, f["name"]) for f in formdefs.forms_list() if f["label_en"] in TEMPLATES}
        for label, package in TEMPLATES.items():
            assert shape(built[label]) == shape(package), label + " differs from the shipped file"
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        formdefs.load(db.connect(":memory:"))
    assert problems == []


@pytest.mark.skipif(not CHROME, reason="no browser here")
def test_offline_library_and_shared_file_imports_open_drafts(tmp_path):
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
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
            page.set_default_timeout(10_000)
            page.on("dialog", lambda d: d.accept())
            page.goto(url)
            page.get_by_label("Full name", exact=True).fill("Test Owner")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("New PIN (6 to 12 digits)", exact=True).fill("483027")
            page.get_by_label("Repeat PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Create owner account").click()
            page.get_by_role("link", name="Forms", exact=True).click()
            page.get_by_role("button", name="Use these", exact=True).click()
            library = page.get_by_role("region", name="Add from the library")
            library.wait_for()
            habits = library.locator(".item", has_text="Habits checklist")
            assert library.get_by_role("button").count() == 11  # incl. the Schedule 6 discharge summary, the referral slips and HMIS 8.3
            assert "Aangan project · CC BY 4.0" in habits.inner_text()
            assert "smoking pack-years" in habits.inner_text()
            library.screenshot(path=tmp_path / "form-library-desktop.png")
            page.set_viewport_size({"width": 390, "height": 844})
            library.screenshot(path=tmp_path / "form-library-phone.png")
            habits.get_by_role("button", name="Import Habits checklist as draft").click()
            page.get_by_text("Sharing details", exact=True).click()
            assert page.get_by_label("Author", exact=True).input_value() == "Aangan project"
            assert page.get_by_label("Licence", exact=True).input_value() == "CC BY 4.0"
            page.get_by_label("Description", exact=True).fill("Test description for export.")
            with page.expect_download() as downloaded:
                page.get_by_role("button", name="Export definition").click()
            with downloaded.value.path().open(encoding="utf-8") as f:
                package = json.load(f)
            assert package["form"]["metadata"]["description"] == "Test description for export."
            page.set_viewport_size({"width": 1280, "height": 900})
            page.get_by_label("Form canvas", exact=True).get_by_role("button", name="Question settings: Pack-years").click()
            assert page.get_by_label("Formula", exact=True).input_value() == \
                "round({Cigarettes or bidis a day} / 20 * {Years of smoking}, 1)"
            with page.expect_response(lambda r: r.url.endswith("/api/admin/builder/publish")) as resp:
                page.get_by_role("button", name="Publish", exact=True).click()
            assert resp.value.json().get("version") == 1
            page.goto(url)
            page.locator("#q").fill("Sita Maharjan")
            page.locator(".r-name").filter(has_text="Sita Maharjan").click()
            page.get_by_role("link", name="+ Habits checklist", exact=True).click()
            page.get_by_label("Smoking", exact=True).check()
            page.locator("label", has_text="Cigarettes or bidis a day").locator("input").fill("20")
            page.locator("label", has_text="Years of smoking").locator("input").fill("3")
            assert page.locator("output").inner_text() == "3"
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("Habits checklist · entered by Test Owner").wait_for()
            page.goto(url + "/#admin/builder")
            upload = page.get_by_role("region", name="Import a form")
            upload.get_by_label("Form definition file").set_input_files({
                "name": "habits.aangan.form.v1.json", "mimeType": "application/json",
                "buffer": json.dumps(package).encode(),
            })
            upload.get_by_text("Test description for export.", exact=True).wait_for()
            assert "Aangan project · CC BY 4.0" in upload.inner_text()
            assert not page.get_by_role("link", name="Edit Habits checklist (imported)", exact=True).count()
            upload.get_by_role("button", name="Import as draft", exact=True).click()
            page.get_by_label("Question in English", exact=True).first.wait_for()
            assert page.get_by_label("Form name in English").input_value() == "Habits checklist (imported)"
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        formdefs.load(db.connect(":memory:"))
