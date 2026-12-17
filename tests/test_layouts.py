"""Printout layouts: the clinic owner's page for one patient across all visits (register/layouts.py, layout-print.js).

The made-up demo clinic is used, answered by the clinic PC's own request handler; the page is drawn by
layoutPrintModel in Node, the same file the screens load. Every patient and value is made up."""
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixtures import seed_clinic  # noqa: E402
from register import accounts, db, demo, formdefs, layouts, server  # noqa: E402
from register.app import browser as windows_browser  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
CHROME = windows_browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")

LAYOUT = {
    "label_en": "Test follow-up sheet", "label_ne": "परीक्षण पाना", "carry": ["height"],
    "blocks": [
        {"type": "text", "en": "Text written by the clinic.", "ne": ""},
        {"type": "table", "en": "Body", "ne": "शरीर", "rows": [
            {"en": "Weight", "code": "weight", "ideal": "50–60", "bold": ">60"},
            {"en": "BMI", "formula": "{weight} / ({height} / 100) ^ 2", "decimals": 1, "bold": {"F": ">25", "M": ">27"},
             "note_en": "Clinic note", "note_ne": "क्लिनिकको टिप्पणी"},
            {"en": "Systolic BP", "code": "sbp", "bold": "90–135"},
        ]},
        {"type": "table", "en": "Sugar", "rows": [{"en": "Fasting glucose", "code": "glucose", "bold": ">126"}]},
        {"type": "table", "en": "Nothing yet", "rows": [{"en": "Insulin", "code": "insulin"}]},
    ],
}


@pytest.fixture
def clinic(tmp_path):
    s = demo.open_demo(str(tmp_path))
    yield s
    s.con.close()


def owner_token(s):
    return json.loads(s.handle("POST", "/api/admin/login", json.dumps({"pin": demo.OWNER_PIN}))["body"])["token"]


def call(s, method, path, body=None, **headers):
    r = s.handle(method, path, json.dumps(body) if body is not None else "", headers=headers)
    return r["status"], json.loads(r["body"] or b"{}")


