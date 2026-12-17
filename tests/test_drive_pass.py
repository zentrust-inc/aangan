"""One scan at the clinic PC gives a phone everything: the clinic key, an editing code, and the pass to the clinic's own
Google Drive copy. Nobody signs in to Google on the phone, and no Google project but the clinic's own is involved.
Made-up sign-in values only; no network."""
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from fixtures import seed_clinic
from register import db, mirror, mirror_folder, server

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "register" / "static"
NODE = shutil.which("node")


def _connected(folder, secret="sample-secret", refresh="1//sample-refresh"):
    (folder / mirror.CLIENT_FILE).write_text(json.dumps({"installed": {
        "client_id": "123-sample.apps.googleusercontent.com", "client_secret": secret}}))
    (folder / mirror.TOKEN_FILE).write_text(json.dumps({"refresh_token": refresh, "access_token": "a", "expires_at": 0}))


def _lines(drive_pass):
    return base64.urlsafe_b64decode(drive_pass + "=" * (-len(drive_pass) % 4)).decode().split("\n")


def test_the_pass_comes_only_from_the_clinic_pcs_own_connection(tmp_path):
    assert mirror.drive_pass(str(tmp_path)) is None                     # no google-client.json
    (tmp_path / mirror.CLIENT_FILE).write_text(json.dumps({"installed": {"client_id": "123-sample.apps.googleusercontent.com",
                                                                          "client_secret": "sample-secret"}}))
    assert mirror.drive_pass(str(tmp_path)) is None                     # not connected yet
    _connected(tmp_path)
    drive_pass = mirror.drive_pass(str(tmp_path))
    assert re.fullmatch(r"[A-Za-z0-9_-]+", drive_pass)
    assert _lines(drive_pass) == ["123-sample", "sample-secret", "1//sample-refresh"]  # the long tail is put back on the phone


def test_the_device_code_carries_the_pass_with_or_without_an_editing_code():
    key = bytes(range(32))
    plain = mirror.device_code(key)
    assert plain == mirror.enrol_text(key) and plain.startswith("aangan:1:")
    grant = "a" * 48 + ".private"
    assert mirror.device_code(key, grant) == "aangan:2:" + plain[9:] + ":" + grant
    assert mirror.device_code(key, None, "PASS0123456789abcdefgh") == "aangan:3:" + plain[9:] + "::PASS0123456789abcdefgh"
    assert mirror.device_code(key, grant, "PASS0123456789abcdefgh") == f"aangan:3:{plain[9:]}:{grant}:PASS0123456789abcdefgh"


def test_a_full_device_code_still_fits_a_qr_code_read_from_the_screen(tmp_path):
    import qrcode
    import qrcode.constants

    _connected(tmp_path, secret="GOCSPX-" + "s" * 28, refresh="1//0" + "r" * 99)
    grant = "a" * 48 + "." + "p" * 184                                 # the length remote_access.issue makes
    code = mirror.device_code(bytes(32), grant, mirror.drive_pass(str(tmp_path)))
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L)
    q.add_data(code)
    q.make(fit=True)
    assert q.version <= 15, (len(code), q.version)
    assert "<svg" in mirror.enrol_qr_svg(bytes(32), grant, mirror.drive_pass(str(tmp_path)))


@pytest.mark.parametrize("to_folder", [False, True])
def test_the_add_a_phone_page_puts_the_pass_in_the_code_only_for_google_drive(tmp_path, monkeypatch, to_folder):
    dbp = str(tmp_path / "Register" / "register.db")
    os.makedirs(os.path.dirname(dbp))
    seed_clinic(dbp)
    data_dir = Path(dbp).parent
    mirror.load_key(str(data_dir))
    _connected(data_dir)
    con = db.connect(dbp)
    if to_folder:
        cloud = tmp_path / "cloud"
        cloud.mkdir()
        mirror_folder.select(con, str(cloud), str(data_dir))
    shown = []
    monkeypatch.setattr(mirror, "enrol_qr_svg", lambda key, grant=None, drive_pass=None: shown.append(drive_pass) or "<svg></svg>")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), None, dbp))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        page = urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_port}/enrol").read().decode()
    finally:
        httpd.shutdown()
        con.close()
    assert "the pass to the clinic's copy in Google Drive" in page and "Scan a new code" in page
    assert shown == [None] if to_folder else shown == [mirror.drive_pass(str(data_dir))]


def test_the_phone_names_no_google_project_of_its_own():
    remote = "".join(p.read_text(encoding="utf-8") for p in (STATIC / "remote").glob("*.js") if p.name != "jsQR.js")
    assert not re.search(r"\d+-[a-z0-9]+\.apps\.googleusercontent\.com", remote)   # no fixed client ID
    assert "accounts.google.com" not in remote and "gsi/client" not in remote          # no Google sign-in window
    headers = (STATIC / "_headers").read_text(encoding="utf-8")
    policy = next(line for line in headers.splitlines() if "Content-Security-Policy" in line and "connect-src" in line)
    assert "accounts.google.com" not in policy
    assert "https://oauth2.googleapis.com" in policy and "https://www.googleapis.com" in policy


