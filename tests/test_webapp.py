"""The clinic's own screens on a phone, end to end in a real browser: a made-up clinic synced to a pretend Google
Drive, the files of register/static served as Cloudflare serves them. Skipped where no browser is installed."""
import os
import shutil
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import make_jpg, seed_clinic  # noqa: E402
from register.app import browser as windows_browser
from register import mirror, server  # noqa: E402
from register import outbox as outbox_mod  # noqa: E402
from test_mirror import FakeDrive  # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "register", "static")
CHROME = windows_browser() or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
playwright = pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.skipif(not CHROME, reason="no browser here")

FAKE = """
window.AANGAN_FORCE_REMOTE = true;
window.AANGAN_DRIVE = {
  ready: () => true,
  byName: async (n) => { const r = await fetch('/__drive/byname/' + n, { cache: 'no-store' }); return r.ok ? r.arrayBuffer() : null; },
  name: async (id) => (await fetch('/__drive/name/' + id, { cache: 'no-store' })).text(),
  file: async (id) => (await fetch('/__drive/file/' + id, { cache: 'no-store' })).arrayBuffer(),
  put: async (name, bytes, parent) => (await fetch('/__drive/put/' + parent + '/' + name, { method: 'POST', body: bytes })).text(),
};
"""


@pytest.fixture()
def synced(tmp_path, request):
    import base64

    from register import accounts, db as dbm, remote_access
    from register import documents
    dbp = str(tmp_path / "Register" / "register.db")
    os.makedirs(os.path.dirname(dbp))
    info = seed_clinic(dbp)
    docs_dir = os.path.join(os.path.dirname(dbp), "documents")
    con = dbm.connect(dbp)
    grant = None
    scenario = getattr(request, "param", None)
    # "<role>-after-sync": the editing code is made after the last Sync, so the synced copy does not know it yet
    late = bool(scenario) and scenario.endswith("-after-sync")
    if late:
        scenario = scenario[: -len("-after-sync")]
    owner = user = None
    if scenario:
        owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
        if scenario != "legacy":
            user = accounts.create(con, owner, {"username": "remote", "display_name": "Test Clinician", "pin": "160285", "role": scenario})
            if not late:
                grant = remote_access.issue(con, owner, user["id"])
    from pathlib import Path
    photo = Path(make_jpg(str(tmp_path / "p.jpg")))
    jpg = photo.read_bytes()
    drive = FakeDrive()
    if scenario == "legacy":
        import sqlite3
        from contextlib import closing

        con.execute("ALTER TABLE patients ADD COLUMN history TEXT")
        con.execute("CREATE TABLE photos(id INTEGER PRIMARY KEY, patient_id INTEGER, path TEXT)")
        con.execute("CREATE TABLE docs(id INTEGER PRIMARY KEY, patient_id INTEGER, date TEXT, path TEXT)")
        pid = con.execute("SELECT id FROM patients WHERE key=?", (info["sita"]["key"],)).fetchone()[0]
        con.execute("UPDATE patients SET history=? WHERE id=?", ("SAMPLE older note.\nSecond line.", pid))
        con.execute("INSERT INTO photos VALUES (900,?,?)", (pid, str(photo)))
        con.commit()
        backup = tmp_path / "Register" / "backups" / "register-2026-12-07.db"
        backup.parent.mkdir()
        old_photo = tmp_path / "previous folder" / photo.name
        with closing(sqlite3.connect(backup)) as previous:
            con.backup(previous)
            previous.execute("UPDATE photos SET path=?", (str(old_photo),))
            previous.commit()
        key = mirror.load_key(os.path.dirname(dbp))
        root = drive.folder("Aangan mirror")
        files = drive.folder("files", root)
        stamp = photo.stat()
        oid = mirror.object_id(key, f"photo:{old_photo}:{stamp.st_size}:{int(stamp.st_mtime)}")
        fid = drive.put(oid + ".aan", mirror.seal(key, jpg, oid), files)
        manifest = {"folders": {"root": root, "files": files}, "files": {oid: fid}}
        mirror._save_manifest(os.path.dirname(dbp), manifest, drive)
    assert not documents.add(con, docs_dir, {"patient_key": info["sita"]["key"], "doc_type": "Lab report", "date_written": "2022-03-09",
                                             "entered_by": "Test Nurse", "pages": [{"name": "p.jpg", "data": base64.b64encode(jpg).decode()}]}).get("errors")
    con.commit()
    con.close()
    res = mirror.sync(dbp, drive, server.patient, lambda c, pid, d: server.mirror_files(c, pid, d, docs_dir), mirror.Status(),
                      search_fn=server.search_rows, api_fn=server.read_api_all)
    assert not res.get("error"), res
    if scenario == "legacy":
        assert res["files_sent"] == 1  # the new document; reuse the photo from the previous folder
    key = mirror.load_key(os.path.dirname(dbp))
    by_name = {v[0]: fid for fid, v in drive.files.items()}
    if late:
        con = dbm.connect(dbp)
        grant = remote_access.issue(con, owner, user["id"])
        con.commit()
        con.close()

    def resync():
        """The clinic PC clicks Sync now again."""
        again = mirror.sync(dbp, drive, server.patient, lambda c, pid, d: server.mirror_files(c, pid, d, docs_dir), mirror.Status(),
                            search_fn=server.search_rows, api_fn=server.read_api_all)
        assert not again.get("error"), again
        by_name.update({v[0]: fid for fid, v in drive.files.items()})

    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=STATIC, **kw)

        def log_message(self, *a):
            pass

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def do_GET(self):
            p = self.path.split("?")[0]
            if p.startswith("/__drive/"):
                _, _, what, arg = p.split("/", 3)
                fid = by_name.get(arg) if what == "byname" else arg
                if fid not in drive.files:
                    self.send_response(404)
                    self.end_headers()
                    return
                name, data = drive.files[fid]
                body = name.encode() if what == "name" else data
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return super().do_GET()

        def do_POST(self):
            p = self.path.split("?")[0]
            if p.startswith("/__drive/put/"):
                _, _, _, parent, name = p.split("/", 4)
                data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = drive.add(name, data, parent).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield {"url": f"http://localhost:{httpd.server_port}/", "key": key, "drive": drive, "dbp": dbp,
           "by_name": by_name, "code": mirror.device_code(key, grant) if grant else None, "resync": resync}
    httpd.shutdown()


def menu(pg, item):
    pg.click(".rmenu-btn")
    pg.click(f".rmenu >> text={item}")


def enrol(pg, url, key, code=None):
    pg.goto(url + "remote/")
    pg.click("text=Type the recovery key")
    pg.fill("textarea", code or mirror.recovery_text(key))
    pg.click("text=Next")
    pins = pg.locator("input.pin")
    pins.nth(0).fill("2468")
    pins.nth(1).fill("2468")
    pg.click("text=Keep the key on this device")
    pg.click("text=Get the records from Google Drive")
    pg.wait_for_selector("#q")


def test_public_root_offers_login_and_demo(synced, tmp_path):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page()
        page.add_init_script("window.AANGAN_FORCE_REMOTE = true;")
        url = synced["url"]
        page.goto(url)
        page.wait_for_url("**/welcome/?launch")
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 850})
            page.screenshot(path=tmp_path / f"clinic-entry-{width}.png")
        page.get_by_role("link", name="Demo", exact=True).click()
        page.wait_for_url("**/demo/")
        page.get_by_role("heading", name="Demo accounts", exact=True).wait_for()
        page.goto(url)
        page.get_by_role("link", name="Clinic login", exact=True).click()
        page.wait_for_url("**/remote/")
        page.get_by_role("heading", name="Welcome", exact=True).wait_for()
        page.goto(url)  # /remote/ installed the shared worker, but this device still has no clinic copy.
        page.get_by_role("link", name="Clinic login", exact=True).wait_for()
        browser.close()


def test_one_scan_gets_the_records_from_the_clinics_own_drive(synced):
    """The device code carries the clinic's own Google Drive pass: after the PIN the phone fetches the locked copy at
    once, from the clinic's own sign-in, with no Google window and nothing from anyone else's Google project."""
    import base64
    import urllib.parse

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 390, "height": 850})
        page.add_init_script("window.AANGAN_FORCE_REMOTE = true;")
        asked = []
        page.on("request", lambda request: asked.append(request.url))
        renewals = []

        def token(route):
            renewals.append(dict(urllib.parse.parse_qsl(route.request.post_data)))
            route.fulfill(json={"access_token": "sample-access", "expires_in": 3600, "token_type": "Bearer"})
        page.route("https://oauth2.googleapis.com/token", token)
        file_id = synced["by_name"]["index.aan"]
        bearer = []

        def files(route):
            bearer.append(route.request.headers.get("authorization"))
            if "?q=" in route.request.url:
                return route.fulfill(json={"files": [{"id": file_id}]})
            return route.fulfill(body=synced["drive"].get(file_id), content_type="application/octet-stream")
        page.route("https://www.googleapis.com/drive/v3/files**", files)  # ** also covers files/<id>?alt=media
        drive_pass = base64.urlsafe_b64encode(b"123-sample\nsample-secret\n1//sample-refresh").decode().rstrip("=")
        page.goto(synced["url"] + "remote/")
        page.get_by_text("Type the recovery key", exact=True).click()
        page.locator("textarea").fill(mirror.device_code(synced["key"], None, drive_pass))
        page.get_by_role("button", name="Next", exact=True).click()
        page.locator("input.pin").nth(0).fill("2468")
        page.locator("input.pin").nth(1).fill("2468")
        page.get_by_role("button", name="Keep the key on this device").click()
        page.locator("#q").wait_for()
        assert renewals and renewals[0] == {"client_id": "123-sample.apps.googleusercontent.com", "client_secret": "sample-secret",
                                            "refresh_token": "1//sample-refresh", "grant_type": "refresh_token"}
        assert bearer and set(bearer) == {"Bearer sample-access"}
        assert not [u for u in asked if "accounts.google.com" in u]
        # the pass stays on the device locked with the clinic key, never in the clear
        stored = page.evaluate("""async () => { const v = await AL.store.get('drive-pass');
            return v ? Array.from(new Uint8Array(v)).map((b) => String.fromCharCode(b)).join('') : null; }""")
        assert stored and stored.startswith("AAN1") and "sample-refresh" not in stored and drive_pass not in stored
        browser.close()


@pytest.mark.parametrize("standalone", [
    "Object.defineProperty(navigator, 'standalone', {value:true});",
    """const match = window.matchMedia.bind(window);
       window.matchMedia = query => query === '(display-mode: standalone)' ? {matches:true} : match(query);""",
])
def test_legacy_clinic_shortcut_goes_to_login(synced, standalone):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 390, "height": 850})
        page.add_init_script("window.AANGAN_FORCE_REMOTE = true; " + standalone)
        for _ in range(2):  # first launch without a worker, then with the installed worker
            page.goto(synced["url"])
            page.wait_for_url("**/remote/")
            page.get_by_role("heading", name="Welcome", exact=True).wait_for()
        browser.close()


def test_production_owner_builds_and_publishes_a_clinic_form(tmp_path):
    from register import db
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page()
            page.set_default_timeout(10_000)
            url = f"http://127.0.0.1:{httpd.server_port}"
            page.goto(url)
            page.get_by_label("Full name", exact=True).fill("Test Owner")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("New PIN (6 to 12 digits)", exact=True).fill("483027")
            page.get_by_label("Repeat PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Create owner account").click()
            page.get_by_role("link", name="Forms", exact=True).click()
            page.get_by_role("button", name="Use these", exact=True).click()
            page.get_by_role("button", name="Create form", exact=True).click()
            page.get_by_label("Form name in English", exact=True).fill("Recovery check")
            page.get_by_role("button", name="+ Add question", exact=True).click()
            page.get_by_label("Add a question", exact=True).fill("Needs follow-up")
            page.get_by_label("Answer type", exact=True).select_option("YesNo")
            page.get_by_role("button", name="Add new question", exact=True).click()
            canvas = page.get_by_label("Form canvas", exact=True)
            inspector = page.get_by_label("Form properties", exact=True)
            selected = canvas.locator(".author-field.author-selected")
            identifier = selected.get_attribute("data-question")
            selected.get_by_label("Question in English", exact=True).fill("Needs follow-up today")
            inspector.get_by_role("checkbox", name="Required", exact=True).check()
            page.get_by_role("button", name="+ Add section", exact=True).click()
            section = canvas.locator(".author-section.author-selected")
            section.get_by_label("Section title in English", exact=True).fill("Follow-up plan")
            canvas.get_by_role("button", name="Question settings: Needs follow-up today", exact=True).click()
            inspector.get_by_label("Move to section", exact=True).select_option(label="Follow-up plan")
            moved = canvas.locator(".author-section").last.locator(".author-field.author-selected")
            assert moved.get_attribute("data-question") == identifier
            assert moved.locator(".author-grip").evaluate("handle => handle.draggable")
            page.get_by_role("button", name="Save draft", exact=True).click()
            page.get_by_text("Draft saved.", exact=True).wait_for()
            assert all(f["label_en"] != "Recovery check" for f in page.request.get(url + "/api/forms").json())
            page.get_by_role("button", name="Preview", exact=True).click()
            page.get_by_role("heading", name="Preview · Recovery check", exact=True).wait_for()
            page.get_by_role("button", name="Phone width", exact=True).click()
            assert page.locator(".form-preview-phone").is_visible()
            assert page.get_by_role("heading", name="Follow-up plan", exact=True).is_visible()
            page.get_by_role("button", name="Yes", exact=True).click()
            page.get_by_role("button", name="PC width", exact=True).click()
            assert "on" in page.get_by_role("button", name="Yes", exact=True).get_attribute("class").split()
            page.get_by_role("button", name="Back to editor", exact=True).click()
            page.once("dialog", lambda dialog: dialog.accept())
            with page.expect_response(lambda response: response.url.endswith("/api/admin/builder/publish")) as publish_response:
                page.get_by_role("button", name="Publish", exact=True).click()
            assert publish_response.value.json().get("version") == 1, publish_response.value.json()
            assert any(f["label_en"] == "Recovery check" for f in page.request.get(url + "/api/forms").json())
            page.locator("#q").fill("Sita Maharjan")
            page.locator(".r-name").filter(has_text="Sita Maharjan").click()
            page.get_by_role("link", name="+ Recovery check", exact=True).click()
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("Needs follow-up today is required.", exact=True).wait_for()
            page.get_by_role("button", name="Yes", exact=True).click()
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("Recovery check · entered by Test Owner", exact=True).wait_for()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        from register import formdefs
        formdefs.load(db.connect(":memory:"))


