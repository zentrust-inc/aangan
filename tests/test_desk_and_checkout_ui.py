"""The desk and the checkout (UI brief, 20 Dec 2026). The desk names its two ways in with words; an open record keeps
the name and clinic number in view with New visit as the one main step; after a save the clinic sees Visit saved with
two honest next steps, and the send screen uses the phone's own Nepali button words."""
import os
import shutil
import threading
from http.server import ThreadingHTTPServer

import pytest

from fixtures import seed_clinic
from register import accounts, db, server
from register.app import browser as windows_browser

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "register", "static")
PAGE = open(os.path.join(STATIC, "index.html"), encoding="utf-8").read()


def test_the_desk_names_its_two_ways_in():
    assert ">New patient <span class=\"ne\">· नयाँ बिरामी</span></button>" in PAGE
    assert ">Abhilekh check-in <span class=\"ne\">· अभिलेख चेक इन</span></button>" in PAGE
    assert ">+</button>" not in PAGE and ">QR</button>" not in PAGE


def test_the_send_screen_uses_the_phones_own_words():
    # the phone's button in Abhilekh reads मेरा कागजातमा थप्नुहोस् ("Add to my papers"); the clinic says the same
    assert "मेरा कागजातमा थप्नुहोस्" in PAGE
    assert "मेरो कागजमा थप्नुहोस्" not in PAGE
    assert "Ready to scan · स्क्यान गर्न तयार" in PAGE
    assert "This screen cannot tell whether the patient added it." in PAGE


def test_checkout_promises_nothing_it_cannot_see():
    start = PAGE.index("function checkoutView(")
    body = PAGE[start:PAGE.index("\n}\n", start)]
    assert "Visit saved" in body and "Print this visit" in body and "Go to Papers to send a copy" in body
    for word in ("delivered", "received", "was sent", "has been sent", "one click"):
        assert word not in body.lower(), word


def test_visit_saved_then_print_or_papers(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = windows_browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
    if not chrome:
        pytest.skip("no browser here")
    dbp = str(tmp_path / "clinic.db")
    people = seed_clinic(dbp)
    con = db.connect(dbp)
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    docs = tmp_path / "docs"
    docs.mkdir()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), docs_dir=str(docs), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    person = next(iter(people.values()))
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page.set_default_timeout(10_000)
            page.goto(url + "/")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.get_by_role("button", name="New patient · नयाँ बिरामी").wait_for()
            page.goto(f"{url}/#p/{person['id']}")
            bar = page.locator(".p-id")
            bar.wait_for()
            assert person["name"] in bar.inner_text() and "Clinic no." in bar.inner_text()
            primary = page.locator(".p-next .btn.primary")
            assert primary.count() == 1
            primary.click()
            page.get_by_role("button", name="Save", exact=True).click()
            page.locator(".checkout").wait_for()
            assert page.locator(".checkout").get_by_role("link", name="Print this visit", exact=False).count() == 1
            page.get_by_role("button", name="Go to Papers to send a copy", exact=False).click()
            assert page.locator("#papers").is_visible()
            page.reload()
            page.locator(".p-id").wait_for()
            assert page.locator(".checkout").count() == 0, "Visit saved shows once, right after the save"
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
