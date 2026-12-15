"""Patient shares use the Abhilekh QR and retain only the doctor-approved exchange messages."""
import datetime as dt
import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import qrcode

from fixtures import seed_clinic
from register.app import browser as windows_browser
from register import abhilekh_share, accounts, db, server


@pytest.fixture
def share_source(monkeypatch):
    expires = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=15)).isoformat()
    message = {"format": "zentrust.exchange.v1", "from": "abhilekh", "link_id": "lnk_test_fixture",
               "kind": "told", "made_at": expires, "told": {
                   "date": "2026-12-10", "source": "Told by the patient · not from a paper", "entered_by": "patient",
                   "answers": [{"code": "allergen", "answer": "Sample allergy", "note": "Sample reaction"}],
               }}
    state = {"live": True, "allow_save": False, "messages": [message]}

    class Source(BaseHTTPRequestHandler):
        def do_GET(self):
            if not state["live"]:
                self.send_response(410)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            data = {"expires_at": expires, "allow_save": state["allow_save"], "messages": state["messages"]}
            self.wfile.write(json.dumps(data).encode())

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Source)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    source = f"http://127.0.0.1:{httpd.server_port}"
    monkeypatch.setattr(abhilekh_share, "ORIGIN", source)
    try:
        yield source + "/s/abcdefgh234567", state
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.directive("38")
def test_share_is_fetched_again_and_only_approved_text_is_saved(tmp_path, share_source):
    url, state = share_source
    path = str(tmp_path / "register.db")
    pid = seed_clinic(path)["sita"]["id"]
    con = db.connect(path)
    actor, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    try:
        with pytest.raises(ValueError, match="Scan an Abhilekh"):
            abhilekh_share.fetch_share(url + "?different=1")
        preview = abhilekh_share.fetch_share(url)
        assert not server.patient(con, pid)["shared_records"]
        with pytest.raises(ValueError, match="viewing only"):
            abhilekh_share.save_to_patient(con, pid, preview, preview["fingerprint"], actor)
        state["allow_save"] = True
        changed = abhilekh_share.fetch_share(url)
        assert changed["allow_save"]
        with pytest.raises(ValueError, match="changed"):
            abhilekh_share.save_to_patient(con, pid, changed, "different", actor)
        assert abhilekh_share.save_to_patient(con, pid, changed, changed["fingerprint"], actor)["ok"]
        assert abhilekh_share.save_to_patient(con, pid, changed, changed["fingerprint"], actor)["already_saved"]
        stored = server.patient(con, pid)["shared_records"]
        assert len(stored) == 1 and stored[0]["messages"] == state["messages"]
        assert url not in json.dumps(stored)
        assert con.execute("SELECT count(*) FROM clinic_audit WHERE action='abhilekh_share.saved'").fetchone()[0] == 1
        state["live"] = False
        with pytest.raises(ValueError, match="expired or was stopped"):
            abhilekh_share.fetch_share(url, check=True)
    finally:
        con.close()


@pytest.mark.directive("38")
def test_doctor_scans_and_confirms_keeping_an_abhilekh_share(tmp_path, share_source):
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = windows_browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
    if not chrome:
        pytest.skip("no browser here")
    url, state = share_source
    image = tmp_path / "sample-share.png"
    qrcode.make(url).save(image)
    path = str(tmp_path / "register.db")
    person = seed_clinic(path)["sita"]
    con = db.connect(path)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    for role, pin in (("doctor", "160285"), ("staff", "105739")):
        accounts.create(con, owner, {"username": role, "display_name": "Test " + role, "pin": pin, "role": role})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    clinic_url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            staff = p.request.new_context(base_url=clinic_url, extra_http_headers={"Origin": clinic_url})
            assert staff.post("/api/session/login", data={"username": "staff", "pin": "105739"}).ok
            assert staff.post("/api/abhilekh-share", data={"action": "open", "url": url}).status == 403
            staff.dispose()
            browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(f"{clinic_url}/#p/{person['id']}")
            page.get_by_label("Username", exact=True).fill("doctor")
            page.get_by_label("PIN", exact=True).fill("160285")
            page.get_by_role("button", name="Sign in", exact=True).click()
            entry = page.get_by_text("Open an Abhilekh share", exact=False)
            entry.click()
            with page.expect_file_chooser() as chooser:
                page.get_by_role("button", name="Choose QR image", exact=True).click()
            chooser.value.set_files(image)
            page.get_by_text("Sample allergy", exact=True).wait_for()
            save = page.get_by_role("button", name="Save shared text to this record")
            assert not save.count()
            assert not server.patient(con, person["id"])["shared_records"]
            state["allow_save"] = True
            page.get_by_label("Abhilekh share link").fill(url)
            page.get_by_role("button", name="Open link", exact=True).click()
            save.wait_for()
            page.locator("details", has=entry).screenshot(path=tmp_path / "abhilekh-share-desktop.png")
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator("details", has=entry).screenshot(path=tmp_path / "abhilekh-share-phone.png")
            page.once("dialog", lambda dialog: dialog.dismiss())
            save.click()
            assert not server.patient(con, person["id"])["shared_records"]
            state["live"] = False
            page.once("dialog", lambda dialog: dialog.accept())
            save.click()
            page.get_by_text("This share has expired or was stopped.", exact=False).wait_for()
            assert not server.patient(con, person["id"])["shared_records"]
            state["live"] = True
            page.get_by_label("Abhilekh share link").fill(url)
            page.get_by_role("button", name="Open link", exact=True).click()
            page.once("dialog", lambda dialog: dialog.accept())
            save.click()
            archived = page.get_by_text("Saved by Test doctor", exact=False)
            archived.click()
            page.get_by_text("Sample allergy", exact=True).wait_for()
            assert len(server.patient(con, person["id"])["shared_records"]) == 1
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
