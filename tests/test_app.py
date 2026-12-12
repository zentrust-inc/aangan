"""The Aangan icon: opens Aangan, and Aangan stops when its last window closes (not during a Sync)."""
import os
import shutil
import sys
import threading
import time
import urllib.error

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import seed_clinic  # noqa: E402
from register import app, mirror, server  # noqa: E402

CHROME = app.browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")


@pytest.fixture()
def running(tmp_path):
    dbp = str(tmp_path / "register.db")
    info = seed_clinic(dbp)
    httpd = server.start(dbp, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    server.WINDOWS.clear()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/", info
    httpd.shutdown()


def watch_in_thread(monkeypatch, gone=1, silent=150, never=120):
    monkeypatch.setattr(app, "GONE_AFTER", gone)
    monkeypatch.setattr(app, "SILENT_AFTER", silent)
    monkeypatch.setattr(app, "NEVER_OPENED", never)
    done = threading.Event()
    threading.Thread(target=lambda: (app.watch(server, tick=0.2), done.set()), daemon=True).start()
    return done


@pytest.mark.skipif(not CHROME, reason="no browser here")
def test_stops_when_the_last_window_closes_not_before(running, monkeypatch):
    from playwright.sync_api import sync_playwright
    url, _ = running
    assert app.running(int(url.rsplit(":", 1)[1].strip("/")))
    done = watch_in_thread(monkeypatch)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        one, two = b.new_page(), b.new_page()
        seen = []  # if a window never says it is open, the failure shows what the page did instead
        for page in (one, two):
            page.on("console", lambda m: seen.append(f"console {m.type}: {m.text}"))
            page.on("pageerror", lambda e: seen.append(f"page error: {e}"))
            page.on("requestfailed", lambda r: seen.append(f"failed: {r.url} {r.failure}"))
            page.on("response", lambda r: seen.append(f"{r.status} {r.url}"))
        for page in (one, two):
            try:
                with page.expect_response(lambda r: "/api/alive?w=" in r.url and r.ok):
                    page.goto(url)
            except Exception:
                print("\n".join(seen[-60:]))
                raise
        assert len(server.WINDOWS) == 2
        one.close(run_before_unload=True)   # one of two windows closed: Aangan keeps running
        time.sleep(2)
        assert not done.is_set()
        two.reload()                        # a reload is not a close
        time.sleep(2)
        assert not done.is_set()
        # during a Sync, closing the last window waits for the Sync to finish
        mirror.STATUS.set(state="running")
        two.close(run_before_unload=True)
        time.sleep(2)
        assert not done.is_set()
        mirror.STATUS.set(state="done")
        assert done.wait(5)
        b.close()


def test_never_opened_window_does_not_keep_it_running(monkeypatch):
    server.WINDOWS.clear()
    done = watch_in_thread(monkeypatch, never=1)
    assert done.wait(5)


def test_status_counts_the_register(running):
    import json
    import http.cookiejar
    import urllib.request
    url, _ = running
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    setup = urllib.request.Request(url + "api/session/setup",
        json.dumps({"username": "owner", "display_name": "Test Owner", "pin": "483027"}).encode(),
        {"Content-Type": "application/json", "Origin": url.rstrip("/")})
    with client.open(setup):
        pass
    st = json.loads(client.open(url + "api/status").read())
    assert st["patients"] == 4 and st["clinic_prefix"] == "C-"
    for gone in ("api/reimport", "api/labpdf", "sheet/1", "photo/1", "doc/1"):  # Zen Healthcare's old parts are not in the core
        try:
            client.open(url + gone)
            raise AssertionError(gone)
        except urllib.error.HTTPError as e:
            assert e.code == 404


def test_installed_app_is_opened_as_itself(tmp_path, monkeypatch):
    """Chrome keeps an installed web app under User Data/<profile>/Web Applications/_crx_<id>."""
    url = "http://127.0.0.1:8765/"
    assert app.web_app_id(url) == "joedfhchehbhdokgmhnlgonnlecimeki"
    d = tmp_path / "Google" / "Chrome" / "User Data" / "Profile 1" / "Web Applications" / f"_crx_{app.web_app_id(url)}"
    d.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert app.installed_app(r"C:\x\chrome.exe", url) == ("Profile 1", "joedfhchehbhdokgmhnlgonnlecimeki")
    assert app.installed_app(r"C:\x\msedge.exe", url) is None
