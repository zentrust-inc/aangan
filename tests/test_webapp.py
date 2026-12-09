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
from register import mirror, server  # noqa: E402
from register import outbox as outbox_mod  # noqa: E402
from test_mirror import FakeDrive  # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "register", "static")
CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("msedge")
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
def synced(tmp_path):
    import base64

    from register import db as dbm
    from register import documents
    dbp = str(tmp_path / "Register" / "register.db")
    os.makedirs(os.path.dirname(dbp))
    info = seed_clinic(dbp)
    docs_dir = os.path.join(os.path.dirname(dbp), "documents")
    con = dbm.connect(dbp)
    jpg = open(make_jpg(str(tmp_path / "p.jpg")), "rb").read()
    assert not documents.add(con, docs_dir, {"patient_key": info["sita"]["key"], "doc_type": "Lab report", "date_written": "2022-03-09",
                                             "entered_by": "Test Nurse", "pages": [{"name": "p.jpg", "data": base64.b64encode(jpg).decode()}]}).get("errors")
    con.commit()
    con.close()
    drive = FakeDrive()
    res = mirror.sync(dbp, drive, server.patient, lambda c, pid, d: server.mirror_files(c, pid, d, docs_dir), mirror.Status(),
                      search_fn=server.search_rows, api_fn=server.read_api_all)
    assert not res.get("error"), res
    key = mirror.load_key(os.path.dirname(dbp))
    by_name = {v[0]: fid for fid, v in drive.files.items()}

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
    yield {"url": f"http://localhost:{httpd.server_port}/", "key": key, "drive": drive, "dbp": dbp, "by_name": by_name}
    httpd.shutdown()


def menu(pg, item):
    pg.click(".rmenu-btn")
    pg.click(f".rmenu >> text={item}")


def test_public_demo_isolated_from_the_clinic(synced):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page()
        writes = []
        page.on("request", lambda request: writes.append(request.url) if request.method == "POST" else None)
        page.goto(synced["url"] + "remote/")
        page.get_by_role("heading", name="Sign in to the demo").wait_for()
        assert page.get_by_role("link", name="Connect to your own clinic").get_attribute("href") == "/remote/connect/"
        page.get_by_label("Password").fill("incorrect")
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.get_by_role("alert").wait_for()
        page.get_by_label("Password").fill("demo")
        page.get_by_role("button", name="Sign in", exact=True).click()
        demo = synced["url"] + "?demo=1"
        page.wait_for_url(demo)
        page.get_by_role("heading", name="Sample patients").wait_for()
        page.get_by_role("link", name="Sita Maharjan", exact=False).click()
        page.get_by_role("heading", name="Sita Maharjan").wait_for()
        page.get_by_role("link", name="+ Lab report (type in)", exact=True).click()
        page.get_by_role("heading", name="Lab report · Sita Maharjan").wait_for()
        result = page.evaluate("""async () => {
          const prior = await AanganDemo.request('/api/patient/1').then(r => r.json());
          const response = await AanganDemo.request('/api/encounter', { method: 'POST', body: JSON.stringify({
            form: 'lab_report', patient_key: prior.patient.key, date: '2024-01-02', values: { hba1c: 7 }
          }) });
          const updated = await AanganDemo.request('/api/patient/1').then(r => r.json());
          return [response.ok, updated.encounters.length - prior.encounters.length, updated.labs.find(r => r.code === 'hba1c').values['2024-01-02']];
        }""")
        assert result == [True, 1, 7]
        page.goto(demo)
        page.get_by_role("heading", name="Sample patients").wait_for()
        assert page.evaluate("""async () => {
          const record = await AanganDemo.request('/api/patient/1').then(r => r.json());
          return record.encounters.some(e => e.date === '2024-01-02');
        }""") is False
        assert not writes
        assert page.get_by_role("link", name="Open your clinic").get_attribute("href") == "/remote/connect/"
        browser.close()


