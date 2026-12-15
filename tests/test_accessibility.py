"""Keyboard and display checks for a sample clinic at the Windows target resolution."""
from contextlib import closing
from http.server import ThreadingHTTPServer
import json
import shutil
import threading
import urllib.error
import urllib.request

import pytest

from fixtures import seed_clinic
from register import accounts, app, db, preferences, server

BROWSER = app.browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")


@pytest.fixture
def clinic(tmp_path):
    path = tmp_path / "register.db"
    seed_clinic(path)
    with closing(db.connect(path)) as con:
        accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE owner", "pin": "483027"})
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(
            con, threading.Lock(), str(tmp_path / "documents"), str(path), require_accounts=True))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}"
        finally:
            httpd.shutdown()
            httpd.server_close()


def test_display_preference_rejects_invalid_value_and_reopens_after_save(clinic):
    endpoint = clinic + "/api/display-preferences"
    assert json.loads(urllib.request.urlopen(endpoint).read()) == {"text_size": None}
    headers = {"Origin": clinic, "Content-Type": "application/json"}
    valid = urllib.request.Request(endpoint, b'{"text_size":"large"}', headers)
    assert json.loads(urllib.request.urlopen(valid).read()) == {"ok": True}
    invalid = urllib.request.Request(endpoint, b'{"text_size":["large"]}', headers)
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(invalid)
    assert exc.value.code == 400
    assert json.loads(urllib.request.urlopen(endpoint).read()) == {"text_size": "large"}
    assert preferences.TEXT_SIZES == {"small", "standard", "large"}


def luminance(rgb):
    channels = [int(rgb[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(coefficient * (channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055)**2.4)
               for channel, coefficient in zip(channels, (.2126, .7152, .0722)))


def ratio(first, second):
    dark, light = sorted((luminance(first), luminance(second)))
    return (light + .05) / (dark + .05)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.skipif(not BROWSER, reason="no browser here")
def test_keyboard_and_large_text_on_the_clinic_pc(clinic, theme):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1366, "height": 768}, color_scheme=theme)
        page.set_default_timeout(10_000)
        page.goto(clinic)
        size = page.get_by_label("Text size")
        size.focus()
        size.press("End")
        page.get_by_text("Text size saved.", exact=True).wait_for()
        assert size.input_value() == "large"
        assert page.locator("html").get_attribute("data-text-size") == "large"

        # The setting belongs to the PC even in a second browser profile.
        extra = browser.new_page(viewport={"width": 1366, "height": 768}, color_scheme=theme)
        extra.goto(clinic)
        extra.wait_for_function("() => document.querySelector('#text-size').value === 'large'")
        extra.close()

        username = page.get_by_label("Username", exact=True)
        username.focus()
        page.keyboard.type("owner")
        page.keyboard.press("Tab")
        page.keyboard.type("483027")
        page.keyboard.press("Enter")
        search = page.get_by_role("searchbox", name="Search the register")
        search.wait_for()
        search.focus()
        page.keyboard.type("Sita Maharjan")
        choice = page.get_by_role("button", name="Patient", exact=True)
        choice.wait_for()
        choice.focus()
        page.keyboard.press("Space")
        page.wait_for_function("() => document.activeElement.dataset.searchCategory === 'patient'")
        assert choice.get_attribute("aria-pressed") == "true"
        result = page.locator(".result").first
        result.focus()
        page.keyboard.press("Enter")
        page.locator(".p-name").get_by_text("Sita Maharjan").wait_for()

        def no_sideways_scroll():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        no_sideways_scroll()
        for fragment, locator in (("#reports", page.locator(".report-title")),
                                  ("#sync", page.get_by_role("heading", name="Sync to Google Drive")),
                                  ("#admin/builder", page.get_by_role("button", name="Use these")),
                                  ("#first-day", page.get_by_role("heading", name="Your first day with Aangan"))):
            page.goto(clinic + "/" + fragment)
            locator.wait_for()
            no_sideways_scroll()
        page.goto(clinic + "/#p/1")
        page.locator(".p-name").wait_for()

        page.get_by_role("button", name="Aangan home").focus()
        assert page.evaluate("document.activeElement.matches(':focus-visible') && parseFloat(getComputedStyle(document.activeElement).outlineWidth) >= 2")
        page.keyboard.press("Enter")
        search.wait_for()
        assert page.evaluate("document.activeElement.id") == "q"
        colours = page.evaluate("""() => {
          const style = getComputedStyle(document.querySelector('.wrap'));
          return Object.fromEntries(['fg','bg','muted','card','accent','focus-ring','attention-text','brand-text']
            .map(name => [name, style.getPropertyValue('--' + name).trim()]));
        }""")
        for ink in ("fg", "muted", "accent", "attention-text", "brand-text"):
            for surface in ("bg", "card"):
                assert ratio(colours[ink], colours[surface]) >= 4.5, (theme, ink, surface)
        for surface in ("bg", "card"):
            assert ratio(colours["focus-ring"], colours[surface]) >= 3, (theme, surface)
        browser.close()


@pytest.mark.skipif(not BROWSER, reason="no Chrome or Chromium")
@pytest.mark.parametrize("width", [390, 760, 1280])
def test_top_links_never_cover_the_logo(clinic, width):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": width, "height": 850})
        page.set_default_timeout(10_000)
        page.goto(clinic)
        page.get_by_label("Username", exact=True).fill("owner")
        page.keyboard.press("Tab")
        page.keyboard.type("483027")
        page.keyboard.press("Enter")
        page.get_by_role("searchbox", name="Search the register").fill("Sita Maharjan")
        page.locator(".result").first.click()
        page.locator(".p-name").get_by_text("Sita Maharjan").wait_for()
        brand = page.locator("h1.brand").bounding_box()
        for name in ("Reports", "Sync", "Forms"):
            link = page.locator(".toplinks").get_by_text(name, exact=True).bounding_box()
            apart = (link["x"] >= brand["x"] + brand["width"] or link["x"] + link["width"] <= brand["x"]
                     or link["y"] >= brand["y"] + brand["height"] or link["y"] + link["height"] <= brand["y"])
            assert apart, (name, width, link, brand)
        browser.close()