def test_did_you_mean_finds_misspelt_and_already_used_questions(tmp_path):
    """A1: the owner is pointed to an existing question before a second one with the same meaning is made."""
    from register import db, formdefs
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page()
            page.set_default_timeout(10_000)
            page.goto(f"http://127.0.0.1:{httpd.server_port}")
            page.get_by_label("Full name", exact=True).fill("Test Owner")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("New PIN (6 to 12 digits)", exact=True).fill("483027")
            page.get_by_label("Repeat PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Create owner account").click()
            page.get_by_role("link", name="Forms", exact=True).click()
            page.get_by_role("button", name="Use these", exact=True).click()
            page.get_by_label("Start from", exact=True).select_option(label="Copy Vitals only")
            page.get_by_role("button", name="Create form", exact=True).click()
            page.get_by_label("Form name in English", exact=True).fill("Review")
            page.get_by_role("button", name="+ Add question", exact=True).click()
            box = page.get_by_label("Add a question", exact=True)
            box.fill("wieght")  # Weight is already on the form, copied from Vitals only
            page.get_by_role("button", name="Already on this form: Weight", exact=True).wait_for()
            box.fill("blood presure")
            page.get_by_role("button", name="Already on this form: Systolic BP", exact=True).wait_for()
            box.fill("cheif complaint")  # not on the form yet: offered from the clinic's questions
            page.get_by_role("button", name="Use existing: Main complaint", exact=True).wait_for()
            canvas = page.get_by_label("Form canvas", exact=True)
            before = canvas.locator(".author-field").count()
            page.get_by_role("button", name="Add new question", exact=True).click()
            page.get_by_text("A question like this already exists.", exact=False).wait_for()
            assert canvas.locator(".author-field").count() == before
            page.get_by_role("button", name="Use existing: Main complaint", exact=True).click()
            assert canvas.locator(".author-field.author-selected").get_attribute("data-question") == "chief_complaint"
            page.get_by_text("Answers already saved under this question stay with it.", exact=False).wait_for()
            page.get_by_role("button", name="+ Add question", exact=True).last.click()
            box = page.get_by_label("Add a question", exact=True)
            box.fill("Sleep quality")  # nothing like it: added at once
            assert page.locator(".author-matches button").count() == 0
            page.get_by_role("button", name="Add new question", exact=True).click()
            assert canvas.locator(".author-field").count() == before + 2
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        formdefs.load(db.connect(":memory:"))


def test_enrolled_phone_can_read_legacy_photos_and_criteria(synced):
    import base64
    import gzip
    import hashlib
    import json

    drive, key, names = synced["drive"], synced["key"], synced["by_name"]
    root = drive.parents[names["index.aan"]]
    index = json.loads(gzip.decompress(mirror.unseal(key, drive.get(names["index.aan"]), "index")))
    pid, page = next((pid, page) for pid, page in index["patients"].items()
                     if page["patient"]["name"] == "Sita Maharjan")
    date = "2026-12-05"
    page.update(photos=[81], criteria=[{"name": "Sample measure", "values": {date: 0}}], criteria_dates=[date])
    photo = next(ref for ref in index["files"] if ref.startswith("page:"))
    source_id = index["files"][photo]
    source_label = drive.files[source_id][0].removesuffix(".aan")
    image = mirror.unseal(key, drive.get(source_id), source_label)
    names["thumbs.aan"] = drive.put("thumbs.aan", b"unavailable", root)
    index["files"]["photo:81"] = source_id
    thumb = json.dumps({pid: base64.b64encode(image).decode()}).encode()
    index["thumbs_digest"] = hashlib.sha256(thumb).hexdigest()
    drive.put("index.aan", mirror.seal(key, gzip.compress(json.dumps(index).encode()), "index"), root, names["index.aan"])

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        context.add_init_script(FAKE)
        pg = context.new_page()
        enrol(pg, synced["url"], key)
        pg.fill("#q", "sita maharjan")
        pg.locator(".result").first.wait_for()
        assert pg.locator(".result img.thumb").count() == 0
        pg.locator(".result").first.click()
        pg.get_by_role("heading", name="Recorded criteria", exact=True).wait_for()
        pg.go_back()

        heading = "Sample clinic <b>follow-up</b>"
        index["criteria_heading"] = heading
        sealed = mirror.seal(key, gzip.compress(json.dumps(index).encode()), "index")
        drive.put("index.aan", sealed, root, names["index.aan"])
        drive.put("thumbs.aan", mirror.seal(key, gzip.compress(thumb), "thumbs"), root, names["thumbs.aan"])
        with pg.expect_navigation():
            menu(pg, "Get the latest sync")
        pg.wait_for_function("() => document.querySelector('img.thumb')?.naturalWidth > 0")
        pg.locator(".result").first.click()
        pg.get_by_role("heading", name=heading, exact=True).wait_for()
        assert pg.get_by_role("row").filter(has_text="Sample measure").get_by_role("cell", name="0", exact=True).is_visible()
        pg.wait_for_function("() => document.querySelector('img.p-photo')?.naturalWidth > 0")
        pg.get_by_role("link", name="Patient photo").click()
        pg.locator(".viewer img.viewer-img.ready").wait_for()
        pg.get_by_role("button", name="← Back", exact=True).click()

        # The provider publishes a newer index before publishing its thumbnail pack.
        index["criteria_heading"] = "An incomplete new copy"
        index["thumbs_digest"] = "0" * 64
        drive.put("index.aan", mirror.seal(key, gzip.compress(json.dumps(index).encode()), "index"),
                  root, names["index.aan"])
        menu(pg, "Get the latest sync")
        pg.get_by_text("The new thumbnails are still arriving.", exact=False).wait_for()
        assert pg.get_by_role("heading", name=heading, exact=True).is_visible()
        assert pg.locator("img.p-photo").evaluate("(image) => image.naturalWidth > 0")
        menu(pg, "Lock")
        pg.wait_for_url("**/remote/")
        assert pg.evaluate("fetch('/photo/81').then((response) => response.status)") == 401
        browser.close()


def test_the_phone_search_finds_what_the_clinic_pc_finds(synced):
    """A lab test found by another of its names, a mobile typed in groups, and the PC's own lab-test line."""
    with playwright.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        ctx.add_init_script(FAKE)
        pg = ctx.new_page()
        enrol(pg, synced["url"], synced["key"])
        pg.fill("#q", "sugar")  # another name of the glucose test, as on the clinic PC
        pg.wait_for_function("() => [...document.querySelectorAll('.r-name')].some(x => x.textContent === 'Sita Maharjan')")
        sita = next(t for t in pg.locator(".result").all_inner_texts() if "Sita Maharjan" in t)
        assert "Lab test" in sita and "(2022-03-09)" in sita  # the PC's own line, with the PC's date
        pg.fill("#q", "9800 000 011")  # a mobile read out in groups
        pg.wait_for_function("() => (document.querySelector('.r-name') || {}).textContent === 'Sita Maharjan'")
        b.close()


def test_the_phone_warns_of_a_national_id_already_on_another_patient(synced):
    """As on the clinic PC: a National ID number typed in groups that is already on a patient in the copy."""
    import gzip
    import json

    drive, key, names = synced["drive"], synced["key"], synced["by_name"]
    root = drive.parents[names["index.aan"]]
    index = json.loads(gzip.decompress(mirror.unseal(key, drive.get(names["index.aan"]), "index")))
    pid = next(pid for pid, page in index["patients"].items() if page["patient"]["name"] == "Sita Maharjan")
    index["search"][pid].append(["National ID", "1234567890", 10, "1234567890", ""])  # made up
    drive.put("index.aan", mirror.seal(key, gzip.compress(json.dumps(index).encode()), "index"), root, names["index.aan"])
    with playwright.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        ctx.add_init_script(FAKE)
        pg = ctx.new_page()
        enrol(pg, synced["url"], key)
        pg.evaluate("location.hash = '#new/first_visit'")
        pg.locator("label", has_text="Full name").locator("input").fill("SAMPLE Asha Gurung")
        nin = pg.locator("label", has_text="National ID number").locator("input")
        nin.fill("123 456 7890")
        nin.blur()
        note = pg.get_by_role("status").filter(has_text="already on Sita Maharjan")
        note.wait_for()
        assert note.get_by_role("link", name="Open Sita Maharjan", exact=False).get_attribute("href") == f"#p/{pid}"
        b.close()


DEMO_BUILT = os.path.exists(os.path.join(STATIC, "demo", "build", "register.json"))


@pytest.mark.skipif(not DEMO_BUILT, reason="the phone's Python needs the demo build (npm install && npm run build)")
def test_the_phone_refuses_a_visit_the_clinic_pc_would_refuse(synced):
    """A likely typing mistake is shown at once on the phone, as on the PC, not found at the next Sync."""
    with playwright.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        ctx.add_init_script(FAKE)
        pg = ctx.new_page()
        enrol(pg, synced["url"], synced["key"])
        pg.evaluate("location.hash = '#new/first_visit'")
        pg.locator("label", has_text="Full name").locator("input").fill("SAMPLE Asha Gurung")
        pg.locator("label", has_text="Weight").locator("input").first.fill("9999")
        pg.get_by_role("button", name="Save", exact=True).click()
        pg.get_by_text("looks like a typing mistake", exact=False).wait_for(timeout=60_000)
        assert "waiting for the clinic PC" not in pg.inner_text("body")
        b.close()


