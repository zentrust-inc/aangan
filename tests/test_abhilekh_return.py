"""R4.2: a paper the clinic keeps goes back to the patient's own Abhilekh only when someone at the clinic asks.
Aangan locks it with a new key that is only in the QR; Abhilekh gets locked bytes; nothing in the register changes.
SAMPLE data only: the made-up clinic patients and invented pages."""
import base64
import hashlib
import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import pytest
from Cryptodome.Cipher import AES

from fixtures import make_jpg, seed_clinic
from register import abhilekh_return, accounts, clinic, db, documents, plugins, server
from register.app import browser as windows_browser

PDF = b"%PDF-1.4\n% SAMPLE discharge summary, invented for a test\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


@pytest.fixture
def abhilekh(monkeypatch):
    """A stand-in for app.abhilekh.org's POST /api/handover. It keeps what it was sent, as the real one does."""
    state = {"got": [], "status": 201}

    class Handover(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            state["got"].append({"path": self.path, "headers": dict(self.headers), "body": body})
            self.send_response(state["status"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            out = {"id": "abcdefghjkmnpqrstuvw", "expires_at": "2026-12-19T02:00:00.000Z"} if state["status"] == 201 else {"error": "x"}
            self.wfile.write(json.dumps(out).encode())

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handover)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(abhilekh_return, "ORIGIN", f"http://127.0.0.1:{httpd.server_port}")
    monkeypatch.setattr(clinic, "NAME", "Udaharan Clinic (SAMPLE)")
    try:
        yield state
    finally:
        httpd.shutdown()
        httpd.server_close()


def _clinic(tmp_path):
    path = str(tmp_path / "register.db")
    person = seed_clinic(path)["sita"]
    con = db.connect(path)
    docs = str(tmp_path / "documents")
    jpg = open(make_jpg(str(tmp_path / "page.jpg")), "rb").read()
    with con:
        r = documents.add(con, docs, {"patient_key": person["key"], "doc_type": "Discharge summary", "date_written": "2083-09-02",
                                      "entered_by": "Test Doctor", "pages": [{"name": "p1.jpg", "data": base64.b64encode(jpg).decode()},
                                                                             {"name": "p2.pdf", "data": base64.b64encode(PDF).decode()}]})
    assert "document_id" in r, r
    return con, docs, person, r["document_id"], jpg


def _open(link, body):
    """What the patient's phone does: the key from the link's "#", never sent anywhere."""
    url = urlparse(link)
    assert url.query.startswith("r=") and url.fragment.startswith("k=")
    key = base64.urlsafe_b64decode(url.fragment[2:] + "=")
    plain = AES.new(key, AES.MODE_GCM, nonce=body[:12]).decrypt_and_verify(body[12:-16], body[-16:])
    return json.loads(plain), url.fragment[2:]


def test_a_paper_goes_locked_and_only_the_qr_opens_it(tmp_path, abhilekh):
    con, docs, person, doc_id, jpg = _clinic(tmp_path)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    try:
        before = con.execute("SELECT count(*) FROM documents").fetchone()[0]
        out = abhilekh_return.send(con, docs, doc_id, owner)
        assert out["ok"] and out["pages"] == 2 and out["qr"].startswith("<")
        assert out["link"].startswith(abhilekh_return.ORIGIN + "/?r=abcdefghjkmnpqrstuvw#k=")
        sent = abhilekh["got"][0]
        assert sent["path"] == "/api/handover"
        assert sent["headers"]["X-Abhilekh-Handover"] == "1"
        assert sent["headers"]["Content-Type"] == "application/octet-stream"
        assert b"Discharge" not in sent["body"] and person["name"].encode() not in sent["body"], "Abhilekh gets locked bytes only"
        pkg, key = _open(out["link"], sent["body"])
        assert key not in json.dumps(sent["headers"]) and key.encode() not in sent["body"]
        assert pkg["format"] == "zentrust.return.v1" and pkg["clinic"] == "Udaharan Clinic (SAMPLE)"
        assert pkg["doc_type"] == "Discharge summary" and pkg["date_written"] == "2083-09-02"
        assert pkg["patient_as_registered"] == person["name"]
        pages = [base64.b64decode(p["data"]) for p in pkg["pages"]]
        assert pages == [jpg, PDF], "the pages exactly as kept"
        assert [p["sha256"] for p in pkg["pages"]] == [hashlib.sha256(b).hexdigest() for b in pages]
        assert [p["mime"] for p in pkg["pages"]] == ["image/jpeg", "application/pdf"]
        # the register: nothing changed but one audit line, and the key is nowhere in it
        assert con.execute("SELECT count(*) FROM documents").fetchone()[0] == before
        audit = con.execute("SELECT * FROM clinic_audit WHERE action=?", (abhilekh_return.SENT,)).fetchall()
        assert len(audit) == 1 and audit[0]["record_key"] == person["key"] and audit[0]["actor"] == "Test Owner"
        dump = "\n".join(con.iterdump())
        assert key not in dump and "abcdefghjkmnpqrstuvw" not in dump
        # a second send is a new key and a new locked copy
        again = abhilekh_return.send(con, docs, doc_id, owner)
        assert _open(again["link"], abhilekh["got"][1]["body"])[1] != key
    finally:
        con.close()


def test_what_is_not_sent(tmp_path, abhilekh):
    con, docs, person, doc_id, jpg = _clinic(tmp_path)
    try:
        with pytest.raises(ValueError, match="could not be found"):
            abhilekh_return.send(con, docs, 99999, None)
        with pytest.raises(ValueError, match="Choose a paper"):
            abhilekh_return.send(con, docs, "1", None)
        row = con.execute("SELECT sha256, mime FROM document_pages WHERE document_id=? AND page_no=1", (doc_id,)).fetchone()
        path = documents.page_path(docs, row["sha256"], row["mime"])
        with open(path, "ab") as f:
            f.write(b"changed")
        with pytest.raises(ValueError, match="does not match"):
            abhilekh_return.send(con, docs, doc_id, None)
        with open(path, "wb") as f:
            f.write(jpg)
        with con:
            newer = documents.add(con, docs, {"patient_key": person["key"], "doc_type": "Discharge summary", "entered_by": "Test",
                                              "replaces": doc_id, "pages": [{"data": base64.b64encode(jpg).decode()}]})["document_id"]
        with pytest.raises(ValueError, match="replaced"):
            abhilekh_return.send(con, docs, doc_id, None)
        abhilekh["status"] = 429
        with pytest.raises(ValueError, match="many papers"):
            abhilekh_return.send(con, docs, newer, None)
        abhilekh["status"] = 413
        with pytest.raises(ValueError, match="too large"):
            abhilekh_return.send(con, docs, newer, None)
        assert con.execute("SELECT count(*) FROM clinic_audit WHERE action=?", (abhilekh_return.SENT,)).fetchone()[0] == 0
    finally:
        con.close()


def test_no_internet_says_so(tmp_path, monkeypatch):
    con, docs, _, doc_id, _ = _clinic(tmp_path)
    monkeypatch.setattr(abhilekh_return, "ORIGIN", "http://127.0.0.1:9")
    try:
        with pytest.raises(ValueError, match="needs internet"):
            abhilekh_return.send(con, docs, doc_id, None)
    finally:
        con.close()


def _http(con, docs):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), docs_dir=docs, require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_port}"