def test_demo_form_builder_uses_the_visit_screen(synced):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(synced["url"] + "?demo=1")
        page.get_by_role("link", name="Form builder", exact=True).click()
        page.get_by_role("button", name="Use these", exact=True).click()
        page.get_by_text("+ New form", exact=True).click()
        page.get_by_label("Name (English)", exact=True).fill("Nutrition follow-up")
        page.get_by_role("button", name="Make the form", exact=True).click()
        page.get_by_text("+ New section", exact=True).click()
        page.get_by_placeholder("Title in English", exact=True).fill("Patient goals")
        page.get_by_role("button", name="Make it", exact=True).click()
        page.get_by_role("button", name="Save the form", exact=True).click()
        page.get_by_text("Patient goals", exact=True).click()
        page.get_by_role("button", name="+ Add a question", exact=True).click()
        page.get_by_label("Question (English)", exact=True).fill("Goal before next visit")
        page.get_by_role("button", name="Add the question", exact=True).click()
        page.get_by_text("Goal before next visit", exact=True).wait_for()
        page.get_by_role("link", name="← Nutrition follow-up", exact=True).click()
        page.get_by_role("link", name="Preview saved form", exact=True).click()
        page.get_by_role("heading", name="Preview · Nutrition follow-up", exact=True).wait_for()
        page.get_by_role("textbox", name="Goal before next visit").fill("Preview only")
        assert not page.get_by_role("button", name="Save", exact=True).is_visible()
        page.locator("#brand").click()
        page.get_by_role("link", name="Sita Maharjan", exact=False).click()
        page.get_by_role("link", name="+ Nutrition follow-up", exact=True).click()
        page.get_by_role("textbox", name="Goal before next visit").fill("Try a short walk")
        page.get_by_role("button", name="Save", exact=True).click()
        page.get_by_text("Try a short walk", exact=True).wait_for()
        page.reload()
        page.get_by_role("heading", name="Sita Maharjan").wait_for()
        assert not page.get_by_role("link", name="+ Nutrition follow-up", exact=True).is_visible()
        browser.close()


def enrol(pg, url, key):
    pg.goto(url + "remote/connect/")
    pg.click("text=Type the recovery key")
    pg.fill("textarea", mirror.recovery_text(key))
    pg.click("text=Next")
    pins = pg.locator("input.pin")
    pins.nth(0).fill("2468")
    pins.nth(1).fill("2468")
    pg.click("text=Keep the key on this device")
    pg.click("text=Sign in to Google and get the records")
    pg.wait_for_selector("#q")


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
        # as simple as a search page: the name, the search box, +, and a ⋯ menu; no tabs, no subtitle
        assert not pg.locator(".tabs").is_visible() and not pg.locator(".sub").is_visible()
        assert not pg.locator(".rmenu >> text=Lock").is_visible()
        pg.click(".rmenu-btn")
        assert pg.locator(".rmenu >> text=Get the latest sync").is_visible() and pg.locator(".rmenu >> text=Lock").is_visible()
        pg.wait_for_function("document.querySelector('.rm-info').textContent.includes('records as of')")
        pg.click("#q")
        assert not pg.locator(".rmenu >> text=Lock").is_visible()
        # the desktop's search: referrer line, spelling folded, marks, tabs
        pg.fill("#q", "ramesh thapa")
        pg.wait_for_selector(".result")
        sita = next(t for t in pg.locator(".result").all_inner_texts() if "Sita Maharjan" in t)
        assert "Referred by" in sita and pg.locator(".result mark").count() > 0
        pg.fill("#q", "shresta")
        pg.wait_for_function("[...document.querySelectorAll('.r-name')].map(x => x.textContent).join('|').includes('Bikram Shrestha')")
        names = pg.locator(".r-name").all_inner_texts()
        assert "Bikram Shrestha" in names and "Bikram Shresta" in names
        # the patient page, as on the PC
        pg.fill("#q", "sita maharjan")
        pg.wait_for_function("(document.querySelector('.r-name') || {}).textContent === 'Sita Maharjan'")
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
        pg.wait_for_selector(".viewer .viewer-frame")
        pg.go_back()
        pg.wait_for_function("!document.querySelector('.viewer')")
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
        pg.wait_for_function("document.querySelector('.rnote a').textContent === '3 changes waiting for the clinic PC'")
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
        pg.wait_for_function("document.querySelector('.rnote a') && document.querySelector('.rnote a').textContent === ''")
        pg.fill("#q", "maya gurung")
        pg.wait_for_function("[...document.querySelectorAll('.r-name')].some((x) => x.textContent === 'Maya Gurung')")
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
            pc.wait_for_function("document.querySelectorAll('.doc-pages img').length === 2")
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
        pg.wait_for_function("!document.querySelector('.hint.notice') && !!document.querySelector('#q')")
        b.close()