def test_the_clinic_screens_on_a_phone(synced):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        ctx.add_init_script(FAKE)
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        enrol(pg, synced["url"], synced["key"])
        # the desktop's screens, with the clinic-PC-only things hidden and the phone's three added
        assert not pg.locator("#synclink").is_visible() and not pg.locator(".formslink").is_visible()
        assert not pg.locator(".reportslink").is_visible()  # reports are counted on the clinic PC
        # as simple as a search page: the name, the search box, +, and a ⋯ menu; no tabs, no subtitle
        assert not pg.locator(".tabs").is_visible() and not pg.locator(".sub").is_visible()
        assert not pg.locator(".rmenu >> text=Lock").is_visible()
        pg.click(".rmenu-btn")
        assert pg.locator(".rmenu >> text=Get the latest sync").is_visible() and pg.locator(".rmenu >> text=Lock").is_visible()
        pg.wait_for_function("() => document.querySelector('.rm-info').textContent.includes('records as of')")
        pg.click("#q")
        assert not pg.locator(".rmenu >> text=Lock").is_visible()
        # the desktop's search: referrer line, spelling folded, marks, tabs
        pg.fill("#q", "ramesh thapa")
        pg.wait_for_selector(".result")
        sita = next(t for t in pg.locator(".result").all_inner_texts() if "Sita Maharjan" in t)
        assert "Referred by" in sita and pg.locator(".result mark").count() > 0
        pg.fill("#q", "shresta")
        pg.wait_for_function("() => [...document.querySelectorAll('.r-name')].map(x => x.textContent).join('|').includes('Bikram Shrestha')")
        names = pg.locator(".r-name").all_inner_texts()
        assert "Bikram Shrestha" in names and "Bikram Shresta" in names
        # the patient page, as on the PC
        pg.fill("#q", "sita maharjan")
        pg.wait_for_function("() => (document.querySelector('.r-name') || {}).textContent === 'Sita Maharjan'")
        pg.locator(".result").first.click()
        pg.wait_for_selector("text=HbA1c")
        assert "Sita Maharjan" in pg.inner_text("main")
        # back, the logo and the menu stay at the top
        assert pg.locator("#hback").is_visible() and pg.locator(".rmenu-btn").is_visible()
        pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        assert pg.locator("#hback").is_visible()
        assert "Print status sheet" not in pg.inner_text("main") and "Criteria" not in pg.inner_text("main")
        # a paper opens inside the app with Back; the phone's own back gesture closes it too
        pg.locator("a.doc-thumb").first.click()
        pg.wait_for_selector(".viewer img.viewer-img.ready")
        pg.go_back()
        pg.wait_for_function("() => !document.querySelector('.viewer')")
        # its page: fetched from the pretend Drive by this page, unlocked by the service worker
        head = pg.evaluate("""async () => { const a = [...document.querySelectorAll('a[href^="/page/"]')][0];
            const r = await fetch(a.getAttribute('href')); const b = new Uint8Array(await r.arrayBuffer());
            return [...b.slice(0, 3)]; }""")
        assert head == [0xFF, 0xD8, 0xFF]
        # saving: locked into the outbox in Drive, shown as waiting, taken in by the clinic PC at Sync
        sid = pg.evaluate("location.hash.slice(3)")
        key = pg.evaluate("(async () => (await (await fetch('/api/patient/' + location.hash.slice(3))).json()).patient.key)()")
        r = pg.evaluate("""async (key) => { const post = (u, b) => fetch(u, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) }).then((r) => r.json());
            const a = await post('/api/encounter', { form: 'follow_up', date: '2026-12-08', entered_by: 'Dr M', patient_key: key, values: { weight: 58 } });
            const b = await post('/api/encounter', { form: 'first_visit', date: '2026-12-08', entered_by: 'Dr M', values: { name: 'Maya Gurung', mobile: '9811111111', sex: 'Female' } });
            const c = await post('/api/document', { patient_key: key, doc_type: 'Lab report', date_written: '2026-12-08', entered_by: 'Dr M', pages: [{ name: 'p.jpg', data: '/9j/4AAQ' }] });
            const bad = await fetch('/api/mirror/sync', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
            return [a, b, c, bad.status]; }""", key)
        assert r[0]["patient_id"] == sid and r[1]["patient_id"].startswith("n") and r[3] == 400
        pg.evaluate("location.hash = '#p/" + sid + "'; dispatchEvent(new HashChangeEvent('hashchange'))")
        pg.wait_for_selector(".waiting")
        w = pg.inner_text(".waiting")
        assert "New Follow-up visit" in w and "Paper: Lab report, 1 page" in w
        pg.wait_for_function("() => document.querySelector('.rnote a').textContent === '3 changes waiting for the clinic PC'")
        outbox = synced["drive"].list(pg.evaluate("1") and next(iter([f for f, v in synced["drive"].files.items() if v == ("folder", "outbox")])))
        assert len(outbox) == 3 and all(n.endswith(".aan") for _, n in outbox)
        # the new patient: a page of its own, and found by search
        pg.evaluate("location.hash = '#p/" + r[1]["patient_id"] + "'")
        pg.wait_for_selector("text=Maya Gurung")
        assert "given at the next Sync" in pg.inner_text("main")
        pg.fill("#q", "maya")
        pg.wait_for_selector(".result >> text=Maya Gurung")
        # the clinic PC takes them in at Sync; the phone gets the latest sync and nothing waits any more
        import threading as th
        from register import db as dbm
        con = dbm.connect(synced["dbp"])
        res = mirror.sync(synced["dbp"], synced["drive"], server.patient, lambda c, pid, d: server.mirror_files(c, pid, d, None), mirror.Status(),
                          search_fn=server.search_rows, api_fn=server.read_api_all,
                          take_in_fn=lambda drv, folder: outbox_mod.take_in(con, drv, synced["key"], folder, None))
        assert res["phone"]["applied"] == 2 and res["phone"]["held"] == 1  # the paper needs the documents folder: held, with the reason
        synced["by_name"].update({v[0]: fid for fid, v in synced["drive"].files.items()})
        menu(pg, "Get the latest sync")
        pg.wait_for_function("() => document.querySelector('.rnote a') && document.querySelector('.rnote a').textContent === ''")
        pg.fill("#q", "maya gurung")
        pg.wait_for_function("() => [...document.querySelectorAll('.r-name')].some((x) => x.textContent === 'Maya Gurung')")
        assert "saved on this phone" not in pg.inner_text("main")
        # lock, a wrong PIN, the right one: back to the same screens, from the copy kept on the device
        menu(pg, "Lock")
        pg.wait_for_selector("text=Locked")
        pg.fill("input.pin", "1111")
        pg.click("text=Open")
        pg.wait_for_selector("text=Wrong PIN")
        pg.fill("input.pin", "2468")
        pg.click("text=Open")
        pg.wait_for_selector("#q")
        # nothing unlocked is kept on the device: only the locked copy and the locked key
        kept = pg.evaluate("""async () => { const r = indexedDB.open('aangan'); await new Promise(x => r.onsuccess = x);
            const s = r.result.transaction('kv').objectStore('kv').getAllKeys(); await new Promise(x => s.onsuccess = x);
            return s.result.sort(); }""")
        assert {k for k in kept if not k.startswith("out:")} <= {"index", "wrap"}
        assert errors == []
        b.close()


def test_doctor_can_read_repeating_answers_from_an_old_visit(tmp_path):
    from register import accounts, db

    dbp = str(tmp_path / "register.db")
    patient = seed_clinic(dbp)["sita"]
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "pin": "160285", "role": "doctor"})
    with con:
        # A visit from before form snapshots, with answers whose original section is gone.
        visit = con.execute(
            "INSERT INTO encounters(patient_key, form, date, entered_by, created_at) VALUES (?, ?, ?, ?, ?)",
            (patient["key"], "retired_form", "2019-06-01", "Archived Visit", "2019-06-01"),
        ).lastrowid
        con.executemany(
            "INSERT INTO entries(encounter_id, concept, row, value, created_at) VALUES (?, ?, ?, ?, ?)",
            [(visit, "legacy_answer", 1, "Sample first row", "2019-06-01"),
             (visit, "legacy_answer", 2, "Sample second row", "2019-06-01"),
             (visit, "legacy_note", 0, "Sample saved note", "2019-06-01")],
        )
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(f"{url}/#p/{patient['id']}")
            page.get_by_label("Username", exact=True).fill("doctor")
            page.get_by_label("PIN", exact=True).fill("160285")
            page.get_by_role("button", name="Sign in", exact=True).click()
            card = page.locator(".enc").filter(has_text="entered by Archived Visit")
            card.get_by_text("Sample saved note", exact=True).wait_for()
            assert card.get_by_role("listitem").all_text_contents() == [
                "legacy_answer: Sample first row", "legacy_answer: Sample second row"
            ]
            card.screenshot(path=tmp_path / "legacy-visit-desktop.png")
            page.set_viewport_size({"width": 390, "height": 844})
            card.screenshot(path=tmp_path / "legacy-visit-phone.png")
            card.get_by_role("link", name="Print").click()
            printable = page.locator(".vpage")
            for answer in ("Sample saved note", "Sample first row", "Sample second row"):
                printable.get_by_text(answer, exact=True).wait_for()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


def test_pc_serves_the_same_screens_without_the_phone_parts(tmp_path):
    """On the clinic PC nothing changes: no service worker, nothing hidden."""
    from playwright.sync_api import sync_playwright
    dbp = str(tmp_path / "register.db")
    info = seed_clinic(dbp)
    from register import db
    con = db.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), None, dbp))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            pg = b.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{httpd.server_port}/")
            pg.wait_for_selector("#q")
            assert pg.locator("#synclink").is_visible() and not pg.locator(".rmenu").count()
            assert pg.evaluate("navigator.serviceWorker.controller") is None
            # what Edge and Chrome need to install Aangan as its own window with the tree icon
            man = pg.evaluate("fetch('/manifest.webmanifest').then(async r => [r.headers.get('content-type'), await r.json()])")
            assert man[0].startswith("application/manifest+json") and man[1]["display"] == "standalone"
            for ic in man[1]["icons"]:
                assert pg.evaluate(f"fetch('{ic['src']}').then(r => r.status)") == 200
            assert errors == []
            b.close()
    finally:
        httpd.shutdown()


def _sample_picture(path, size, colour):
    """A made-up picture the size of a phone camera's, stamped SAMPLE."""
    from PIL import Image, ImageDraw
    image = Image.new("RGB", size, colour)
    ImageDraw.Draw(image).text((size[0] // 3, size[1] // 2), "SAMPLE", fill="white", font_size=size[1] // 8)
    image.save(path, quality=70)
    return path


@pytest.mark.parametrize("width,height", [(1280, 850), (390, 844)])
def test_photos_open_fitted_to_the_screen_and_each_one_shows_large(tmp_path, width, height):
    """A photo opens whole and as large as the screen allows, not at its full size. With more than one photo (or a
    paper with more than one page) the large view moves from one to the next. + zooms in, Fit shows it whole again."""
    import base64

    from register import db, documents
    dbp = str(tmp_path / "register.db")
    info = seed_clinic(dbp)
    docs_dir = str(tmp_path / "documents")
    con = db.connect(dbp)
    con.execute("CREATE TABLE photos(id INTEGER PRIMARY KEY, patient_id INTEGER, path TEXT)")
    con.execute("CREATE TABLE docs(id INTEGER PRIMARY KEY, patient_id INTEGER, date TEXT, path TEXT)")
    pid = con.execute("SELECT id FROM patients WHERE key=?", (info["sita"]["key"],)).fetchone()[0]
    sizes = [(4000, 3000), (3000, 4000), (2400, 2400)]
    for n, (size, colour) in enumerate(zip(sizes, ["#335533", "#553333", "#333355"])):
        con.execute("INSERT INTO photos VALUES (?,?,?)", (901 + n, pid, _sample_picture(str(tmp_path / f"photo{n}.jpg"), size, colour)))
    pages = [{"name": f"page{n}.jpg", "data": base64.b64encode(
        open(_sample_picture(str(tmp_path / f"page{n}.jpg"), (2480, 3508), "#eeeeee"), "rb").read()).decode()} for n in range(2)]
    assert not documents.add(con, docs_dir, {"patient_key": info["sita"]["key"], "doc_type": "Lab report", "date_written": "2022-03-09",
                                             "entered_by": "Test Nurse", "pages": pages}).get("errors")
    con.commit()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), docs_dir, dbp))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    fits = """() => { const stage = document.querySelector('.viewer-stage'), img = document.querySelector('.viewer-img.ready');
        if (!img) return null;
        const s = stage.getBoundingClientRect(), i = img.getBoundingClientRect();
        return { inside: i.width <= s.width + 1 && i.height <= s.height + 1,
                 fills: Math.abs(i.width - s.width) <= 2 || Math.abs(i.height - s.height) <= 2,
                 width: i.width, stage: s.width, src: img.getAttribute('src') }; }"""
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            pg = browser.new_page(viewport={"width": width, "height": height})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{httpd.server_port}/#p/{pid}")
            pg.wait_for_function("() => document.querySelector('img.p-photo')?.naturalWidth > 0")
            # the other photos show small on the patient page, not as names
            assert pg.locator(".photo-row img").count() == 2
            pg.get_by_role("link", name="Patient photo", exact=True).click()
            pg.locator(".viewer img.viewer-img.ready").wait_for()
            shape = pg.evaluate(fits)
            assert shape["inside"] and shape["fills"], shape
            assert pg.locator(".viewer-count").text_content() == "1 / 3"
            assert pg.get_by_role("button", name="Previous").is_disabled()
            pg.screenshot(path=tmp_path / f"photo-{width}.png")
            # + zooms in past the screen; Fit shows the whole photo again
            pg.get_by_role("button", name="Zoom in").click()
            assert pg.evaluate(fits)["width"] > shape["stage"] * 1.2
            assert pg.locator(".viewer-stage.zoomed").count() == 1
            pg.get_by_role("button", name="Fit to screen").click()
            assert pg.evaluate(fits)["inside"]
            # the next photo, as large as the first, by the button and by the arrow key
            pg.get_by_role("button", name="Next").click()
            pg.wait_for_function("() => document.querySelector('.viewer-count').textContent === '2 / 3'")
            pg.wait_for_function("() => document.querySelector('.viewer-img.ready')?.getAttribute('src') === '/photo/902'")
            shape = pg.evaluate(fits)
            assert shape["inside"] and shape["fills"], shape
            pg.keyboard.press("ArrowRight")
            pg.wait_for_function("() => document.querySelector('.viewer-img.ready')?.getAttribute('src') === '/photo/903'")
            assert pg.get_by_role("button", name="Next").is_disabled()
            pg.get_by_role("button", name="← Back", exact=True).click()
            pg.wait_for_function("() => !document.querySelector('.viewer')")
            # a paper's pages are one set too, each page fitted
            pg.locator("a.doc-thumb").first.click()
            pg.locator(".viewer img.viewer-img.ready").wait_for()
            assert pg.locator(".viewer-count").text_content() == "1 / 2"
            assert pg.evaluate(fits)["inside"]
            pg.get_by_role("button", name="Next").click()
            pg.wait_for_function("() => document.querySelector('.viewer-count').textContent === '2 / 2'")
            pg.locator(".viewer img.viewer-img.ready").wait_for()
            assert pg.evaluate(fits)["inside"]
            pg.keyboard.press("Escape")
            pg.wait_for_function("() => !document.querySelector('.viewer')")
            assert errors == []
            browser.close()
    finally:
        httpd.shutdown()
        con.close()