def test_who_may_send(tmp_path, abhilekh):
    playwright = pytest.importorskip("playwright.sync_api")
    con, docs, _, doc_id, _ = _clinic(tmp_path)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    for role, pin in (("staff", "105739"), ("read_only", "271946")):
        accounts.create(con, owner, {"username": role, "display_name": "Test " + role, "pin": pin, "role": role})
    httpd, url = _http(con, docs)
    try:
        with playwright.sync_playwright() as p:
            anyone = p.request.new_context(base_url=url, extra_http_headers={"Origin": url})
            assert anyone.post(f"/api/document/{doc_id}/abhilekh", data={}).status == 401
            for role, pin, status in (("read_only", "271946", 403), ("staff", "105739", 200)):
                ctx = p.request.new_context(base_url=url, extra_http_headers={"Origin": url})
                assert ctx.post("/api/session/login", data={"username": role, "pin": pin}).ok
                assert ctx.post(f"/api/document/{doc_id}/abhilekh", data={}).status == status, role
                ctx.dispose()
            assert not plugins.allowed("POST", ["api", "document", str(doc_id), "abhilekh"]), "plugins can't send papers out"
            anyone.dispose()
        assert len(abhilekh["got"]) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


def test_send_from_the_patient_page(tmp_path, abhilekh):
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = windows_browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
    if not chrome:
        pytest.skip("no browser here")
    con, docs, person, doc_id, _ = _clinic(tmp_path)
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    httpd, url = _http(con, docs)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(f"{url}/#p/{person['id']}")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.get_by_role("button", name="Send to the patient's Abhilekh", exact=False).first.click()
            page.get_by_role("button", name="Make the QR", exact=False).click()
            page.get_by_text("Ready for the patient", exact=False).wait_for()
            assert page.locator(".snap-qr svg").count() == 1
            page.locator(".snap").screenshot(path=tmp_path / "send-to-abhilekh.png")
            page.get_by_role("button", name="Done", exact=False).click()
            assert not page.get_by_text("Ready for the patient", exact=False).count()
            browser.close()
        assert len(abhilekh["got"]) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
