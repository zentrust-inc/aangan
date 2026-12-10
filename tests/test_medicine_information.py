"""The optional NHS reference opens locally and never becomes a patient entry."""
import datetime as dt
import json
import re
import shutil
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from fixtures import seed_clinic
from register import accounts, db, entries, server


CATALOG = Path(__file__).resolve().parents[1] / "register/static/nhs-medicines.json"


def test_bundled_medicine_articles_have_source_paths_dates_and_valid_aliases():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    assert dt.date.fromisoformat(catalog["copied_on"])
    articles = catalog["articles"]
    assert "amlodipine" in articles
    assert "s-amlodipine" not in articles and "s-amlodipine" not in catalog["aliases"]
    for alias, key in catalog["aliases"].items():
        assert alias == alias.strip().lower() and alias not in articles and key in articles
    for name, match_by_form in catalog["form_articles"].items():
        assert name == name.strip().lower()
        for form, key in match_by_form.items():
            assert form in articles[key]["forms"]
    for article in articles.values():
        assert re.fullmatch(r"[a-z0-9-]+/(?:[a-z0-9-]+/)?(?:about-[a-z0-9-]+/)?", article["path"])
        assert article["title"].strip()
        assert article["paragraphs"] and all(p.strip() for p in article["paragraphs"])
        assert all(form.strip().lower() == form for form in article.get("forms", []))


def test_doctor_opens_medicine_reference_with_network_blocked(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
    if not chrome:
        pytest.skip("no browser here")
    path = str(tmp_path / "register.db")
    person = seed_clinic(path)["sita"]
    con = db.connect(path)
    result = entries.save(con, {"form": "follow_up", "date": "2022-04-01", "entered_by": "Test doctor",
                                "patient_key": person["key"], "values": {},
                                "rows": {"medicines": [{"medicine": "Amlodipine 5 mg tablet"}]}})
    assert not result.get("errors"), result
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "pin": "160285", "role": "doctor"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{httpd.server_port}"
    outside = []
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)

            def isolate(route):
                if route.request.url.startswith(origin + "/"):
                    route.continue_()
                else:
                    outside.append(route.request.url)
                    route.abort()

            page.route("**/*", isolate)
            page.goto(f"{origin}/#p/{person['id']}")
            page.get_by_label("Username", exact=True).fill("doctor")
            page.get_by_label("PIN", exact=True).fill("160285")
            page.get_by_role("button", name="Sign in", exact=True).click()
            panel = page.locator("details.nhs-medicine")
            panel.wait_for()
            assert panel.get_attribute("open") is None
            with page.expect_request(lambda r: r.url == origin + "/nhs-medicines.json"):
                panel.locator("summary").click()
            catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
            panel.get_by_text(catalog["articles"]["amlodipine"]["paragraphs"][0], exact=True).wait_for()
            cite = panel.get_by_role("link", name="Information from the NHS website")
            assert cite.get_attribute("href") == "https://www.nhs.uk/medicines/amlodipine/"
            assert "noreferrer" in cite.get_attribute("rel")
            panel.get_by_role("link", name="Open Government Licence v3.0").wait_for()
            panel.screenshot(path=tmp_path / "medicine-information-desktop.png")
            page.set_viewport_size({"width": 390, "height": 844})
            panel.screenshot(path=tmp_path / "medicine-information-phone.png")

            page.goto(f"{origin}/#visit/{person['id']}/follow_up")
            drug = page.get_by_placeholder("brand or generic name")
            drug.fill("s-amlodipine 5 mg tablet")
            panel.locator("summary").click()
            panel.get_by_text("No NHS article is bundled for this medicine.").wait_for()
            drug.fill("metformin sr")
            assert panel.get_attribute("open") is None
            panel.locator("summary").click()
            panel.get_by_role("heading", name="Metformin", exact=True).wait_for()
            drug.fill("folic acid 5 mg tablet")
            panel.locator("summary").click()
            panel.get_by_role("heading", name="Folic acid", exact=True).wait_for()
            drug.fill("nystatin")
            panel.locator("summary").click()
            panel.get_by_text("No NHS article is bundled for this form of the medicine.").wait_for()
            assert page.get_by_placeholder("1-0-1-0-0").input_value() == ""
            assert len(server.patient(con, person["id"])["medicines"]["history"]) == 1
            assert not outside
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
