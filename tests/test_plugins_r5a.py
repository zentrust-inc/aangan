"""R5a: the local plugin API. A plugin is a separate program on the clinic PC; it gets one role from the owner, never
owner, and every call it makes is in the audit log. Made-up accounts and patients only."""
import json
import os
import sys
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from register import accounts, db, entries, formdefs, plugins, server, twofactor  # noqa: E402

pytestmark = pytest.mark.directive("47")
WHO = "SAMPLE Reception"
MISTAKE = {"kind": "entry_mistake", "reason": "SAMPLE typed 16 for 61"}


@pytest.fixture
def clinic(tmp_path):
    path = str(tmp_path / "register.db")
    con = db.connect(path)
    formdefs.load(con)
    owner, token = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    pid = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": WHO,
                             "values": {"name": "SAMPLE Asha Gurung"}})
    con.commit()
    patient_id = con.execute("SELECT id FROM patients WHERE key=?", (pid["patient_key"],)).fetchone()[0]
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    yield {"con": con, "owner": owner, "cookie": f"{accounts.COOKIE}={token}", "base": base, "path": path,
           "patient_id": patient_id, "patient_key": pid["patient_key"]}
    httpd.shutdown()
    httpd.server_close()
    con.close()


def call(c, method, path, body=None, key=None, cookie=None, origin=None, host=None):
    headers = {}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if cookie:
        headers["Cookie"] = cookie
    if origin:
        headers["Origin"] = origin
    if host:
        headers["Host"] = host
    data = None
    if method == "POST":
        headers["Content-Type"] = "application/json"
        data = json.dumps(body or {}).encode()
    try:
        with urlopen(Request(c["base"] + path, data=data, headers=headers, method=method)) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw[:1] in (b"{", b"[") else raw
    except HTTPError as exc:
        raw = exc.read() or b"{}"
        return exc.code, json.loads(raw) if raw[:1] in (b"{", b"[") else raw


def add(c, name="SAMPLE Lab link", role="doctor"):
    status, out = call(c, "POST", "/api/plugins", {"name": name, "role": role, "purpose": "SAMPLE lab results"},
                       cookie=c["cookie"], origin=c["base"])
    assert status == 200, out
    return out


def audit(c, action):
    return [dict(r) for r in c["con"].execute("SELECT actor, action, record_key, detail FROM clinic_audit "
                                              "WHERE action=? ORDER BY id", (action,))]


def test_the_owner_adds_a_plugin_and_sees_its_key_once(clinic):
    out = add(clinic)
    assert out["key"].startswith("aangan_plugin_") and out["role"] == "doctor"
    status, listing = call(clinic, "GET", "/api/plugins", cookie=clinic["cookie"])
    assert status == 200 and [p["name"] for p in listing] == ["SAMPLE Lab link"]
    assert "key" not in listing[0] and "key_hash" not in listing[0]
    clinic["con"].commit()
    with open(clinic["path"], "rb") as f:
        assert out["key"].encode() not in f.read()  # kept only as a hash
    assert audit(clinic, "plugin.added")[0]["detail"] == "SAMPLE Lab link · doctor"


@pytest.mark.parametrize("role", ["owner", "superadmin", None])
def test_a_plugin_is_never_the_owner(clinic, role):
    status, out = call(clinic, "POST", "/api/plugins", {"name": "SAMPLE Billing", "role": role},
                       cookie=clinic["cookie"], origin=clinic["base"])
    assert status == 400 and "never the owner" in out["errors"][0]


def test_only_the_owner_adds_or_lists_plugins(clinic):
    con, owner = clinic["con"], clinic["owner"]
    accounts.create(con, owner, {"username": "doc", "display_name": "SAMPLE Doctor", "pin": "160285", "role": "doctor"})
    _, token = accounts.login(con, {"username": "doc", "pin": "160285"})
    cookie = f"{accounts.COOKIE}={token}"
    assert call(clinic, "GET", "/api/plugins", cookie=cookie)[0] == 403
    assert call(clinic, "POST", "/api/plugins", {"name": "SAMPLE X", "role": "staff"}, cookie=cookie,
                origin=clinic["base"])[0] == 403


