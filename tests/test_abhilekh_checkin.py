"""R4.3: QR check-in at the clinic desk. The desk asks Abhilekh for a check-in; the patient picks papers on their own
phone; the desk sees the name the patient typed and the share link. The desk's secret never leaves this program.
SAMPLE data only: made-up clinic names and patients."""
import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fixtures import seed_clinic
from register import abhilekh_checkin, accounts, clinic, db, plugins, server
from register.app import browser as windows_browser

ID = "abcdefghjkmnpqrstuvw"
SECRET = "S" * 43
SHARE = "https://app.abhilekh.org/s/abcdefgh234567"


@pytest.fixture
def abhilekh(monkeypatch):
    """A stand-in for app.abhilekh.org's check-in endpoints."""
    state = {"got": [], "answer": {"state": "waiting", "expires_at": "2026-12-18T02:10:00.000Z"}, "start": 201}

    class Checkin(BaseHTTPRequestHandler):
        def _out(self, code, data):
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            state["got"].append({"method": "POST", "path": self.path, "headers": dict(self.headers), "body": body})
            if state["start"] != 201:
                return self._out(state["start"], {"error": "x"})
            self._out(201, {"id": ID, "secret": SECRET, "expires_at": "2026-12-18T02:10:00.000Z", "link": "https://app.abhilekh.org/?c=" + ID})

        def do_GET(self):
            state["got"].append({"method": "GET", "path": self.path, "headers": dict(self.headers)})
            if self.headers.get("X-Abhilekh-Checkin-Secret") != SECRET:
                return self._out(404, {"error": "No such check-in."})
            self._out(200, state["answer"])

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Checkin)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(abhilekh_checkin, "ORIGIN", f"http://127.0.0.1:{httpd.server_port}")
    monkeypatch.setattr(clinic, "NAME", "Udaharan Health Post (SAMPLE)")
    abhilekh_checkin._held.clear()
    try:
        yield state
    finally:
        httpd.shutdown()
        httpd.server_close()
        abhilekh_checkin._held.clear()


def _clinic(tmp_path):
    path = str(tmp_path / "register.db")
    seed_clinic(path)
    return db.connect(path)


def test_the_desk_sends_only_the_clinic_name_and_keeps_the_secret_to_itself(tmp_path, abhilekh):
    con = _clinic(tmp_path)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    lock = threading.Lock()
    try:
        out = abhilekh_checkin.start(con, owner, guard=lock)
        sent = abhilekh["got"][0]
        assert sent["path"] == "/api/checkin" and sent["headers"]["X-Abhilekh-Checkin"] == "1"
        assert json.loads(sent["body"]) == {"clinic": "Udaharan Health Post (SAMPLE)"}, "only the clinic's name goes out"
        assert out["link"] == "https://app.abhilekh.org/?c=" + ID and out["qr"].startswith("<")
        assert SECRET not in json.dumps(out), "the secret never goes to a browser"
        assert abhilekh_checkin.status(con, owner, ID, guard=lock) == {"ok": True, "state": "waiting", "expires_at": "2026-12-18T02:10:00.000Z"}
        abhilekh["answer"] = {"state": "shared", "name": "Parbati Udaharan", "share_url": SHARE, "share_expires": "2026-12-18T02:20:00.000Z"}
        for _ in range(2):
            got = abhilekh_checkin.status(con, owner, ID, guard=lock)
        assert got == {"ok": True, "state": "shared", "name": "Parbati Udaharan", "share_url": SHARE, "share_expires": "2026-12-18T02:20:00.000Z"}
        actions = [r[0] for r in con.execute("SELECT action FROM clinic_audit WHERE action LIKE 'abhilekh_checkin.%' ORDER BY id")]
        assert actions == ["abhilekh_checkin.started", "abhilekh_checkin.shared"], "noted once each"
        abhilekh["answer"] = {"state": "declined"}
        assert abhilekh_checkin.status(con, owner, ID)["state"] == "declined"
    finally:
        con.close()


def test_what_the_desk_refuses(tmp_path, abhilekh):
    con = _clinic(tmp_path)
    try:
        with pytest.raises(ValueError, match="No such check-in"):
            abhilekh_checkin.status(con, None, "../../x")
        with pytest.raises(ValueError, match="before Aangan restarted"):
            abhilekh_checkin.status(con, None, ID)
        abhilekh_checkin.start(con, None)
        abhilekh["answer"] = {"state": "shared", "name": "x", "share_url": "https://elsewhere.example/s/abcdefgh234567"}
        with pytest.raises(ValueError, match="did not answer as expected"):
            abhilekh_checkin.status(con, None, ID)
        abhilekh["answer"] = {"state": "something else"}
        with pytest.raises(ValueError, match="did not answer as expected"):
            abhilekh_checkin.status(con, None, ID)
        abhilekh["start"] = 429
        with pytest.raises(ValueError, match="many check-ins"):
            abhilekh_checkin.start(con, None)
    finally:
        con.close()


def test_no_internet_says_so(tmp_path, monkeypatch):
    con = _clinic(tmp_path)
    monkeypatch.setattr(abhilekh_checkin, "ORIGIN", "http://127.0.0.1:9")
    try:
        with pytest.raises(ValueError, match="needs internet"):
            abhilekh_checkin.start(con, None)
    finally:
        con.close()


def _http(con):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_port}"


def test_who_may_check_in(tmp_path, abhilekh):
    playwright = pytest.importorskip("playwright.sync_api")
    con = _clinic(tmp_path)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    for role, pin in (("staff", "105739"), ("read_only", "271946")):
        accounts.create(con, owner, {"username": role, "display_name": "Test " + role, "pin": pin, "role": role})
    httpd, url = _http(con)
    try:
        with playwright.sync_playwright() as p:
            anyone = p.request.new_context(base_url=url, extra_http_headers={"Origin": url})
            assert anyone.post("/api/checkin", data={"action": "start"}).status == 401
            for role, pin, status in (("read_only", "271946", 403), ("staff", "105739", 200)):
                ctx = p.request.new_context(base_url=url, extra_http_headers={"Origin": url})
                assert ctx.post("/api/session/login", data={"username": role, "pin": pin}).ok
                assert ctx.post("/api/checkin", data={"action": "start"}).status == status, role
                if status == 200:
                    r = ctx.post("/api/checkin", data={"action": "status", "id": ID})
                    assert r.status == 200 and r.json()["state"] == "waiting"
                    assert ctx.post("/api/checkin", data={"action": "other"}).status == 400
                ctx.dispose()
            assert not plugins.allowed("POST", ["api", "checkin"]), "plugins can't check patients in"
            anyone.dispose()
        assert len([g for g in abhilekh["got"] if g["method"] == "POST"]) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


def test_check_in_at_the_desk(tmp_path, abhilekh):
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = windows_browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
    if not chrome:
        pytest.skip("no browser here")
    con = _clinic(tmp_path)
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    httpd, url = _http(con)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(15_000)
            page.goto(url + "/")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.get_by_role("button", name="Check in with Abhilekh").click()
            page.get_by_role("button", name="Make the QR", exact=False).click()
            page.get_by_text("Waiting for the patient", exact=False).wait_for()
            assert page.locator(".snap-qr svg").count() == 1
            abhilekh["answer"] = {"state": "shared", "name": "Parbati Udaharan", "share_url": SHARE, "share_expires": "2099-12-18T02:20:00.000Z"}
            page.get_by_text("Checked in", exact=False).wait_for()
            page.locator(".snap").screenshot(path=tmp_path / "check-in.png")
            assert page.get_by_role("button", name="Find in the register", exact=False).count() == 1
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