def model(layout, page):
    """layoutPrintModel from layout-print.js (with visit-form.js's formulas), run in Node."""
    script = """
const vm = require("vm"), fs = require("fs");
const ctx = {};
vm.createContext(ctx);
for (const f of process.argv.slice(1)) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
vm.runInContext("globalThis.layoutPrintModel = layoutPrintModel;", ctx);
const [layout, page] = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(JSON.stringify(ctx.layoutPrintModel(layout, page, { date: (d) => "D:" + d })));
"""
    done = subprocess.run([NODE, "-e", script, str(ROOT / "register/static/visit-form.js"), str(ROOT / "register/static/layout-print.js")],
                          input=json.dumps([layout, page], ensure_ascii=False), capture_output=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def test_owner_saves_exports_imports_and_retires_a_layout(clinic):
    tok = owner_token(clinic)
    status, saved = call(clinic, "POST", "/api/admin/builder/layouts/save", {"layout": LAYOUT, "saved_by": "Test owner"},
                         **{"X-Admin-Token": tok})
    assert status == 200 and saved["version"] == 1, saved
    status, listing = call(clinic, "GET", "/api/admin/builder/layouts", **{"X-Admin-Token": tok})
    assert [x["label_en"] for x in listing["layouts"]] == ["Test follow-up sheet"] and "weight" in listing["codes"]
    status, package = call(clinic, "GET", f"/api/admin/builder/layouts/export/{saved['name']}", **{"X-Admin-Token": tok})
    assert package["format"] == "aangan.layout.v1" and "name" not in package["layout"]
    assert package["layout"]["blocks"][1]["rows"][1]["bold"] == {"F": ">25", "M": ">27"}
    status, again = call(clinic, "POST", "/api/admin/builder/layouts/import", {"package": package, "saved_by": "Test owner"},
                         **{"X-Admin-Token": tok})
    assert status == 200 and again["name"] != saved["name"]
    _, in_use = call(clinic, "GET", "/api/layouts")
    assert sorted(x["label_en"] for x in in_use) == ["Test follow-up sheet", "Test follow-up sheet (imported)"]
    status, retired = call(clinic, "POST", "/api/admin/builder/layouts/retire", {"name": again["name"], "retired": True, "saved_by": "Test owner"},
                           **{"X-Admin-Token": tok})
    assert status == 200 and retired["version"] == 2
    _, in_use = call(clinic, "GET", "/api/layouts")
    assert [x["label_en"] for x in in_use] == ["Test follow-up sheet"]
    versions = clinic.con.execute("SELECT COUNT(*) FROM dict_versions WHERE kind='layout'").fetchone()[0]
    assert versions == 3  # nothing is overwritten or deleted


@pytest.mark.parametrize("change, message", [
    ({"label_en": ""}, "Give the layout a name."),
    ({"blocks": []}, "at least one table or text"),
    ({"carry": ["no_such_code"]}, "Carried values"),
    ({"blocks": [{"type": "table", "rows": [{"en": "X", "code": "no_such_code"}]}]}, "no number question with the code “no_such_code”"),
    ({"blocks": [{"type": "table", "rows": [{"en": "X", "code": "name"}]}]}, "no number question with the code “name”"),
    ({"blocks": [{"type": "table", "rows": [{"en": "X", "code": "weight", "formula": "{weight}"}]}]}, "either a code or a formula"),
    ({"blocks": [{"type": "table", "rows": [{"en": "X", "formula": "{weight} +"}]}]}, "X: The formula ends too early."),
    ({"blocks": [{"type": "table", "rows": [{"en": "X", "code": "weight", "bold": "above 60"}]}]}, "write the bold limit"),
    ({"blocks": [{"type": "table", "rows": [{"en": "X", "code": "weight", "decimals": 7}]}]}, "decimals must be"),
    ({"blocks": [{"type": "picture"}]}, "must be a text or a table"),
])
def test_a_layout_with_a_mistake_is_refused_in_plain_words(clinic, change, message):
    with pytest.raises(ValueError, match=message):
        layouts.save(clinic.con, {**LAYOUT, **change}, "Test owner")


def test_only_the_owner_changes_layouts_and_everyone_signed_in_can_print(clinic):
    owner, owner_session = accounts.bootstrap(clinic.con, {"username": "owner", "display_name": "Test Owner", "pin": "425613",
                                                           "old_pin": demo.OWNER_PIN})
    staff = accounts.create(clinic.con, owner, {"username": "staff", "display_name": "Test Staff", "role": "staff", "pin": "105739"})
    staff_session = accounts._create_session(clinic.con, staff)
    cookie = lambda t: {"Cookie": f"{accounts.COOKIE}={t}"}  # noqa: E731
    status, _ = call(clinic, "POST", "/api/admin/builder/layouts/save", {"layout": LAYOUT}, **cookie(staff_session))
    assert status == 403
    status, saved = call(clinic, "POST", "/api/admin/builder/layouts/save", {"layout": LAYOUT}, **cookie(owner_session))
    assert status == 200, saved
    row = clinic.con.execute("SELECT saved_by FROM dict_versions WHERE kind='layout'").fetchone()
    assert row["saved_by"] == "Test Owner"
    assert clinic.con.execute("SELECT COUNT(*) FROM clinic_audit WHERE action='layout.saved'").fetchone()[0] == 1
    status, in_use = call(clinic, "GET", "/api/layouts", **cookie(staff_session))
    assert status == 200 and [x["label_en"] for x in in_use] == ["Test follow-up sheet"]


def test_layouts_go_to_the_phone_copy(clinic):
    layouts.save(clinic.con, LAYOUT, "Test owner")
    assert [x["label_en"] for x in server.read_api_all(clinic.con)["/api/layouts"]] == ["Test follow-up sheet"]


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_page_shows_excel_and_aangan_values_side_by_side_by_date(clinic):
    page = json.loads(clinic.handle("GET", "/api/patient/1")["body"])  # Sita, made up: female, height only on 12 Feb 2024
    page["labs"] = [r for r in page["labs"] if r["code"] != "weight"] + [{  # an older weight, as from Excel
        "code": "weight", "name": "Weight", "unit": "kg",
        "values": {"2023-12-01": 70.0, **next(r for r in page["labs"] if r["code"] == "weight")["values"]}}]
    page["encounters"].append({"date": "2024-12-01", "values": {"weight": "59.0", "chief_complaint": "made up"}})  # saved in Aangan
    m = model(layouts.normalize(LAYOUT), page)
    assert m["label_en"] == "Test follow-up sheet"
    text, body, sugar = m["blocks"]  # the table with nothing recorded is left off
    assert text == {"kind": "text", "en": "Text written by the clinic.", "ne": ""}
    assert [d["iso"] for d in body["dates"]] == ["2023-12-01", "2024-02-12", "2024-05-14", "2024-11-20", "2024-12-01"]
    assert body["dates"][0]["text"] == "D:2023-12-01"
    weight, bmi, sbp = body["rows"]
    assert [c["text"] for c in weight["cells"]] == ["70", "68", "65.5", "63", "59"]
    assert [c["bold"] for c in weight["cells"]] == [True, True, True, True, False]
    # height 152 is recorded once and carried to later dates; before it was recorded there is no BMI
    assert [c["text"] for c in bmi["cells"]] == ["", "29.4", "28.4", "27.3", "25.5"]
    assert [c["bold"] for c in bmi["cells"]] == [False, True, True, True, True]  # the owner's limit for women
    assert bmi["calculated"] and bmi["note_en"] == "Clinic note"
    assert [c["bold"] for c in sbp["cells"]] == [False, True, True, False, False]  # outside 90–135
    assert body["show_ideal"] and body["show_note"] and weight["ideal"] == "50–60"
    assert not sugar["show_ideal"] and not sugar["show_note"]
    assert [c["text"] for c in sugar["rows"][0]["cells"]] == ["182", "150", "118"]


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_bold_by_sex_age_from_birth_date_and_the_last_visits_only(clinic):
    page = {"patient": {"sex": "पुरुष", "dob": "1970-06-15"},
            "labs": [{"code": "weight", "values": {"2024-06-14": 80, "2024-06-15": 82, "2025-01-01": 84}},
                     {"code": "height", "values": {"2024-06-14": 170}}],
            "encounters": []}
    layout = layouts.normalize({**LAYOUT, "max_visits": 2, "blocks": [{"type": "table", "rows": [
        {"en": "Age", "code": "age"},
        {"en": "BMI", "formula": "{weight} / ({height} / 100) ^ 2", "decimals": 1, "bold": {"F": ">25", "M": ">28.5"}},
        {"en": "Weight", "code": "weight", "bold": {"F": ">60"}}]}]})
    table = model(layout, page)["blocks"][0]
    assert [d["iso"] for d in table["dates"]] == ["2024-06-15", "2025-01-01"]
    age, bmi, weight = table["rows"]
    assert [c["text"] for c in age["cells"]] == ["54", "54"]
    assert [(c["text"], c["bold"]) for c in bmi["cells"]] == [("28.4", False), ("29.1", True)]
    assert not any(c["bold"] for c in weight["cells"])  # a limit set only for women
    page["patient"]["sex"] = ""
    bmi = model(layout, page)["blocks"][0]["rows"][1]
    assert not any(c["bold"] for c in bmi["cells"])  # sex not recorded: a limit by sex is not applied


def test_the_page_names_the_clinic_as_the_author_of_ideals_limits_and_notes():
    html = (ROOT / "register/static/index.html").read_text(encoding="utf-8")
    assert "were written by the clinic, not by Aangan" in html
    assert '<script src="/layout-print.js"></script>' in html
    assert '"/layout-print.js"' in (ROOT / "register/static/sw.js").read_text(encoding="utf-8")


@pytest.mark.skipif(not CHROME, reason="no browser here")
def test_print_button_opens_the_layout_page_and_prints_only_the_page(tmp_path):
    from playwright.sync_api import sync_playwright
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    formdefs.load(con)
    formdefs.choose_start(con, {"choice": "usual", "saved_by": "Test owner"})
    layouts.save(con, LAYOUT, "Test owner")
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
            p.get_by_role("link", name="Print · Test follow-up sheet").click()
            page_ = p.locator(".vpage")
            page_.get_by_text("Clinic number", exact=True).wait_for()
            text = page_.inner_text()
            assert "Sita Maharjan" in text and "Test follow-up sheet" in text and "Text written by the clinic." in text
            assert "Weight" in text and "BS)" in text
            assert "were written by the clinic, not by Aangan" in text
            p.emulate_media(media="print")
            assert not p.locator("header").is_visible() and not p.locator(".vpage-bar").is_visible()
            p.pdf(path=str(tmp_path / "layout.pdf"))
            assert (tmp_path / "layout.pdf").stat().st_size > 1000
            p.emulate_media(media="screen")
            p.goto(url + "/#admin/builder")
            panel = p.locator("section", has=p.get_by_role("heading", name="Printout layouts"))
            panel.get_by_text("Test follow-up sheet").wait_for()
            panel.get_by_role("button", name="Take out of use Test follow-up sheet").click()
            panel.get_by_role("button", name="Bring back Test follow-up sheet").wait_for()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        formdefs.load(db.connect(":memory:"))
