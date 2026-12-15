"""R4b: two-step sign-in for the owner's sensitive actions (directive 2081, §46(10)). Made-up accounts only."""
import json
import os
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from register import accounts, db, formdefs, server, twofactor  # noqa: E402

pytestmark = pytest.mark.directive("46(10)")
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890", the RFC 6238 test key


@pytest.fixture
def con(tmp_path):
    c = db.connect(str(tmp_path / "register.db"))
    formdefs.load(c)
    yield c
    c.close()


def _owner(con):
    owner, token = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    return owner, token


def _turn_on(con, owner, token):
    secret = twofactor.start(con, owner)["secret"].replace(" ", "")
    codes = twofactor.confirm(con, owner, twofactor.code_at(secret, int(time.time() // 30)), token)["recovery_codes"]
    return secret, codes


def test_codes_follow_rfc_6238():
    assert twofactor.code_at(RFC_SECRET, 59 // 30) == "287082"
    assert twofactor.code_at(RFC_SECRET, 1111111109 // 30) == "081804"
    assert twofactor.code_at(RFC_SECRET, 2000000000 // 30) == "279037"


def test_setting_up_needs_a_right_code_and_gives_eight_recovery_codes_once(con):
    owner, token = _owner(con)
    start = twofactor.start(con, owner)
    assert start["uri"].startswith("otpauth://totp/Aangan%3Aowner?secret=") and "<svg" in start["qr"]
    with pytest.raises(ValueError):
        twofactor.confirm(con, owner, "000000", token)
    assert not twofactor.enabled(con, owner["id"])
    secret = start["secret"].replace(" ", "")
    out = twofactor.confirm(con, owner, twofactor.code_at(secret, int(time.time() // 30)), token)
    assert len(out["recovery_codes"]) == 8 and twofactor.enabled(con, owner["id"])
    stored = con.execute("SELECT totp_recovery FROM clinic_users WHERE id=?", (owner["id"],)).fetchone()[0]
    assert not any(c in stored for c in out["recovery_codes"])  # kept only as hashes


def test_only_the_owner_sets_it_up(con):
    owner, _ = _owner(con)
    doc = accounts.create(con, owner, {"username": "doc", "display_name": "SAMPLE Doctor", "pin": "160285", "role": "doctor"})
    with pytest.raises(ValueError):
        twofactor.start(con, doc)


def test_a_code_opens_sensitive_actions_for_fifteen_minutes_and_is_never_taken_twice(con):
    owner, token = _owner(con)
    secret, _ = _turn_on(con, owner, token)
    now = time.time() + 120  # a later sign-in step
    con.execute("UPDATE clinic_sessions SET verified_until=0")
    assert not twofactor.stepped_up(con, token, now)
    code = twofactor.code_at(secret, int(now // 30))
    assert twofactor.verify(con, owner, code, token, now) == {"ok": True, "minutes": 15}
    assert twofactor.stepped_up(con, token, now) and not twofactor.stepped_up(con, token, now + 16 * 60)
    with pytest.raises(ValueError):
        twofactor.verify(con, owner, code, token, now + 1)  # the same code again


def test_a_recovery_code_works_once(con):
    owner, token = _owner(con)
    _secret, codes = _turn_on(con, owner, token)
    assert twofactor.verify(con, owner, codes[0].upper(), token)["ok"]
    with pytest.raises(ValueError):
        twofactor.verify(con, owner, codes[0], token)
    assert twofactor.status(con, owner, token)["recovery_left"] == 7


def test_wrong_codes_lock_for_a_while(con):
    owner, token = _owner(con)
    secret, _ = _turn_on(con, owner, token)
    for _ in range(accounts.ATTEMPTS):
        with pytest.raises(ValueError):
            twofactor.verify(con, owner, "000000", token)
    with pytest.raises(ValueError, match="Too many"):
        twofactor.verify(con, owner, twofactor.code_at(secret, int(time.time() // 30) + 1), token)


def test_turning_off_needs_a_code_and_the_pc_recovery_clears_it(con):
    owner, token = _owner(con)
    secret, codes = _turn_on(con, owner, token)
    with pytest.raises(ValueError):
        twofactor.turn_off(con, owner, "123456", token)
    assert twofactor.turn_off(con, owner, codes[1], token) == {"ok": True}
    assert not twofactor.enabled(con, owner["id"])
    _turn_on(con, owner, token)
    accounts.recover_owner(con, "owner", "735190")  # lost phone and codes: the local recovery on the PC
    assert not twofactor.enabled(con, owner["id"])
    assert con.execute("SELECT COUNT(*) FROM clinic_audit WHERE action='twofactor.off'").fetchone()[0] == 2


@pytest.mark.parametrize("method,path,expected", [
    ("POST", "api/accounts", True), ("POST", "api/accounts/2", True), ("POST", "api/restore", True),
    ("POST", "api/mirror/connect", True), ("POST", "api/mirror/sync", False), ("POST", "api/corrections/1", True),
    ("GET", "api/fhir/register", True), ("GET", "api/reports/csv", True), ("GET", "recovery-key", True),
    ("GET", "enrol", True), ("GET", "api/accounts", False), ("POST", "api/backup", False),
    ("POST", "api/admin/publish", False), ("POST", "api/encounter", False), ("POST", "api/twofactor/verify", False),
])
def test_which_actions_are_sensitive(method, path, expected):
    assert twofactor.sensitive(method, path.split("/")) is expected


def test_the_server_asks_for_the_code_only_once_it_is_set_up(con):
    owner, token = _owner(con)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    cookie = f"{accounts.COOKIE}={token}"

    def post(path, body):
        req = Request(base + path, data=json.dumps(body).encode(), headers={
            "Content-Type": "application/json", "Cookie": cookie, "Origin": base})
        try:
            with urlopen(req) as r:
                return r.status, json.loads(r.read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    new = {"username": "staff", "display_name": "SAMPLE Staff", "pin": "105739", "role": "staff"}
    try:
        assert post("/api/accounts", new)[0] == 200  # not set up: nothing blocked
        status, data = post("/api/twofactor/start", {})
        secret = data["secret"].replace(" ", "")
        assert post("/api/twofactor/confirm", {"code": twofactor.code_at(secret, int(time.time() // 30))})[0] == 200
        con.execute("UPDATE clinic_sessions SET verified_until=0")
        con.commit()
        status, data = post("/api/accounts", {**new, "username": "staff2"})
        assert status == 403 and data["needs_code"]
        assert con.execute("SELECT COUNT(*) FROM clinic_users WHERE username='staff2'").fetchone()[0] == 0
        assert post("/api/twofactor/verify", {"code": twofactor.code_at(secret, int(time.time() // 30) + 1)})[0] == 200
        assert post("/api/accounts", {**new, "username": "staff2"})[0] == 200
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_an_older_register_gains_the_two_step_columns(tmp_path):
    path = tmp_path / "register.db"
    c = db.connect(str(path))
    c.execute("PRAGMA user_version=3")
    c.commit()
    c.close()
    c = db.connect(str(path))  # columns already there: the migration only records the version
    assert c.execute("PRAGMA user_version").fetchone()[0] == 4
    cols = {r[1] for r in c.execute("PRAGMA table_info(clinic_users)")}
    assert {"totp_secret", "totp_recovery", "totp_last_step"} <= cols
    assert "verified_until" in {r[1] for r in c.execute("PRAGMA table_info(clinic_sessions)")}
    c.close()