@pytest.mark.directive("46(11)")
def test_a_plugin_reads_what_its_role_reads_and_each_read_is_audited(clinic):
    key = add(clinic)["key"]
    status, found = call(clinic, "GET", "/api/search?q=Asha", key=key)
    assert status == 200 and found
    status, record = call(clinic, "GET", f"/api/patient/{clinic['patient_id']}", key=key)
    assert status == 200 and record
    status, bundle = call(clinic, "GET", f"/api/fhir/patient/{clinic['patient_id']}", key=key)
    assert status == 200 and bundle["resourceType"] == "Bundle"
    reads = audit(clinic, "plugin.read")
    assert [r["record_key"] for r in reads] == ["/api/search", f"/api/patient/{clinic['patient_id']}",
                                                f"/api/fhir/patient/{clinic['patient_id']}"]
    assert {r["actor"] for r in reads} == {"Plugin: SAMPLE Lab link"}
    assert audit(clinic, "fhir.patient.downloaded")[0]["actor"] == "Plugin: SAMPLE Lab link"
    assert plugins.listing(clinic["con"])[0]["last_used_at"]


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/accounts"), ("GET", "/api/accounts/audit"), ("GET", "/api/plugins"), ("GET", "/api/fhir/register"),
    ("GET", "/api/reports/csv"), ("GET", "/api/mirror"), ("GET", "/api/corrections"), ("GET", "/recovery-key"),
    ("POST", "/api/accounts"), ("POST", "/api/plugins"), ("POST", "/api/backup"), ("POST", "/api/restore"),
    ("POST", "/api/mirror/sync"), ("POST", "/api/document"), ("POST", "/api/abhilekh-share")])
def test_a_plugin_cannot_reach_anything_off_its_list(clinic, method, path):
    key = add(clinic)["key"]
    status, out = call(clinic, method, path, {}, key=key)
    assert status in (401, 403), (path, status, out)
    if path != "/api/abhilekh-share":  # that route checks its own sign-in first; the result is the same refusal
        assert audit(clinic, "plugin.refused")[-1]["record_key"] == path


def test_the_role_still_decides(clinic):
    staff_key = add(clinic, "SAMPLE Front desk", "staff")["key"]
    assert call(clinic, "GET", f"/api/fhir/patient/{clinic['patient_id']}", key=staff_key)[0] == 403
    read_key = add(clinic, "SAMPLE Display board", "read_only")["key"]
    visit = {"form": "follow_up", "date": "2026-12-14", "patient_key": clinic["patient_key"], "values": {"weight": 61}}
    status, out = call(clinic, "POST", "/api/encounter", visit, key=read_key)
    assert status == 403 and out["errors"]


def test_a_plugins_visit_is_saved_in_its_name_and_its_correction_waits_for_the_owner(clinic):
    key = add(clinic)["key"]
    visit = {"form": "follow_up", "date": "2026-12-14", "patient_key": clinic["patient_key"], "values": {"weight": 16}}
    status, saved = call(clinic, "POST", "/api/encounter", visit, key=key)
    assert status == 200 and not saved.get("errors"), saved
    eid = saved["encounter_id"]
    by = clinic["con"].execute("SELECT entered_by FROM encounters WHERE id=?", (eid,)).fetchone()[0]
    assert by == "Plugin: SAMPLE Lab link"
    status, out = call(clinic, "POST", f"/api/encounter/{eid}", {**visit, "values": {"weight": 61},
                                                                   "correction": MISTAKE}, key=key)
    assert status == 200 and out.get("pending_correction"), out
    weight = clinic["con"].execute("SELECT value FROM entries WHERE encounter_id=? AND concept='weight' AND voided=0",
                                   (eid,)).fetchone()[0]
    assert str(weight) in ("16", "16.0")  # unchanged until the owner approves (§35)
    assert [r["record_key"] for r in audit(clinic, "plugin.write")] == ["/api/encounter", f"/api/encounter/{eid}"]


def test_a_wrong_or_switched_off_key_opens_nothing(clinic):
    out = add(clinic)
    assert call(clinic, "GET", "/api/search?q=Asha", key="aangan_plugin_" + "x" * 43)[0] == 401
    assert call(clinic, "GET", "/api/search?q=Asha", key="not-a-key")[0] == 401
    status, off = call(clinic, "POST", f"/api/plugins/{out['id']}/off", {}, cookie=clinic["cookie"], origin=clinic["base"])
    assert status == 200 and off["disabled_at"]
    assert call(clinic, "GET", "/api/search?q=Asha", key=out["key"])[0] == 401
    assert audit(clinic, "plugin.switched_off")[0]["detail"] == "SAMPLE Lab link"