PHONE = r"""
"use strict";
const fs = require("fs"), vm = require("vm");
const [staticDir, keyHex, pass] = process.argv.slice(2);
const kv = new Map(), session = new Map(), calls = [];
let tokenAnswers = [];
const ctx = { console, TextEncoder, TextDecoder, URL, URLSearchParams, Response, Blob, FormData, CompressionStream,
  DecompressionStream, crypto: globalThis.crypto, atob, btoa, setTimeout,
  sessionStorage: { getItem: (k) => session.get(k) ?? null, setItem: (k, v) => session.set(k, v), removeItem: (k) => session.delete(k) },
  fetch: async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET", auth: options.headers?.Authorization || null,
                 body: options.body instanceof URLSearchParams ? Object.fromEntries(options.body) : null });
    if (url === "https://oauth2.googleapis.com/token") {
      const [status, body] = tokenAnswers.shift();
      return new Response(JSON.stringify(body), { status });
    }
    if (url.includes("/drive/v3/files?q=")) return new Response(JSON.stringify({ files: [{ id: "f1" }] }));
    if (url.includes("/upload/drive/v3/files")) return new Response(JSON.stringify({ id: "up1" }));
    if ([2, 4].includes(calls.filter((c) => c.url.endsWith("f1?alt=media")).length)) return new Response("", { status: 401 });
    return new Response(new Uint8Array([1, 2, 3]));
  } };
ctx.window = ctx; ctx.self = ctx;
vm.createContext(ctx);
for (const f of ["lock.js", "drive.js"]) vm.runInContext(fs.readFileSync(`${staticDir}/remote/${f}`, "utf8"), ctx, { filename: f });
ctx.AL.store.get = async (k) => kv.get(k); ctx.AL.store.put = async (k, v) => kv.set(k, v); ctx.AL.store.del = async (k) => kv.delete(k);
(async () => {
  const key = await crypto.subtle.importKey("raw", Buffer.from(keyHex, "hex"), "AES-GCM", false, ["encrypt", "decrypt"]);
  const other = await crypto.subtle.importKey("raw", new Uint8Array(32), "AES-GCM", false, ["encrypt", "decrypt"]);
  const out = {};
  await ctx.AD.restoreSource();
  out.before = { ready: ctx.AD.ready(), has: await ctx.AD.openPass(key) };
  try { await ctx.AD.drive.byName("index.aan"); } catch (e) { out.noPass = { message: e.message, needCode: !!e.needCode }; }
  try { await ctx.AD.keepPass(key, "not a pass"); } catch (e) { out.bad = e.message; }
  await ctx.AD.keepPass(key, pass);
  out.sealed = Buffer.from(kv.get("drive-pass")).toString("latin1");
  tokenAnswers = [[200, { access_token: "t1", expires_in: 3600 }], [200, { access_token: "t2", expires_in: 3600 }],
                  [400, { error: "invalid_grant" }]];
  out.got = [...new Uint8Array(await ctx.AD.drive.byName("index.aan"))];
  out.put = await ctx.AD.drive.put("0".repeat(32) + ".aan", new Uint8Array([9]), "outbox1");
  await ctx.AD.drive.file("f1");   // Google answers 401 once: one new hour from the pass, then it goes on
  // a fresh start of the app on this device: the pass is read back with the clinic key, and only with it
  session.clear();
  out.reopen = await ctx.AD.openPass(key);
  try { await ctx.AD.openPass(other); } catch (e) { out.wrongKey = true; }
  await ctx.AD.openPass(key);
  // Google answers 401, and the pass was taken back at Google
  try { await ctx.AD.drive.file("f1"); } catch (e) { out.ended = { message: e.message, needCode: !!e.needCode }; }
  out.calls = calls;
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


@pytest.mark.skipif(not NODE, reason="needs Node.js")
def test_the_phone_reaches_the_clinics_drive_with_the_pass_alone(tmp_path):
    _connected(tmp_path)
    drive_pass = mirror.drive_pass(str(tmp_path))
    script = tmp_path / "phone.js"
    script.write_text(PHONE, encoding="utf-8")
    done = subprocess.run([NODE, str(script), str(STATIC), "11" * 32, drive_pass], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["before"] == {"ready": False, "has": False}
    assert out["noPass"]["needCode"] and "Scan a new code" in out["noPass"]["message"]
    assert out["bad"] == "That device code is incomplete."
    assert out["sealed"].startswith("AAN1") and "sample-refresh" not in out["sealed"] and drive_pass not in out["sealed"]
    assert out["got"] == [1, 2, 3] and out["put"] == "up1"
    tokens = [c for c in out["calls"] if c["url"] == "https://oauth2.googleapis.com/token"]
    assert tokens[0]["method"] == "POST" and tokens[0]["body"] == {
        "client_id": "123-sample.apps.googleusercontent.com", "client_secret": "sample-secret",
        "refresh_token": "1//sample-refresh", "grant_type": "refresh_token"}
    drive = [c for c in out["calls"] if c["url"] != "https://oauth2.googleapis.com/token"]
    assert all(c["url"].startswith("https://www.googleapis.com/") for c in drive)
    assert [c["auth"] for c in drive[:4]] == ["Bearer t1"] * 4            # list, download, note to the outbox, 401
    assert drive[4]["auth"] == "Bearer t2"                                # renewed once after the 401
    assert len(tokens) == 3                                               # the third: the pass was taken back
    assert out["reopen"] is True and out["wrongKey"] is True
    assert out["ended"]["needCode"] and "no longer works" in out["ended"]["message"]
