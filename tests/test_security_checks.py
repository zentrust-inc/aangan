"""R6a: the free security checks Annex 2.6 asks for (vulnerability scanning, security testing) run in CI
(.github/workflows/security.yml). These tests keep the parts that live in the code honest."""
import os
import re
import urllib.request

import pytest

from register import mirror

pytestmark = pytest.mark.directive("Annex 2.6")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("url", ["http://www.googleapis.com/drive/v3/files", "file:///etc/passwd", "ftp://x/y"])
def test_sync_opens_only_https_addresses(url):
    with pytest.raises(mirror.DriveError):
        mirror._https(urllib.request.Request(url))
    assert mirror._https(urllib.request.Request("https://www.googleapis.com/drive/v3/files"))


def test_the_security_workflow_audits_libraries_code_and_the_running_app():
    text = open(os.path.join(ROOT, ".github/workflows/security.yml"), encoding="utf-8").read()
    for step in ("pip_audit -r requirements.txt", "npm audit", "bandit -r register tools -lll", "zap-baseline.py"):
        assert step in text, step
    assert re.search(r"schedule:\s*\n\s*- cron:", text)  # weekly, for problems found after a release


def test_shipped_libraries_are_pinned_exactly():
    for line in open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8"):
        line = line.split("#")[0].strip()
        if line:
            assert re.match(r"[A-Za-z0-9_.-]+==[0-9][^ ;]*", line), line  # an audit needs exact versions


def test_every_answer_carries_the_security_headers(tmp_path):
    import threading
    from http.server import ThreadingHTTPServer
    from register import server
    from register import db as dbm
    con = dbm.connect(str(tmp_path / "register.db"))
    handler = server.make_handler(con, threading.Lock())
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/") as r:
            headers = r.headers
    finally:
        httpd.shutdown()
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["X-Frame-Options"] == "DENY" and headers["Cross-Origin-Resource-Policy"] == "same-origin"
    assert headers["Cross-Origin-Embedder-Policy"] == "require-corp" and headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert "camera=(self)" in headers["Permissions-Policy"]
    assert headers["Server"].split()[0] == "Aangan" and "Python" not in headers["Server"]


from test_accessibility import BROWSER, clinic  # noqa: E402,F401  (same SAMPLE clinic and sign-in)


@pytest.mark.skipif(not BROWSER, reason="no Chrome or Chromium")
def test_the_page_runs_inside_its_content_security_policy(clinic):  # noqa: F811
    playwright = pytest.importorskip("playwright.sync_api")
    blocked = []
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: "Content Security Policy" in m.text and blocked.append(m.text))
        page.set_default_timeout(10_000)
        page.goto(clinic)
        page.get_by_label("Username", exact=True).fill("owner")
        page.keyboard.press("Tab")
        page.keyboard.type("483027")
        page.keyboard.press("Enter")
        search = page.get_by_role("searchbox", name="Search the register")
        search.fill("Sita Maharjan")
        page.locator(".result").first.click()
        page.locator(".p-name").get_by_text("Sita Maharjan").wait_for()
        page.goto(clinic + "/help/")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=os.path.join(ROOT, "tests", "_csp.png")) if os.environ.get("AANGAN_SHOTS") else None
        browser.close()
    assert not blocked, blocked