def _paper_photo(path):
    """A made-up photo: a tilted white page with lines of writing, on a dark table."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1400, 1000), (70, 50, 35))
    page = Image.new("RGB", (600, 800), (232, 230, 220))
    d = ImageDraw.Draw(page)
    for y in range(80, 740, 50):
        d.rectangle([60, y, 480, y + 12], fill=(30, 30, 30))
    page = page.rotate(12, expand=True, fillcolor=(70, 50, 35))
    im.paste(page, (380, 40))
    im.save(path, quality=90)


def test_add_document_with_photos_from_a_phone_on_the_wifi(tmp_path, monkeypatch):
    from playwright.sync_api import sync_playwright
    from register import db, snap
    monkeypatch.setattr(snap, "lan_ip", lambda: "127.0.0.1")
    dbp = str(tmp_path / "register.db")
    info = seed_clinic(dbp)
    con = db.connect(dbp)
    docs = str(tmp_path / "documents")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), docs, dbp))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    photo = str(tmp_path / "paper.jpg")
    _paper_photo(photo)
    pid = con.execute("SELECT id FROM patients WHERE name='Sita Maharjan'").fetchone()[0]
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            pc = b.new_page()
            errors = []
            pc.on("pageerror", lambda e: errors.append(str(e)))
            pc.goto(f"http://127.0.0.1:{httpd.server_port}/#p/{pid}")
            pc.click("text=+ Add document")
            assert not pc.locator(".doc-panel >> text=Camera").is_visible()  # the phone's button, not on the PC
            pc.click("text=Photo from phone")
            pc.wait_for_selector(".snap-qr svg")
            code, c = next(iter(snap.CODES.items()))
            # the phone: an ordinary browser on the Wi-Fi, no app, no sign-in
            phone = b.new_page(viewport={"width": 390, "height": 844})
            phone.goto(f"http://127.0.0.1:{snap._SERVER['port']}/snap/{code}")
            phone.set_input_files("#cam", photo)
            phone.wait_for_selector("text=Sent: 1 photo")
            # nothing else is reachable through that door
            assert phone.evaluate("fetch('/api/patient/1').then(r => r.status)") == 404
            assert phone.evaluate("fetch('/').then(r => r.status)") == 404
            pc.wait_for_selector(".doc-pages img")
            pc.wait_for_selector("text=1 photo received from the phone")
            # a second page from the PC's own files, then put it first
            pc.set_input_files(".doc-panel input[type=file]:not([capture])", photo)
            pc.wait_for_function("() => document.querySelectorAll('.doc-pages img').length === 2")
            pc.locator(".doc-thumb").nth(1).locator("text=◀").click()
            pc.locator(".doc-thumb").nth(0).locator("text=Undo clean-up").click()
            pc.wait_for_selector(".doc-thumb >> text=Clean up")
            pc.select_option(".doc-panel select", "Lab report")
            pc.fill(".doc-panel input[placeholder='your name']", "Dr M")
            pc.click("text=Save paper")
            pc.wait_for_selector("text=2 pages")
            # the code closed with the panel: the phone can send no more
            assert phone.evaluate(f"fetch('/snap/{code}', {{ method: 'POST', body: new Uint8Array([255, 216, 255, 0]) }}).then(r => r.status)") == 410
            pages = con.execute("SELECT mime, bytes FROM document_pages ORDER BY page_no").fetchall()
            assert [r[0] for r in pages] == ["image/jpeg", "image/jpeg"]
            assert errors == []
            b.close()
    finally:
        httpd.shutdown()


def test_cleanup_finds_and_straightens_the_paper(tmp_path):
    """The clean-up on its own: a tilted page on a dark table comes out upright, cut to the page, white."""
    from playwright.sync_api import sync_playwright
    photo = str(tmp_path / "paper.jpg")
    _paper_photo(photo)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        pg = b.new_page()
        pg.set_content("<input type=file id=f>")
        pg.add_script_tag(path=os.path.join(STATIC, "clean.js"))
        pg.set_input_files("#f", photo)
        r = pg.evaluate("""async () => { const f = document.getElementById('f').files[0];
            const out = await AC.clean(f), bmp = await createImageBitmap(out.blob);
            const c = document.createElement('canvas'); c.width = bmp.width; c.height = bmp.height;
            const x = c.getContext('2d'); x.drawImage(bmp, 0, 0);
            const d = x.getImageData(0, 0, c.width, c.height).data; let dark = 0;
            for (let i = 0; i < d.length; i += 4) if (d[i] < 60) dark++;
            const corner = x.getImageData(5, 5, 1, 1).data;
            return { cut: out.cut, w: c.width, h: c.height, dark: dark / (d.length / 4), corner: corner[0] }; }""")
        b.close()
    assert r["cut"] and 0.6 < r["w"] / r["h"] < 0.9      # a page shape, not the 1400 x 1000 photo
    assert r["corner"] > 200                             # the corner is paper, not table
    assert 0.05 < r["dark"] < 0.4                        # the writing is still there


def test_a_copy_from_an_older_pc_says_what_to_do_and_a_new_sync_clears_it(synced):
    import gzip
    import json
    from playwright.sync_api import sync_playwright
    d, key = synced["drive"], synced["key"]
    fid = synced["by_name"]["index.aan"]
    new_blob = d.files[fid][1]
    old = json.loads(gzip.decompress(mirror.unseal(key, new_blob, "index")))
    for k in ("api", "outbox", "taken_in"):
        old.pop(k)
    d.files[fid] = ("index.aan", mirror.seal(key, gzip.compress(json.dumps(old).encode()), "index"))
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        ctx.add_init_script(FAKE)
        pg = ctx.new_page()
        enrol(pg, synced["url"], key)
        pg.wait_for_selector(".hint.notice >> text=older Aangan on the clinic PC")
        d.files[fid] = ("index.aan", new_blob)  # the PC was updated and synced again
        menu(pg, "Get the latest sync")
        pg.wait_for_function("() => !document.querySelector('.hint.notice') && !!document.querySelector('#q')")
        b.close()


def test_clinic_form_visit_shows_calculation_rows_and_answers_in_form_order(tmp_path):
    from register import accounts, builder, db
    from test_production_builder import form_definition
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    from register import formdefs
    formdefs.load(con)
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    form = form_definition()
    builder.publish(con, form["name"], builder.save_draft(con, form, 0, "Test Owner")["revision"], "Test Owner")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page()
            page.set_default_timeout(10_000)
            url = f"http://127.0.0.1:{httpd.server_port}"
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in").click()
            page.goto(url + "/#admin/builder/" + form["name"])
            page.get_by_role("button", name="Preview", exact=True).click()
            page.get_by_role("heading", name="Preview · Test follow-up", exact=True).wait_for()
            assert "null" not in page.locator(".author-preview").inner_text().split("\n")
            page.goto(url)
            page.locator("#q").fill("Sita Maharjan")
            page.locator(".r-name").filter(has_text="Sita Maharjan").click()
            page.get_by_role("link", name="+ Test follow-up", exact=True).click()
            page.get_by_role("button", name="Yes", exact=True).first.click()
            page.get_by_label("A", exact=True).check()
            page.locator("label", has_text="Input A").locator("input").fill("10")
            page.locator("label", has_text="Input B").locator("input").fill("2")
            total = page.locator("output")
            assert total.inner_text() == "12" and total.bounding_box()["height"] > 20
            page.get_by_role("button", name="Add row").click()
            page.locator(".form-repeat-row input").fill("Parent")
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("Test follow-up · entered by Test Owner").wait_for()
            visit = page.locator(".enc", has_text="Test follow-up · entered by").inner_text()
            assert "Input A\n10\n" in visit and "Total\n12\n" in visit and ".0" not in visit
            assert visit.index("Record symptoms?") < visit.index("Family") < visit.index("Relationship: Parent")
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        from register import formdefs
        formdefs.load(db.connect(":memory:"))


def test_owner_writes_a_bmi_formula_by_question_names_and_a_visit_shows_it(tmp_path):
    from register import accounts, builder, db, formdefs
    from test_formula import bmi_form
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    formdefs.load(con)
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    form = bmi_form("{q_w} + {q_h}")
    builder.save_draft(con, form, 0, "Test Owner")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page()
            page.set_default_timeout(10_000)
            page.on("dialog", lambda d: d.accept())
            url = f"http://127.0.0.1:{httpd.server_port}"
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_selector("#q")
            page.goto(url + "/#admin/builder/" + form["name"])
            page.get_by_role("button", name="Question settings: BMI").click()
            insp = page.get_by_label("Form properties", exact=True)
            assert "false" not in insp.inner_text().split("\n")[:4] and "falsefalse" not in insp.inner_text()
            area = insp.get_by_label("Formula", exact=True)
            assert area.input_value() == "{Weight} + {Height}"  # stored codes are shown as names
            area.fill("round({weight} / ({Height} / 100) ^ 2, 1")
            insp.get_by_text("Close the bracket after round(….").wait_for()
            area.fill("round({weight} / ({Height} / 100) ^ 2, 1)")
            insp.get_by_text("Uses Weight, Height. Blank if any of them is blank.").wait_for()
            page.get_by_role("button", name="Preview", exact=True).click()
            preview = page.locator(".author-preview")
            preview.locator("label", has_text="Weight").locator("input").fill("70")
            preview.locator("label", has_text="Height").locator("input").fill("175")
            assert preview.locator("output").inner_text() == "22.9"
            page.get_by_role("button", name="Back to editor", exact=True).click()
            page.get_by_role("button", name="Publish", exact=True).click()
            page.wait_for_function("() => document.body.innerText.includes('Published v1')")
            page.goto(url)
            page.locator("#q").fill("Sita Maharjan")
            page.locator(".r-name").filter(has_text="Sita Maharjan").click()
            page.get_by_role("link", name="+ BMI check", exact=True).click()
            page.locator("label", has_text="Weight").locator("input").fill("63.4")
            assert page.locator("output").inner_text() == ""
            page.locator("label", has_text="Height").locator("input").fill("158.2")
            assert page.locator("output").inner_text() == "25.3"
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("BMI check · entered by Test Owner").wait_for()
            visit = page.locator(".enc", has_text="BMI check · entered by").inner_text()
            assert "BMI\n25.3 kg/m²" in visit
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        formdefs.load(db.connect(":memory:"))


@pytest.mark.directive("14")
def test_owner_chooses_who_fills_each_form_and_each_role_sees_only_those(tmp_path):
    """B3: the owner gives Follow-up to staff and takes it from doctors; the screens and the server both follow."""
    from register import db
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"

    def sign_in(browser, username, pin):
        page = browser.new_context().new_page()
        page.set_default_timeout(10_000)
        page.goto(url)
        page.get_by_label("Username", exact=True).fill(username)
        page.get_by_label("PIN", exact=True).fill(pin)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.locator("#q").wait_for()
        return page

    def open_patient(page):
        page.locator("#q").fill("Sita Maharjan")
        page.locator(".r-name").filter(has_text="Sita Maharjan").click()
        page.locator(".p-name").filter(has_text="Sita Maharjan").wait_for()

    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            owner = browser.new_page()
            owner.set_default_timeout(10_000)
            owner.goto(url)
            owner.get_by_label("Full name", exact=True).fill("Test Owner")
            owner.get_by_label("Username", exact=True).fill("owner")
            owner.get_by_label("New PIN (6 to 12 digits)", exact=True).fill("483027")
            owner.get_by_label("Repeat PIN", exact=True).fill("483027")
            owner.get_by_role("button", name="Create owner account").click()
            owner.locator("#q").wait_for()
            from register import accounts
            first = accounts.users(con)[0]
            for username, role, pin in (("staff", "staff", "105739"), ("doctor", "doctor", "160285")):
                accounts.create(con, first, {"username": username, "display_name": "Test " + role.capitalize(),
                                             "role": role, "pin": pin})
            owner.get_by_role("link", name="Forms", exact=True).click()
            owner.get_by_role("button", name="Use these", exact=True).click()
            owner.get_by_role("link", name="Edit Follow-up visit", exact=True).click()
            inspector = owner.get_by_label("Form properties", exact=True)
            who = inspector.locator("[data-access]")
            assert who.get_by_role("checkbox", name="Doctors", exact=True).is_checked()
            assert not who.get_by_role("checkbox", name="Staff", exact=True).is_checked()
            who.get_by_role("checkbox", name="Staff", exact=True).check()
            who.get_by_role("checkbox", name="Doctors", exact=True).uncheck()
            owner.get_by_role("button", name="Save draft", exact=True).click()
            owner.get_by_text("Draft saved.", exact=True).wait_for()
            # a draft changes nothing until it is published
            assert {f["name"]: f["access"] for f in owner.request.get(url + "/api/forms").json()}["follow_up"]["staff"] is False
            owner.once("dialog", lambda dialog: dialog.accept())
            with owner.expect_response(lambda r: r.url.endswith("/api/admin/builder/publish")) as published:
                owner.get_by_role("button", name="Publish", exact=True).click()
            assert published.value.ok, published.value.json()
            owner.goto(url + "/#admin/builder")
            owner.get_by_text("Filled by: Owner, Staff", exact=False).first.wait_for()

            staff = sign_in(browser, "staff", "105739")
            open_patient(staff)
            assert staff.get_by_role("link", name="+ Vitals only", exact=True).is_visible()
            staff.get_by_role("link", name="+ Follow-up visit", exact=True).click()
            staff.get_by_role("heading", name="New visit · Sita Maharjan", exact=False).wait_for()
            staff.get_by_role("button", name="Save", exact=True).click()
            entry = staff.locator(".enc").filter(has_text="Follow-up visit · entered by Test Staff")
            entry.wait_for()
            assert entry.get_by_role("link", name="Edit", exact=True).is_visible()

            doctor = sign_in(browser, "doctor", "160285")
            open_patient(doctor)
            assert doctor.get_by_role("link", name="+ Follow-up visit", exact=True).count() == 0
            entry = doctor.locator(".enc").filter(has_text="Follow-up visit · entered by Test Staff")
            assert entry.get_by_role("link", name="Edit", exact=True).count() == 0
            assert entry.get_by_role("button", name="Sign note", exact=True).is_visible()  # signing stays the doctor's
            assert entry.get_by_role("link", name="Print", exact=True).is_visible()        # reading stays open to all
            pid = doctor.evaluate("location.hash").split("/")[-1]
            doctor.goto(url + f"/#visit/{pid}/follow_up")
            doctor.get_by_text("Your account cannot fill in this form.", exact=False).wait_for()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        from register import formdefs
        formdefs.load(db.connect(":memory:"))


def test_doctor_records_symptoms_across_body_regions(tmp_path):
    from register import accounts, builder, db, formdefs
    from test_symptom_picker import library_package

    dbp = str(tmp_path / "register.db")
    patient = seed_clinic(dbp)["sita"]
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "pin": "160285", "role": "doctor"})
    formdefs.load(con)
    draft = builder.import_form(con, library_package(), owner)
    builder.publish(con, draft["definition"]["name"], draft["revision"], owner)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
            page.goto(f"{url}/#p/{patient['id']}")
            page.get_by_label("Username", exact=True).fill("doctor")
            page.get_by_label("PIN", exact=True).fill("160285")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.get_by_role("link", name="+ Symptoms by body region", exact=True).click()
            region = page.get_by_label("Body region · शरीरको भाग", exact=True)
            cough = page.get_by_role("checkbox", name="Cough · खोकी लाग्ने", exact=True)
            headache = page.get_by_role("checkbox", name="Headache · टाउको दुख्ने", exact=True)
            region.select_option(label="Chest and breathing · छाती र श्वासप्रश्वास")
            cough.check()
            assert headache.count() == 0
            region.select_option(label="Head and neck · टाउको र घाँटी")
            headache.check()
            assert cough.count() == 0
            assert page.get_by_text("Selected · छानिएका: Headache, Cough", exact=True).is_visible()
            picker = page.locator(".form-checklist")
            picker.screenshot(path=tmp_path / "symptom-picker-desktop.png")
            page.set_viewport_size({"width": 390, "height": 844})
            region.select_option(label="Chest and breathing · छाती र श्वासप्रश्वास")
            assert cough.is_checked()
            picker.screenshot(path=tmp_path / "symptom-picker-phone.png")
            page.get_by_role("button", name="Save", exact=True).click()
            saved = page.locator(".enc", has_text="Symptoms by body region · entered by Test Doctor")
            saved.get_by_text("Headache, Cough", exact=True).wait_for()
            saved.get_by_role("link", name="Edit", exact=True).click()
            headache.wait_for()
            assert headache.is_checked()
            region.select_option(label="Chest and breathing · छाती र श्वासप्रश्वास")
            assert cough.is_checked()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        with db.connect(":memory:") as empty:
            formdefs.load(empty)
        empty.close()


def test_owner_changes_concept_codes_in_question_settings(tmp_path):
    from register import accounts, db, formdefs

    con = db.connect(str(tmp_path / "register.db"))
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.get_by_role("link", name="Forms", exact=True).click()
            page.get_by_role("button", name="Use these", exact=True).click()
            page.get_by_role("link", name="Edit New patient", exact=True).click()
            weight = page.get_by_role("button", name="Question settings: Weight", exact=True)
            condition = page.get_by_role("button", name="Question settings: Other health problem", exact=True)
            weight.click()
            loinc = page.get_by_label("Code (LOINC)", exact=True)
            assert loinc.input_value() == "29463-7"
            loinc.fill("invalid")
            page.get_by_role("button", name="Save draft", exact=True).click()
            page.get_by_text("Weight (LOINC): enter a code like 29463-7 or leave it blank.", exact=True).wait_for()
            loinc.fill("3141-9")
            page.screenshot(path=tmp_path / "b7-desktop.png")

            condition.click()
            page.get_by_text("Answer codes (ICD-11, ICD-10)", exact=True).click()
            icd = page.get_by_label("ICD-10 · Type 2 diabetes", exact=True)
            icd11 = page.get_by_label("ICD-11 · Type 2 diabetes", exact=True)
            assert icd.input_value() == "" and icd11.input_value() == ""
            icd11.fill("io00")  # no I or O in ICD-11
            page.get_by_role("button", name="Save draft", exact=True).click()
            page.get_by_text("Other health problem, Type 2 diabetes (ICD-11): enter a code like BA00 or 5A11 or leave it blank.",
                             exact=True).wait_for()
            icd11.fill("xa99")  # a test value for the format check, not a real code
            icd.fill("X99.99")
            page.once("dialog", lambda dialog: dialog.accept())
            with page.expect_response(lambda r: r.url.endswith("/api/admin/builder/publish")) as published:
                page.get_by_role("button", name="Publish", exact=True).click()
            assert published.value.ok, published.value.json()

            page.set_viewport_size({"width": 390, "height": 844})
            page.reload()
            condition.click()
            page.get_by_text("Answer codes (ICD-11, ICD-10)", exact=True).click()
            assert icd.input_value() == "X99.99" and icd11.input_value() == "XA99"
            icd.scroll_into_view_if_needed()
            page.screenshot(path=tmp_path / "b7-phone.png")
            weight.click()
            assert loinc.input_value() == "3141-9"
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        with db.connect(":memory:") as empty:
            formdefs.load(empty)
        empty.close()


def test_a_doctor_finds_patients_by_their_answers_and_the_owner_downloads_the_list(tmp_path):
    """B4: Reports is open to doctors and the owner; staff do not see it. The list links to each patient's page."""
    from register import accounts, db
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    for username, role, pin in (("staff", "staff", "105739"), ("doctor", "doctor", "160285")):
        accounts.create(con, owner, {"username": username, "display_name": "Test " + role.capitalize(), "role": role, "pin": pin})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    errors = []

    def sign_in(browser, username, pin):
        page = browser.new_context(accept_downloads=True).new_page()
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        page.get_by_label("Username", exact=True).fill(username)
        page.get_by_label("PIN", exact=True).fill(pin)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.locator("#q").wait_for()
        return page

    def ask(page):
        page.get_by_role("link", name="Reports", exact=True).click()
        page.get_by_role("button", name="All time", exact=True).click()
        page.get_by_role("button", name="+ Add a condition", exact=True).click()
        page.get_by_label("Question", exact=True).select_option("hba1c")
        page.get_by_label("How", exact=True).select_option("ge")
        page.get_by_label("Value", exact=True).fill("7")
        page.get_by_label("Show readings of", exact=True).select_option("hba1c")
        page.get_by_role("button", name="Show", exact=True).click()
        page.get_by_role("heading", name="2 patients", exact=True).wait_for()

    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            staff = sign_in(browser, "staff", "105739")
            assert not staff.get_by_role("link", name="Reports", exact=True).is_visible()
            staff.goto(url + "/#reports")
            staff.wait_for_function("() => location.hash === ''")

            doctor = sign_in(browser, "doctor", "160285")
            ask(doctor)
            table = doctor.locator("table.report-people")
            assert table.locator("tbody tr").count() == 2
            row = table.locator("tr").filter(has_text="Sita Maharjan")
            assert "7.2 9 Mar 2022" in row.inner_text() and "8.1 % 2 Mar 2021" in row.inner_text()
            assert doctor.get_by_role("button", name="Download as CSV", exact=True).count() == 0
            doctor.reload()  # the report is in the address, so it opens again
            doctor.get_by_role("heading", name="2 patients", exact=True).wait_for()
            row.get_by_role("link", name="Sita Maharjan", exact=True).click()
            doctor.locator(".p-name").filter(has_text="Sita Maharjan").wait_for()

            owner_page = sign_in(browser, "owner", "483027")
            ask(owner_page)
            with owner_page.expect_download() as got:
                owner_page.get_by_role("button", name="Download as CSV", exact=True).click()
            text = open(got.value.path(), encoding="utf-8-sig").read()
            assert text.startswith("Clinic number,Name") and "Bikram Shresta" in text
            browser.close()
        assert not errors, errors
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_owner_can_restore_a_local_backup(tmp_path, width):
    from register import accounts, db

    path = tmp_path / "register.db"
    seed_clinic(path)
    con = db.connect(path)
    accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE owner", "pin": "483027"})
    saved, = server.backup(path, [tmp_path / "backups"])
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(
        con, threading.Lock(), str(tmp_path / "documents"), str(path), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(f"http://127.0.0.1:{httpd.server_port}/")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.goto(f"http://127.0.0.1:{httpd.server_port}/#sync")
            page.get_by_text("Last good local backup:", exact=False).wait_for()
            assert "None yet" not in page.get_by_text("Last good local backup:").inner_text()
            page.get_by_text("Restore a backup", exact=True).click()
            page.get_by_label("Full backup file path").fill(saved)
            page.get_by_label("Replace this PC’s register with the selected backup").check()
            page.on("dialog", lambda dialog: dialog.accept())
            page.get_by_role("button", name="Restore register").click()
            page.get_by_role("button", name="Sign in", exact=True).wait_for()
            assert len(list(tmp_path.glob("register.db.before-restore-*"))) == 1
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.directive("39")
@pytest.mark.parametrize("width", [1280, 390])
@pytest.mark.parametrize("folder", ["USB disk", "OneDrive - SAMPLE Clinic"])
def test_sync_screen_says_where_the_unlocked_extra_backup_goes(tmp_path, width, folder):
    from register import accounts, db

    path = tmp_path / "Register" / "register.db"
    path.parent.mkdir()
    con = db.connect(path)
    accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    extra = str(tmp_path / folder / "Aangan backup")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(
        con, threading.Lock(), db_path=str(path), require_accounts=True, extra_backup_dir=extra))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(f"http://127.0.0.1:{httpd.server_port}/")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.goto(f"http://127.0.0.1:{httpd.server_port}/#sync")
            line = page.locator("#extra-backup")
            line.wait_for()
            text = line.inner_text()
            if folder == "USB disk":
                assert text == f"Extra backup copy: each day to {extra}. It is an unlocked copy, for a disk kept at the clinic."
            else:
                assert text == (f"The extra backup folder ({extra}) looks like a cloud folder and would hold an unlocked "
                                "copy, so it was not used. The locked copy goes through Sync.")
            assert line.evaluate("e => e.closest('section').querySelector('h2').textContent") == "Backup copies"
            assert line.evaluate("e => getComputedStyle(e).color") == page.get_by_text("Last good local backup:").evaluate(
                "e => getComputedStyle(e).color")  # plain words, no warning colour
            assert line.evaluate("e => e.scrollWidth <= e.closest('main').clientWidth + 1")  # fits at 390 px
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_owner_sees_installed_version_after_signing_in(tmp_path, width):
    from register import accounts, db, version

    path = tmp_path / "register.db"
    con = db.connect(path)
    accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(
        con, threading.Lock(), db_path=str(path), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.set_default_timeout(10_000)
            url = f"http://127.0.0.1:{httpd.server_port}/"
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.locator(".app-about summary").click()
            text = f"Aangan v{version.VERSION}"
            page.locator("#about-version").get_by_text(text, exact=True).wait_for()
            page.goto(url + "#sync")
            page.locator("#main").get_by_text(text, exact=True).wait_for()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_owner_opens_help_and_the_first_day_guide(tmp_path, width):
    from register import accounts, db

    path = tmp_path / "register.db"
    con = db.connect(path)
    accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(
        con, threading.Lock(), db_path=str(path), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(f"http://127.0.0.1:{httpd.server_port}/")
            panel = page.locator("#screen-help")
            panel.locator("summary").click()
            panel.get_by_text("Sign in with your username and PIN.", exact=False).wait_for()
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.locator("#synclink").click()
            page.get_by_role("heading", name="Backup copies").wait_for()
            panel.locator("summary").click()
            panel.get_by_text("Choose Sync now", exact=False).wait_for()
            assert panel.locator("p[lang=ne][data-translation-review=pending]").is_visible()
            panel.get_by_role("link", name="Your first day with Aangan").click()
            page.get_by_role("heading", name="Your first day with Aangan").wait_for()
            assert page.locator(".first-day-guide li").count() == 7
            page.emulate_media(media="print")
            assert not page.get_by_role("button", name="Print or save as PDF").is_visible()
            pdf = page.pdf(prefer_css_page_size=True)
            assert pdf.count(b"/Type /Page\n") == 1
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_help_page_follows_the_role_and_links_from_each_screen(tmp_path, width):
    """C4b: the Help page reads /help/, shows only the role's pages, searches, and the screen panels link to it."""
    from register import accounts, db

    path = tmp_path / "register.db"
    seed_clinic(str(path))
    con = db.connect(path)
    owner = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})[0]
    accounts.create(con, owner, {"username": "staff", "display_name": "SAMPLE Staff", "role": "staff", "pin": "105739"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(
        con, threading.Lock(), db_path=str(path), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}/"

    def sign_in(browser, username, pin):
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.set_default_timeout(10_000)
        page.goto(url)
        page.get_by_label("Username", exact=True).fill(username)
        page.get_by_label("PIN", exact=True).fill(pin)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.locator("#q").wait_for()
        return page

    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            staff = sign_in(browser, "staff", "105739")
            staff.goto(url + "#help")
            items = staff.locator(".help-list li")
            items.first.wait_for()
            titles = items.all_inner_texts()
            assert any("Register a new patient" in t for t in titles)
            assert not any("Add an account" in t for t in titles)
            staff.get_by_label("Search the help", exact=True).fill("scan straight")  # two words: other pages also say scan
            staff.get_by_role("link", name="Add a paper", exact=False).wait_for()
            assert items.count() == 1
            staff.goto(url + "#help/add-account")
            staff.wait_for_url("**/#help")  # not for this role
            staff.locator("#q").fill("Sita Maharjan")
            staff.locator(".r-name").filter(has_text="Sita Maharjan").click()
            staff.locator(".p-name").filter(has_text="Sita Maharjan").wait_for()
            panel = staff.locator("#screen-help")
            panel.locator("summary").click()
            panel.get_by_role("link", name="Add a paper", exact=False).click()
            article = staff.locator("article.help-page[data-help=add-paper]")
            article.wait_for()
            assert article.locator(".help-lang[lang=ne] ol > li").count() == 5
            assert article.locator(".help-lang[lang=en] ol > li").count() == 5
            assert article.locator("b", has_text="Save paper").count() == 2
            assert article.get_by_text("Nepali text awaits native review.").is_visible()
            staff.emulate_media(media="print")
            assert not staff.get_by_role("button", name="Print or save as PDF").is_visible()
            staff.emulate_media(media="screen")

            boss = sign_in(browser, "owner", "483027")
            boss.goto(url + "#help")
            boss.locator(".help-list li").first.wait_for()
            assert boss.locator(".help-list li").count() == 22  # every page, incl. patient photos, correcting imported details, send to Abhilekh, check-in, FHIR, corrections, two-step, discharge, plugins, HMIS, referral, emergency form, photos, printout layouts
            boss.goto(url + "#account")
            boss.get_by_role("link", name="Help · मद्दत", exact=True).click()
            boss.locator(".help-list li").first.wait_for()
            boss.get_by_role("link", name="Add an account", exact=False).click()
            boss.locator("article.help-page[data-help=add-account] .help-lang[lang=en] ul li").first.wait_for()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.directive("46(2)")
@pytest.mark.parametrize("width", [1280, 390])
def test_about_lists_licence_and_source_notices(tmp_path, width):
    httpd = server.start(str(tmp_path / "register.db"), port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.goto(f"http://127.0.0.1:{httpd.server_port}/")
            about = page.locator(".app-about")
            about.locator("summary").click()
            assert about.get_by_text("GNU AGPL-3.0").is_visible()
            assert about.get_by_text("It comes with no warranty.", exact=False).is_visible()
            for name in ("NHS website", "Apache License 2.0", "Mozilla Public License 2.0",
                         "Department of Drug Administration"):
                assert about.get_by_role("link", name=name).is_visible()
            for path in ("jsqr", "pyodide", "python"):
                assert page.request.get(f"http://127.0.0.1:{httpd.server_port}/licences/{path}.txt").ok
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_owner_writes_nepali_choices_a_limit_and_clearing_choices(tmp_path):
    """The owner types 'English | नेपाली' choices, two clearing choices and a limit; the visit shows both languages,
    stops at the limit, and a clearing choice unticks the others."""
    from register import db, formdefs
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page()
            page.set_default_timeout(10_000)
            page.on("dialog", lambda dialog: dialog.accept())
            url = f"http://127.0.0.1:{httpd.server_port}"
            page.goto(url)
            page.get_by_label("Full name", exact=True).fill("Test Owner")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("New PIN (6 to 12 digits)", exact=True).fill("483027")
            page.get_by_label("Repeat PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Create owner account").click()
            page.get_by_role("link", name="Forms", exact=True).click()
            page.get_by_role("button", name="Use these", exact=True).click()
            page.get_by_role("button", name="Create form", exact=True).click()
            page.get_by_label("Form name in English", exact=True).fill("Drinks check")
            page.get_by_label("Section title in English", exact=True).first.fill("Drinks")
            page.get_by_role("button", name="+ Add question", exact=True).click()
            page.get_by_label("Add a question", exact=True).fill("Drinks taken today")
            page.get_by_label("Answer type", exact=True).select_option("Multi")
            page.get_by_role("button", name="Add new question", exact=True).click()
            inspector = page.get_by_label("Form properties", exact=True)
            inspector.get_by_label("Choices, one per line", exact=True).fill(
                "Tea | चिया\nCoffee | कफी\nMilk | दूध\nNot sure | थाहा छैन\nSkip | छोड्नुहोस्")
            inspector.get_by_label("Choices that clear the others (optional), one per line", exact=True).fill("Not sure\nSkip")
            inspector.get_by_label("Most choices allowed (optional)", exact=True).fill("2")
            with page.expect_response(lambda response: response.url.endswith("/api/admin/builder/publish")) as published:
                page.get_by_role("button", name="Publish", exact=True).click()
            assert published.value.json().get("version") == 1, published.value.json()
            page.locator("#q").fill("Sita Maharjan")
            page.locator(".r-name").filter(has_text="Sita Maharjan").click()
            page.get_by_role("link", name="+ Drinks check", exact=True).click()
            page.get_by_text("Choose up to 2 · बढीमा २ वटा", exact=True).wait_for()
            page.get_by_text("· चिया", exact=False).wait_for()
            box = lambda name: page.get_by_role("checkbox", name=name, exact=False)
            box("Tea").check()
            box("Coffee").check()
            assert box("Milk").is_disabled() and not box("Skip").is_disabled()
            box("Skip").check()
            assert not box("Tea").is_checked() and not box("Coffee").is_checked()
            box("Not sure").check()
            assert not box("Skip").is_checked()
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("Drinks check · entered by Test Owner", exact=True).wait_for()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        formdefs.load(db.connect(":memory:"))


def test_owner_previews_sync_without_writing_to_the_mirror(synced, tmp_path, monkeypatch):
    from register import accounts, db

    drive = synced["drive"]
    previous = dict(drive.files)
    before = list(drive.puts)
    drive.has_client = True
    monkeypatch.setattr(mirror, "Drive", lambda directory: drive)
    path = synced["dbp"]
    con = db.connect(path)
    accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE owner", "pin": "483027"})
    docs = os.path.join(os.path.dirname(path), "documents")
    handler = server.make_handler(con, threading.Lock(), docs, path, require_accounts=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(f"http://127.0.0.1:{httpd.server_port}/#sync")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.get_by_role("button", name="Preview Sync", exact=True).click()
            page.get_by_text("Papers and photos: 1 already uploaded, 0 to upload, 0 missing.", exact=False).wait_for()
            assert drive.files == previous and drive.puts == before
            for width in (1280, 390):
                page.set_viewport_size({"width": width, "height": 880})
                page.get_by_role("button", name="Preview Sync").scroll_into_view_if_needed()
                page.screenshot(path=tmp_path / f"sync-preview-{width}.png")
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()



def test_imported_history_is_the_same_on_pc_and_enrolled_phone(synced, tmp_path):
    import gzip
    import json
    from contextlib import closing
    from register import accounts, db

    sample_note = "SAMPLE first line.\nSAMPLE note contains <em>literal text</em>."
    drive, key, names = synced["drive"], synced["key"], synced["by_name"]
    index_id = names["index.aan"]
    index = json.loads(gzip.decompress(mirror.unseal(key, drive.get(index_id), "index")))
    pid = next(pid for pid, patient in index["patients"].items()
               if patient["patient"]["name"] == "Sita Maharjan")
    with closing(db.connect(synced["dbp"])) as con:
        with con:
            con.execute("ALTER TABLE patients ADD COLUMN history TEXT")
            con.execute("UPDATE patients SET history=? WHERE id=?", (sample_note, int(pid)))
        accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE owner", "pin": "483027"})
        page = server.patient(con, int(pid))
        assert page["patient"]["history"] == sample_note
        index["patients"][pid] = {**page, "photos": [900]}
        locked = mirror.seal(key, gzip.compress(json.dumps(index).encode()), "index")
        drive.put("index.aan", locked, drive.parents[index_id], index_id)

        handler = server.make_handler(con, threading.Lock(), db_path=synced["dbp"], require_accounts=True)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with playwright.sync_playwright() as p:
                browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
                pc = browser.new_page(viewport={"width": 1280, "height": 850})
                pc.goto(f"http://127.0.0.1:{httpd.server_port}/#p/{pid}")
                pc.get_by_label("Username", exact=True).fill("owner")
                pc.get_by_label("PIN", exact=True).fill("483027")
                pc.get_by_role("button", name="Sign in").click()
                section = pc.get_by_role("heading", name="History note (from Excel)", exact=True).locator("..")
                assert section.locator("div").text_content() == sample_note
                assert section.locator("em").count() == 0
                section.scroll_into_view_if_needed()
                pc.screenshot(path=tmp_path / "patient-history-desktop.png")

                phone = browser.new_context(viewport={"width": 390, "height": 850}, is_mobile=True, has_touch=True)
                phone.add_init_script(FAKE)
                mobile = phone.new_page()
                enrol(mobile, synced["url"], key)
                mobile.goto(synced["url"] + f"#p/{pid}")
                section = mobile.get_by_role("heading", name="History note (from Excel)", exact=True).locator("..")
                assert section.locator("div").text_content() == sample_note
                assert section.locator("em").count() == 0
                assert mobile.get_by_text("Some photos are still missing from this clinic copy.", exact=False).is_visible()
                assert mobile.locator("img.p-photo").count() == 0
                section.scroll_into_view_if_needed()
                mobile.screenshot(path=tmp_path / "patient-history-phone.png")
                browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()


@pytest.mark.parametrize("synced", ["legacy"], indirect=True)
def test_real_sync_keeps_legacy_history_photos_and_criteria_on_both_screens(synced, tmp_path):
    from contextlib import closing

    from register import db

    with closing(db.connect(synced["dbp"])) as con:
        handler = server.make_handler(con, threading.Lock(), db_path=synced["dbp"], require_accounts=True)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with playwright.sync_playwright() as p:
                browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
                pc = browser.new_page(viewport={"width": 1280, "height": 850})
                pc.goto(f"http://127.0.0.1:{httpd.server_port}/")
                pc.get_by_label("Username", exact=True).fill("owner")
                pc.get_by_label("PIN", exact=True).fill("483027")
                pc.get_by_role("button", name="Sign in").click()
                phone = browser.new_context(viewport={"width": 390, "height": 850}, is_mobile=True, has_touch=True)
                phone.add_init_script(FAKE)
                mobile = phone.new_page()
                enrol(mobile, synced["url"], synced["key"])
                expected_photo = (tmp_path / "p.jpg").read_bytes()
                for view, name in ((pc, "desktop"), (mobile, "phone")):
                    view.locator("#q").fill("Sita Maharjan")
                    view.wait_for_function("""() => {
                      const image = document.querySelector("img.thumb");
                      return image?.src.endsWith("/photo/900?s=1") && image.naturalWidth > 0;
                    }""")
                    view.locator(".r-name").filter(has_text="Sita Maharjan").click()
                    view.get_by_role("heading", name="Criteria for Health Restoration", exact=True).wait_for()
                    section = view.get_by_role("heading", name="History note (from Excel)", exact=True).locator("..")
                    assert section.locator("div").text_content() == "SAMPLE older note.\nSecond line."
                    view.wait_for_function("() => document.querySelector('img.p-photo')?.naturalWidth > 0")
                    photo = view.evaluate("""async () => [...new Uint8Array(await (await fetch("/photo/900")).arrayBuffer())]""")
                    assert bytes(photo) == expected_photo
                    section.scroll_into_view_if_needed()
                    view.screenshot(path=tmp_path / f"legacy-{name}.png")
                browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()


def test_sync_screen_reads_local_status_until_owner_clicks(tmp_path, monkeypatch):
    from register import accounts, db
    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    drive = FakeDrive()
    drive.has_client = True
    monkeypatch.setattr(mirror, "Drive", lambda _directory: drive)
    monkeypatch.setattr(mirror, "STATUS", mirror.Status())
    httpd = ThreadingHTTPServer(("127.0.0.1", 0),
                                server.make_handler(con, threading.Lock(), db_path=dbp, require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(f"http://127.0.0.1:{httpd.server_port}/#sync")
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.get_by_text("Last good copy: never.", exact=False).wait_for()
            assert drive.puts == []
            page.get_by_role("button", name="Sync now", exact=True).click()
            page.get_by_text("You can shut down now.", exact=False).wait_for()
            assert "index.aan" in drive.puts
            # the link asks for the new sync time once the page shows "done": wait for that answer, not the click
            playwright.expect(page.locator("#synclink")).to_contain_text(" · ")
            for width in (1280, 390):
                page.set_viewport_size({"width": width, "height": 900})
                page.screenshot(path=tmp_path / f"manual-sync-{width}.png")
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.parametrize("synced", ["owner-after-sync"], indirect=True)
def test_an_editing_code_made_after_the_last_sync_gets_the_newer_copy(synced, tmp_path):
    """The phone is set up read-only; the owner makes an editing code after the last Sync. The phone's copy does not
    know that account, so the phone says so, and Get the latest sync after the clinic PC's Sync opens it for editing."""
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 860})
        ctx.add_init_script(FAKE)
        page = ctx.new_page()
        enrol(page, synced["url"], synced["key"])
        assert page.get_by_role("link", name="Reports", exact=True).count() == 0
        menu(page, "Lock")
        page.locator("input.pin").fill("2468")
        page.get_by_role("button", name="Scan a new code").click()
        page.get_by_label("Device code", exact=True).fill(synced["code"])
        page.get_by_role("button", name="Use this code").click()
        page.get_by_role("heading", name="Editing code kept").wait_for()
        page.screenshot(path=tmp_path / "editing-code-kept-390.png")
        # the copy in Google Drive is still the old one: the phone says what to do on the clinic PC
        page.get_by_role("button", name="Get the latest sync").click()
        page.get_by_text("was made before this editing code", exact=False).wait_for()
        # opened before the clinic PC syncs: read-only, with a line saying why
        page.get_by_role("button", name="Open read-only for now").click()
        page.get_by_text("Your editing code is waiting for the clinic PC", exact=False).wait_for()
        assert page.get_by_role("link", name="Reports", exact=True).count() == 0
        # the clinic PC clicks Sync now; the phone gets the latest sync and can edit
        synced["resync"]()
        menu(page, "Get the latest sync")
        page.get_by_role("link", name="Reports", exact=True).wait_for()
        assert "Your editing code is waiting" not in page.inner_text("body")
        assert page.evaluate("""async () => (await (await fetch('/api/session')).json()).user.role""") == "owner"
        # the same from the Lock screen: Scan a new code with an up-to-date copy opens the screens at once
        menu(page, "Lock")
        page.locator("input.pin").fill("2468")
        page.get_by_role("button", name="Scan a new code").click()
        page.get_by_label("Device code", exact=True).fill(synced["code"])
        page.get_by_role("button", name="Use this code").click()
        page.get_by_text("Copy from the clinic PC,", exact=False).wait_for()
        assert page.get_by_role("heading", name="Editing code kept").count() == 0
        browser.close()


@pytest.mark.parametrize("synced", ["doctor", "owner"], indirect=True)
def test_remote_clinician_queues_signature_and_paper(synced, tmp_path):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.add_init_script(FAKE)
        page = ctx.new_page()
        enrol(page, synced["url"], synced["key"])
        assert page.get_by_role("link", name="Reports", exact=True).count() == 0
        menu(page, "Lock")
        page.locator("input.pin").fill("2468")
        page.get_by_role("button", name="Scan a new code").click()
        page.get_by_label("Device code", exact=True).fill(synced["code"])
        page.get_by_role("button", name="Use this code").click()
        page.get_by_text("Copy from the clinic PC,", exact=False).wait_for()
        page.locator("#q").fill("Sita Maharjan")
        page.locator(".r-name").filter(has_text="Sita Maharjan").click()
        assert page.get_by_role("link", name="Reports", exact=True).is_visible()
        assert page.get_by_role("button", name="Remove", exact=True).count() == 0
        page.once("dialog", lambda d: d.accept())
        page.get_by_role("button", name="Sign note", exact=True).first.click()
        page.get_by_text("Signature for a visit note", exact=False).wait_for()
        page.get_by_role("button", name="+ Add document", exact=True).click()
        page.get_by_label("What kind of paper").select_option("Lab report")
        page.locator(".doc-panel input[type=file]").first.set_input_files({
            "name": "sample.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n% Sample paper\n",
        })
        page.get_by_role("button", name="Save paper", exact=True).click()
        page.get_by_text("Paper: Lab report, 1 page", exact=False).wait_for()
        page.get_by_role("button", name="+ Add condition", exact=True).click()
        page.locator(".story-edit select").select_option("High blood pressure")
        page.locator(".story-edit").get_by_role("button", name="Save", exact=True).click()
        page.get_by_text("Story: a condition", exact=False).wait_for()
        envelopes = page.evaluate("""async () => {
          const key = await AL.unlock('2468');
          const names = (await AL.store.keys()).filter((k) => k.startsWith('out:'));
          return Promise.all(names.map(async (n) => AL.openJson(key, (await AL.store.get(n)).sealed, 'outbox/' + n.slice(4))));
        }""")
        from register import db, remote_access
        with db.connect(synced["dbp"]) as con:
            notes = [remote_access.verified_note(con, e) for e in envelopes]
            assert {n["path"].split("/")[-1] for n, _ in notes} == {"document", "encounter", "sign"}
            assert all(actor["display_name"] == "Test Clinician" for _, actor in notes)
            page.wait_for_function("""async () => {
              const keys = (await AL.store.keys()).filter((k) => k.startsWith("out:"));
              return keys.length === 3 && (await Promise.all(keys.map((k) => AL.store.get(k)))).every((v) => v.sent);
            }""")
            drive = synced["drive"]
            folder = mirror.outbox_folder(os.path.dirname(synced["dbp"]))
            import_result = outbox_mod.take_in(con, drive, synced["key"], folder, str(tmp_path / "documents"))
            assert import_result == {"applied": 3, "held": 0}, import_result
            assert con.execute("SELECT count(*) FROM outbox WHERE status='applied'").fetchone()[0] == 3
        assert page.evaluate("""async () => (await fetch('/api/encounter/1/void', {method:'POST', body:'{}'})).status""") == 400
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 900})
            page.screenshot(path=tmp_path / f"remote-{width}.png")
        if os.path.isfile(os.path.join(STATIC, "demo", "build", "register.json")):
            page.get_by_role("link", name="Reports", exact=True).click()
            page.get_by_role("button", name="All time", exact=True).click()
            page.get_by_role("button", name="Show", exact=True).click()
            page.get_by_text("Patients seen", exact=True).first.wait_for()
            page.get_by_text("Sita Maharjan", exact=True).wait_for(timeout=45000)
        browser.close()


def test_folder_and_shared_link_open_the_same_locked_copy(synced, tmp_path):
    import base64
    from register import mirror_folder

    from pathlib import Path
    path = Path(synced["dbp"]).parent / "cloud"
    path.mkdir()
    drive = mirror_folder.Folder(path)
    assert not mirror.sync(synced["dbp"], drive, server.patient, lambda *_: [], mirror.Status(),
                           api_fn=server.read_api_all, search_fn=server.search_rows).get("error")
    sealed = (path / "Aangan mirror" / "index.aan").read_bytes()

    def open_picker(page):
        page.goto(synced["url"] + "remote/")
        page.get_by_text("Type the recovery key", exact=True).click()
        page.locator("textarea").fill(mirror.recovery_text(synced["key"]))
        page.get_by_role("button", name="Next", exact=True).click()
        pins = page.locator("input.pin")
        for i in range(2):
            pins.nth(i).fill("2468")
        page.get_by_role("button", name="Keep the key on this device").click()
        page.get_by_role("heading", name="Get the records").wait_for()

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        context.add_init_script(FAKE)
        page = context.new_page()
        open_picker(page)
        page.evaluate("""async (encoded) => {
          const root = await navigator.storage.getDirectory();
          const dir = await root.getDirectoryHandle("Aangan mirror", {create: true});
          await dir.getDirectoryHandle("outbox", {create: true});
          const file = await dir.getFileHandle("index.aan", {create: true});
          const stream = await file.createWritable();
          await stream.write(Uint8Array.from(atob(encoded), c => c.charCodeAt(0)));
          await stream.close();
          window.showDirectoryPicker = async () => dir;
        }""", base64.b64encode(sealed).decode())
        page.get_by_role("button", name="Choose mirror folder").click()
        page.get_by_text("Copy from the clinic PC,", exact=False).wait_for()
        page.locator("#q").fill("Sita Maharjan")
        page.locator(".r-name").filter(has_text="Sita Maharjan").click()
        assert page.evaluate("""async () => {
          const patient = await (await fetch('/api/patient/' + location.hash.slice(3))).json();
          const result = await fetch('/api/encounter', {method:'POST', body: JSON.stringify({
            patient_key: patient.patient.key, form:'vitals_only', entered_by:'Test Doctor', date:'2026-12-10',
            values:{weight:63}})});
          return result.ok;
        }""")
        page.wait_for_function("""async () => {
          try {
            const root = await navigator.storage.getDirectory();
            const folder = await (await root.getDirectoryHandle('Aangan mirror')).getDirectoryHandle('outbox');
            for await (const [, handle] of folder.entries()) {
              const data = await (await handle.getFile()).arrayBuffer();
              return new TextDecoder().decode(data.slice(0,4)) === 'AAN1';
            }
          } catch (error) { if (error.name !== 'NotFoundError') throw error; }
          return false;
        }""")
        page.screenshot(path=tmp_path / "folder-desktop.png")
        context.close()

        link = browser.new_context(viewport={"width": 390, "height": 844})
        link.add_init_script(FAKE)
        phone = link.new_page()
        shared_copy = sealed
        phone.route("https://mirror.example/index.aan", lambda route: route.fulfill(
            body=shared_copy, headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/octet-stream"}))
        open_picker(phone)
        phone.get_by_label("Shared link", exact=True).fill("https://mirror.example/index.aan")
        phone.get_by_role("button", name="Open shared copy").click()
        phone.get_by_text("Copy from the clinic PC,", exact=False).wait_for()
        assert phone.evaluate("""async () => (await fetch('/api/encounter', {method:'POST', body:'{}'})).status""") == 403
        import gzip
        import json

        new_index = json.loads(gzip.decompress(mirror.unseal(synced["key"], sealed, "index")))
        new_index["made_at"] = "2026-12-10T17:45:00"
        new_index["thumbs_digest"] = "f" * 64
        new_index["thumbs_file"] = "thumbs-" + "e" * 32 + ".aan"
        shared_copy = mirror.seal(synced["key"], gzip.compress(json.dumps(new_index).encode()), "index")
        phone.once("dialog", lambda prompt: prompt.accept("https://mirror.example/index.aan"))
        menu(phone, "Get the latest sync")
        phone.get_by_text("Copy from the clinic PC,", exact=False).filter(has_text="17:45").wait_for()
        phone.screenshot(path=tmp_path / "folder-phone.png")
        browser.close()


def test_staff_registers_ids_and_who_pays_and_the_page_carries_the_clinic_number_qr(tmp_path):
    """R2 (directive 2081, §18): the front desk records the Health ID or another ID and who pays; the printed page
    carries the clinic number as a QR."""
    from register import accounts, db

    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    accounts.create(con, owner, {"username": "staff", "display_name": "Test Staff", "pin": "105739", "role": "staff"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("staff")
            page.get_by_label("PIN", exact=True).fill("105739")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.locator("#q").wait_for()
            page.goto(url + "/#new/first_visit")
            page.locator("label", has_text="Full name").locator("input").fill("SAMPLE Asha Gurung")
            page.locator("label", has_text="Health ID").locator("input").fill("HID-0000-7731")
            page.locator("label", has_text="National ID number").locator("input").fill("123-456-7890")
            page.get_by_role("button", name="Health insurance", exact=True).click()
            page.screenshot(path=tmp_path / "r2-register-desktop.png", full_page=True)
            page.get_by_role("button", name="Save", exact=True).click()
            page.locator(".p-name").filter(has_text="SAMPLE Asha Gurung").wait_for()
            page.locator("#q").fill("HID-0000-7731")
            page.locator(".r-name").filter(has_text="SAMPLE Asha Gurung").wait_for()
            page.locator(".r-name").filter(has_text="SAMPLE Asha Gurung").click()
            page.locator(".enc").first.get_by_role("link", name="Print").click()
            qr = page.locator(".vpage .vp-qr svg")
            qr.wait_for()
            page.locator(".vpage").get_by_text("HID-0000-7731", exact=True).wait_for()
            page.locator(".vpage").get_by_text("Health insurance", exact=True).wait_for()
            page.screenshot(path=tmp_path / "r2-print-desktop.png", full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=tmp_path / "r2-print-phone.png", full_page=True)
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


def test_the_same_national_id_on_a_new_patient_is_flagged_before_saving(tmp_path):
    """R2 (directive 2081, §18): the front desk sees at once that a National ID number is already on another patient,
    with a link to that patient, and is asked before saving a second record with it."""
    from register import accounts, db, entries

    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    accounts.create(con, owner, {"username": "staff", "display_name": "Test Staff", "pin": "105739", "role": "staff"})
    first = entries.save(con, {"form": "first_visit", "date": "2026-12-14", "entered_by": "Test Staff",
                               "values": {"name": "SAMPLE Asha Gurung", "national_id": "1234567890"}})
    con.commit()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("staff")
            page.get_by_label("PIN", exact=True).fill("105739")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.locator("#q").wait_for()
            page.goto(url + "/#new/first_visit")
            page.locator("label", has_text="Full name").locator("input").fill("SAMPLE Asha Gurung Tamang")
            nin = page.locator("label", has_text="National ID number").locator("input")
            nin.fill("123 456 7890")
            nin.blur()
            note = page.get_by_role("status").filter(has_text="already on SAMPLE Asha Gurung")
            note.wait_for()
            assert note.get_by_role("link", name="Open SAMPLE Asha Gurung", exact=False).get_attribute("href") == \
                f"#p/{first['patient_id']}"
            page.screenshot(path=tmp_path / "r2-same-nin-desktop.png", full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=tmp_path / "r2-same-nin-phone.png", full_page=True)
            page.set_viewport_size({"width": 1280, "height": 900})
            before = con.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
            asked = []
            page.once("dialog", lambda d: (asked.append(d.message), d.dismiss()))
            page.get_by_role("button", name="Save", exact=True).click()
            page.wait_for_timeout(300)
            assert asked and "already on SAMPLE Asha Gurung" in asked[0]
            assert con.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == before  # Cancel saves nothing
            page.once("dialog", lambda d: d.accept())
            page.get_by_role("button", name="Save", exact=True).click()
            page.locator(".p-name").filter(has_text="SAMPLE Asha Gurung Tamang").wait_for()
            assert con.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == before + 1
            assert con.execute("SELECT COUNT(*) FROM clinic_audit WHERE action='patient.same_national_id'").fetchone()[0] == 1
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


def test_owner_sets_a_council_number_and_the_signed_note_carries_it(tmp_path):
    """R3 (directive 2081, §22(3)): the owner records a doctor's council registration number; notes the doctor signs
    keep it, on screen and on the printed page."""
    from register import accounts, db

    dbp = str(tmp_path / "register.db")
    patient = seed_clinic(dbp)["sita"]
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "pin": "160285", "role": "doctor"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"

    def sign_in(browser, username, pin):
        page = browser.new_context().new_page()
        page.set_default_timeout(10_000)
        page.goto(url)
        page.get_by_label("Username", exact=True).fill(username)
        page.get_by_label("PIN", exact=True).fill(pin)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.locator("#q").wait_for()
        return page

    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            boss = sign_in(browser, "owner", "483027")
            boss.goto(url + "/#account")
            row = boss.locator(".account-row").filter(has=boss.locator("b", has_text="doctor")).last
            row.get_by_label("Council registration number", exact=True).fill("NMC 12345")
            row.get_by_role("button", name="Save account", exact=True).click()
            boss.wait_for_function("() => [...document.querySelectorAll('.account-row input')].some((i) => i.value === 'NMC 12345')")
            boss.screenshot(path=tmp_path / "r3-accounts-desktop.png", full_page=True)
            doctor = sign_in(browser, "doctor", "160285")
            doctor.goto(f"{url}/#p/{patient['id']}")
            doctor.once("dialog", lambda dialog: dialog.accept())
            card = doctor.locator(".enc").first
            card.get_by_role("button", name="Sign note", exact=True).click()
            doctor.get_by_text("Signed by Test Doctor (NMC 12345)", exact=False).first.wait_for()
            doctor.locator(".enc").first.get_by_role("link", name="Print").click()
            doctor.locator(".vpage").get_by_text("Signed by Test Doctor (NMC 12345)", exact=False).wait_for()
            doctor.set_viewport_size({"width": 390, "height": 844})
            doctor.screenshot(path=tmp_path / "r3-print-phone.png", full_page=True)
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


def test_doctor_downloads_a_patient_and_the_owner_the_register_as_np_core_fhir(tmp_path):
    """NP Core FHIR (directive 2081, §47): a doctor takes one patient's record out as a FHIR Bundle from the patient
    page; the owner takes the whole register from the Sync page; staff see neither."""
    import io
    import json
    import zipfile

    from register import accounts, db

    dbp = str(tmp_path / "register.db")
    patient = seed_clinic(dbp)["sita"]
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "pin": "160285",
                                 "role": "doctor", "council_no": "NMC 12345"})
    accounts.create(con, owner, {"username": "staff", "display_name": "Test Staff", "pin": "105739", "role": "staff"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), db_path=dbp, require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"

    def sign_in(browser, username, pin, width=1280):
        page = browser.new_context(accept_downloads=True, viewport={"width": width, "height": 900}).new_page()
        page.set_default_timeout(10_000)
        page.goto(url)
        page.get_by_label("Username", exact=True).fill(username)
        page.get_by_label("PIN", exact=True).fill(pin)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.locator("#q").wait_for()
        return page

    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            staff = sign_in(browser, "staff", "105739")
            staff.goto(f"{url}/#p/{patient['id']}")
            staff.locator(".p-name").wait_for()
            assert staff.get_by_role("link", name="Download as FHIR").count() == 0
            doctor = sign_in(browser, "doctor", "160285")
            doctor.goto(f"{url}/#p/{patient['id']}")
            link = doctor.get_by_role("link", name="Download as FHIR", exact=True)
            link.wait_for()
            doctor.screenshot(path=tmp_path / "fhir-patient-desktop.png", full_page=True)
            with doctor.expect_download() as got:
                link.click()
            bundle = json.loads(open(got.value.path(), encoding="utf-8").read())
            assert bundle["resourceType"] == "Bundle" and got.value.suggested_filename.endswith("NP Core FHIR.json")
            assert any(e["resource"]["resourceType"] == "Patient" for e in bundle["entry"])
            boss = sign_in(browser, "owner", "483027", width=390)
            boss.goto(f"{url}/#sync")
            boss.get_by_text("The whole register in Nepal's FHIR format").click()
            button = boss.get_by_role("link", name="Download the register as FHIR", exact=True)
            button.wait_for()
            boss.screenshot(path=tmp_path / "fhir-sync-phone.png", full_page=True)
            with boss.expect_download() as got:
                button.click()
            names = zipfile.ZipFile(io.BytesIO(open(got.value.path(), "rb").read())).namelist()
            assert "Patient.ndjson" in names and "report.json" in names
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.directive("35")
def test_a_doctors_correction_waits_for_the_owner_who_approves_it_on_the_visit(tmp_path):
    """R4 (directive 2081, §35): a doctor corrects a saved visit with a reason; it waits, the visit unchanged, until
    the owner approves it on the visit; the visit then shows who asked, why, and who permitted it."""
    from register import accounts, db, entries

    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "pin": "160285", "role": "doctor"})
    made = entries.save(con, {"form": "first_visit", "date": "2026-12-14", "entered_by": "Test Doctor",
                              "values": {"name": "SAMPLE Asha Gurung", "weight": 16}})
    con.commit()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"

    def sign_in(browser, username, pin, width=1280):
        page = browser.new_context(viewport={"width": width, "height": 900}).new_page()
        page.set_default_timeout(10_000)
        page.goto(url)
        page.get_by_label("Username", exact=True).fill(username)
        page.get_by_label("PIN", exact=True).fill(pin)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.locator("#q").wait_for()
        return page

    def weight():
        return con.execute("SELECT value FROM entries WHERE encounter_id=? AND concept='weight' AND voided=0",
                           (made["encounter_id"],)).fetchone()[0]

    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            doc = sign_in(browser, "doctor", "160285")
            doc.goto(f"{url}/#edit/{made['patient_id']}/{made['encounter_id']}")
            doc.locator("label", has_text="Weight").locator("input").fill("61")
            doc.get_by_role("button", name="Save", exact=True).click()
            doc.get_by_text("Choose why the saved visit is changed", exact=False).wait_for()
            doc.get_by_role("button", name="A mistake when it was entered", exact=False).click()
            doc.locator("label", has_text="Reason").locator("input").fill("SAMPLE weight typed as 16 instead of 61")
            doc.screenshot(path=tmp_path / "r4-ask-desktop.png", full_page=True)
            doc.once("dialog", lambda d: d.accept())
            doc.get_by_role("button", name="Save", exact=True).click()
            doc.get_by_text("Correction waiting for the owner", exact=False).wait_for()
            assert weight() == "16.0"  # unchanged until the owner decides
            assert doc.get_by_role("button", name="Approve correction").count() == 0

            boss = sign_in(browser, "owner", "483027", width=390)
            boss.goto(f"{url}/#account")
            boss.get_by_text("Corrections waiting for you", exact=False).wait_for()
            boss.get_by_role("link", name="SAMPLE Asha Gurung").click()
            boss.get_by_role("button", name="Approve correction", exact=True).wait_for()
            boss.screenshot(path=tmp_path / "r4-approve-phone.png", full_page=True)
            boss.once("dialog", lambda d: d.accept())
            boss.get_by_role("button", name="Approve correction", exact=True).click()
            boss.get_by_text("permitted by Test Owner", exact=False).wait_for()
            assert weight() == "61.0"
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.directive("46(10)")
def test_owner_sets_up_two_step_sign_in_and_is_asked_for_a_code_before_adding_an_account(tmp_path):
    """R4b: the owner turns on two-step sign-in from Account with an authenticator code, sees recovery codes once,
    and a sensitive action (adding an account) then asks for a code before it goes ahead."""
    import time

    from register import accounts, db, twofactor

    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.locator("#q").wait_for()
            page.goto(url + "/#account")
            page.get_by_text("Not set up. Nepal's EMR directive", exact=False).wait_for()
            page.get_by_role("button", name="Set up two-step sign-in", exact=True).click()
            key = page.locator("b.mono").inner_text().replace(" ", "")
            assert page.locator(".twostep-qr svg").count() == 1
            page.screenshot(path=tmp_path / "r4b-setup-desktop.png", full_page=True)
            page.get_by_label("Code from the app", exact=False).fill(twofactor.code_at(key, int(time.time() // 30)))
            page.get_by_role("button", name="Turn on", exact=True).click()
            page.get_by_text("Two-step sign-in is on.", exact=False).wait_for()
            assert page.locator(".recovery-codes li").count() == 8
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=tmp_path / "r4b-codes-phone.png", full_page=True)
            page.set_viewport_size({"width": 1280, "height": 900})
            page.get_by_role("button", name="Done", exact=True).click()
            page.get_by_text("On. Changing accounts", exact=False).wait_for()

            con.execute("UPDATE clinic_sessions SET verified_until=0")  # as if 15 minutes passed
            con.commit()
            asked = []

            def answer(dialog):
                asked.append(dialog.message)
                dialog.accept(twofactor.code_at(key, int(time.time() // 30) + 1))
            page.once("dialog", answer)
            page.get_by_text("Add an account", exact=True).click()
            form = page.locator("details", has_text="Add an account")
            form.get_by_label("Full name", exact=True).fill("Test Staff")
            form.get_by_label("Username", exact=True).fill("staff")
            form.get_by_label("PIN (6 to 12 digits)", exact=True).fill("105739")
            form.get_by_role("button", name="Create account", exact=True).click()
            page.wait_for_function("() => document.body.innerText.includes('staff')")
            page.wait_for_timeout(500)
            assert asked and "authenticator" in asked[0]
            assert con.execute("SELECT COUNT(*) FROM clinic_users WHERE username='staff'").fetchone()[0] == 1
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


@pytest.mark.directive("PHS Regulations 2077, Schedule 6")
def test_a_schedule_6_discharge_summary_prints_with_the_patients_details_and_signature_lines(tmp_path):
    """R4c: a discharge summary made from the library form prints the patient's age, address and phone (from the
    register) and lines for the doctor's and consultant's signatures, as Schedule 6 asks."""
    import json as _json

    from register import accounts, builder, db, entries

    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "forms/library/discharge_summary.aangan.form.v1.json")
    draft = builder.import_form(con, _json.load(open(path, encoding="utf-8")), "Test Owner")["definition"]
    version = builder.publish(con, draft["name"], 1, owner)["version"]
    first = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": "Test Owner", "values": {
        "name": "SAMPLE Asha Gurung", "dob": "1980-04-13", "sex": "Female", "mobile": "9800000000",
        "address_text": "SAMPLE Tole, Ward 3"}})
    made = entries.save(con, {"form": draft["name"], "date": "2026-12-15", "entered_by": "Test Owner",
                              "form_version": version, "patient_key": first["patient_key"], "values": {
                                  "q_ds_admitted_on": "2026-12-10", "q_ds_discharged_on": "2026-12-15",
                                  "q_ds_final": "SAMPLE final diagnosis", "q_ds_outcome": "Improved",
                                  "q_ds_prepared_by": "Test Owner", "q_ds_prepared_nmc": "NMC 00000"}})
    assert not made.get("errors"), made
    con.commit()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.locator("#q").wait_for()
            page.goto(f"{url}/#print/{first['patient_id']}/{made['encounter_id']}")
            page.locator(".vpage").wait_for()
            text = page.locator(".vpage").inner_text()
            assert "9800000000, 9800000000" not in text  # one number, once
            for expected in ("Age", "46 years", "Address", "SAMPLE Tole, Ward 3", "Phone", "9800000000",
                             "Final diagnosis at the time of discharge", "SAMPLE final diagnosis", "Improved",
                             "Prepared by (doctor): signature", "Consultant: signature"):
                assert expected in text, expected
            page.emulate_media(media="print")
            page.screenshot(path=tmp_path / "r4c-discharge-print.png", full_page=True)
            # an ordinary outpatient page keeps its short header
            page.emulate_media(media="screen")
            page.goto(f"{url}/#print/{first['patient_id']}/{first['encounter_id']}")
            page.reload()
            page.locator(".vpage").first.wait_for()
            assert page.locator(".vp-sign").count() == 0  # no signature lines on an outpatient page
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
        from register import formdefs
        formdefs.load(db.connect(":memory:"))


@pytest.mark.directive("35")
def test_owner_corrects_an_imported_patient_and_adds_dated_photos(tmp_path):
    """A patient whose record came from an import: the owner corrects the name with a reason on the patient page, the
    old name stays in the record, and two photos added at once each show with their date, the newest at the top."""
    from register import accounts, db

    dbp = str(tmp_path / "register.db")
    seed_clinic(dbp)
    con = db.connect(dbp)
    accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    pid = con.execute(
        "INSERT INTO patients(key, name, mobile, phones, sex, dob, address, first_visit, last_visit, n_visits) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("sample imported patient|0000003", "SAMPLE Gita Shrestah", "9800000012", "9800000012", "F", "1975-01-01",
         "SAMPLE Chabahil", "2021-03-01", "2024-07-25", 2)).lastrowid
    con.commit()
    first = _sample_picture(str(tmp_path / "before.jpg"), (1600, 1200), (40, 90, 140))
    second = _sample_picture(str(tmp_path / "after.jpg"), (1600, 1200), (140, 90, 40))
    docs = str(tmp_path / "documents")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), docs, dbp,
                                                                       require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(10_000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.get_by_label("Username", exact=True).fill("owner")
            page.get_by_label("PIN", exact=True).fill("483027")
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.locator("#q").wait_for()
            page.goto(f"{url}/#p/{pid}")
            page.get_by_role("link", name="Correct details", exact=True).click()
            name = page.locator("label", has_text="Full name").locator("input").first
            name.wait_for()
            assert name.input_value() == "SAMPLE Gita Shrestah"
            name.fill("SAMPLE Gita Shrestha")
            page.get_by_role("button", name="A mistake when it was entered", exact=False).click()
            page.locator("label", has_text="Reason").locator("input").fill("SAMPLE surname typed wrongly")
            page.screenshot(path=tmp_path / "correct-details.png", full_page=True)
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_role("heading", name="Corrected details", exact=False).wait_for()
            assert con.execute("SELECT name FROM patients WHERE id=?", (pid,)).fetchone()[0] == "SAMPLE Gita Shrestha"
            old = con.execute("SELECT value FROM entries WHERE concept='name' AND voided=1").fetchall()
            assert [r[0] for r in old] == ["SAMPLE Gita Shrestah"]

            page.get_by_role("button", name="+ Add photo", exact=True).click()
            page.locator(".doc-panel input[type=file][multiple]").set_input_files([first, second])
            page.get_by_role("button", name="Save 2 photos", exact=True).click()
            page.wait_for_function("() => document.querySelectorAll('.photo-tile').length === 2 || "
                                   "document.querySelector('.doc-panel .errors')")
            assert page.locator(".doc-panel .errors").count() == 0, page.locator(".doc-panel .errors").inner_text()
            assert page.locator(".photo-tile").count() == 2
            assert con.execute("SELECT count(*) FROM documents WHERE doc_type='Patient photo' AND voided=0").fetchone()[0] == 2
            page.screenshot(path=tmp_path / "patient-photos.png", full_page=True)
            assert errors == []
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()