def test_a_key_sent_from_a_web_page_elsewhere_or_another_host_is_refused(clinic):
    key = add(clinic)["key"]
    visit = {"form": "follow_up", "date": "2026-12-14", "patient_key": clinic["patient_key"], "values": {"weight": 61}}
    assert call(clinic, "POST", "/api/encounter", visit, key=key, origin="https://example.org")[0] == 403
    assert call(clinic, "GET", "/api/search?q=Asha", key=key, host="aangan.example.org")[0] == 403


def test_a_session_cookie_cannot_stand_in_for_a_plugin_key(clinic):
    # A plugin request is judged only by its key: a wrong key with the owner's cookie is still refused.
    assert call(clinic, "GET", "/api/accounts", key="aangan_plugin_" + "y" * 43, cookie=clinic["cookie"])[0] == 401


def test_without_accounts_there_are_no_plugins(tmp_path):
    con = db.connect(str(tmp_path / "solo.db"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock()))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        c = {"base": f"http://127.0.0.1:{httpd.server_port}"}
        assert call(c, "GET", "/api/search?q=x", key="aangan_plugin_" + "z" * 43)[0] == 401
    finally:
        httpd.shutdown()
        httpd.server_close()
        con.close()


def test_adding_or_switching_off_a_plugin_asks_for_the_owners_second_step():
    assert twofactor.sensitive("POST", ["api", "plugins"])
    assert twofactor.sensitive("POST", ["api", "plugins", "3", "off"])
    assert not twofactor.sensitive("GET", ["api", "plugins"])


def test_the_list_of_paths_is_the_documented_one():
    doc = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "docs", "plugin-api.md"), encoding="utf-8").read()
    for method, rx in plugins.ALLOWED:
        assert f"`{method} {rx.pattern}`" in doc, rx.pattern


from test_accessibility import BROWSER, clinic as seeded  # noqa: E402,F401  (SAMPLE clinic with an owner account)


@pytest.mark.skipif(not BROWSER, reason="no Chrome or Chromium")
@pytest.mark.parametrize("width", [1280, 390])
def test_the_owner_adds_and_switches_off_a_plugin_on_the_account_screen(seeded, width, tmp_path):  # noqa: F811
    playwright = pytest.importorskip("playwright.sync_api")
    c = {"base": seeded}
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.set_default_timeout(10_000)
        page.on("dialog", lambda d: d.accept())
        page.goto(seeded)
        page.get_by_label("Username", exact=True).fill("owner")
        page.keyboard.press("Tab")
        page.keyboard.type("483027")
        page.keyboard.press("Enter")
        page.get_by_role("searchbox", name="Search the register").wait_for()
        page.goto(seeded + "/#account")
        page.get_by_text("Add a plugin", exact=True).click()
        page.get_by_label("Plugin name").fill("SAMPLE Lab link")
        page.get_by_label("What it is for").fill("SAMPLE lab results")
        page.locator(".plugin-row, details").filter(has_text="Add a plugin").get_by_label("Role").select_option("doctor")
        page.get_by_role("button", name="Add plugin").click()
        key = page.locator(".plugin-key").inner_text().strip()
        assert key.startswith("aangan_plugin_")
        page.screenshot(path=str(tmp_path / f"plugin-key-{width}.png"))
        assert call(c, "GET", "/api/search?q=Sita", key=key)[0] == 200
        page.get_by_role("button", name="Done").click()
        row = page.locator(".plugin-row").filter(has_text="SAMPLE Lab link")
        row.get_by_text("Doctor · last used").wait_for()
        row.get_by_role("button", name="Switch off").click()
        page.locator(".plugin-row").filter(has_text="switched off").wait_for()
        page.get_by_text("plugin switched off", exact=False).first.wait_for()  # in the audit trail
        page.screenshot(path=str(tmp_path / f"plugins-{width}.png"), full_page=True)
        assert call(c, "GET", "/api/search?q=Sita", key=key)[0] == 401
        browser.close()
