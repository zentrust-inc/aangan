"""aangan.log (D1): written in the data folder however Aangan is started, cut at 5 MB, and never holding patient
details. Every name and number here is made up."""
import http.cookiejar
import json
import logging
import os
import socket
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from register import __main__ as aangan  # noqa: E402
from register import app, logs, server  # noqa: E402

NAME = "Sunita Namuna"        # a made-up patient (namuna: sample)
MOBILE = "9800000099"


@pytest.fixture(autouse=True)
def put_back_the_streams(monkeypatch):
    """Each test may replace sys.stdout and sys.stderr, as Aangan does; put them back afterwards."""
    for name in ("stdout", "stderr", "excepthook"):
        monkeypatch.setattr(sys, name, getattr(sys, name))
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    yield
    for h in list(logs.log.handlers):
        logs.log.removeHandler(h)
        h.close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def settings(tmp_path, port=None) -> tuple[str, str]:
    data = tmp_path / "Register"
    ini = tmp_path / "config.ini"
    ini.write_text(f"[register]\ndata_dir = {data}\nport = {port or free_port()}\n", encoding="utf-8")
    return str(ini), str(data)


def read_log(data: str) -> str:
    for h in logs.log.handlers:
        h.flush()
    with open(os.path.join(data, "aangan.log"), encoding="utf-8") as f:
        return f.read()


def start_and_stop(db_path, port=8765, open_browser=True, drug_index=None, backup_dirs=None):
    """What serve() does, without waiting for the black window to be closed."""
    httpd = server.start(db_path, 0, drug_index, backup_dirs)
    print(f"Register is running at http://127.0.0.1:{httpd.server_address[1]}/  (close this window to stop)")
    httpd.server_close()


def test_start_aangan_bat_writes_the_log_and_still_shows_every_message(tmp_path, monkeypatch, capsys):
    """Start Aangan.bat runs "python -m register serve" in a black window."""
    ini, data = settings(tmp_path)
    monkeypatch.setattr(server, "serve", start_and_stop)
    assert aangan.main(["serve", "--config", ini, "--no-browser"]) == 0
    shown = capsys.readouterr().out
    log = read_log(data)
    for said in ("Medicine list:", "Register is running at"):
        assert said in shown and said in log
    assert "started (serve)" in log


def test_the_aangan_icon_writes_the_log_with_no_window(tmp_path, monkeypatch):
    """The Aangan icon runs "pythonw -m register app": there is no black window, so sys.stdout is None."""
    ini, data = settings(tmp_path)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    opened = []
    monkeypatch.setattr(app, "packages_up_to_date", lambda: None)
    monkeypatch.setattr(app, "own_window", lambda url, data_dir: opened.append(url) or False)
    monkeypatch.setattr(app, "open_window", lambda url: opened.append(url))
    monkeypatch.setattr(app, "watch", lambda srv, **kw: None)
    assert aangan.main(["app", "--config", ini]) == 0
    assert opened
    print("a message from a part of Aangan that prints")
    print("a warning", file=sys.stderr)
    log = read_log(data)
    for said in ("started (app)", "Medicine list:", "Aangan opened at", "Aangan closed at",
                 "a message from a part of Aangan that prints", "WARNING a warning"):
        assert said in log


def test_the_app_started_from_a_command_window_writes_the_log_too(tmp_path, monkeypatch, capsys):
    ini, data = settings(tmp_path)
    monkeypatch.setattr(app, "packages_up_to_date", lambda: None)
    monkeypatch.setattr(app, "own_window", lambda url, data_dir: False)
    monkeypatch.setattr(app, "open_window", lambda url: None)
    monkeypatch.setattr(app, "watch", lambda srv, **kw: None)
    assert aangan.main(["app", "--config", ini]) == 0
    assert "Aangan opened at" in capsys.readouterr().out
    assert "Aangan opened at" in read_log(data)


def test_a_tool_from_the_command_line_notes_itself_and_keeps_its_window(tmp_path, capsys):
    """python -m register reset-pin: the log says it ran; its answer still shows in the window."""
    ini, data = settings(tmp_path)
    assert aangan.main(["reset-pin", "--config", ini]) == 0
    assert "superadmin PIN is cleared" in capsys.readouterr().out
    assert "started (reset-pin)" in read_log(data)


def test_the_log_is_cut_at_its_size_and_keeps_the_last_files(tmp_path):
    data = str(tmp_path)
    logs.setup(data, "serve", streams=False)
    handler = logs.log.handlers[0]
    assert (handler.maxBytes, handler.backupCount) == (5 * 1024 * 1024, 5)
    logs.setup(data, "serve", streams=False, max_bytes=2000, backups=2)
    for i in range(300):
        logs.log.info("line %d of a long day at the clinic", i)
    names = sorted(os.listdir(data))
    assert names == ["aangan.log", "aangan.log.1", "aangan.log.2"]
    for n in names:
        assert os.path.getsize(os.path.join(data, n)) <= 2000
    assert "line 299 " in read_log(data)


def test_an_unwritable_data_folder_does_not_stop_aangan(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(logs.logging.handlers, "RotatingFileHandler",
                        lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, "Access is denied")))
    assert logs.setup(str(tmp_path), "serve") is None
    print("still shown")
    assert "still shown" in capsys.readouterr().out


def test_an_error_is_logged_by_its_kind_and_place_never_its_message():
    try:
        int(NAME)
    except ValueError as e:
        said = logs.describe(e)
    assert said.startswith("ValueError at tests/test_log_file.py:") and NAME not in said
    try:
        open(os.path.join(os.sep, "no such folder", NAME + ".jpg"), encoding="utf-8")
    except OSError as e:
        said = logs.describe(e)
    assert "ENOENT" in said and NAME not in said


def test_a_saved_patient_never_reaches_the_log(tmp_path, monkeypatch):
    """Save a made-up patient through the screens' own route, search for them, open their page, and make two errors
    that carry the name. aangan.log has the errors, and not the name or the number."""
    ini, data = settings(tmp_path)
    running = {}

    def serve_in_background(db_path, port=8765, open_browser=True, drug_index=None, backup_dirs=None):
        httpd = server.start(db_path, 0, drug_index, backup_dirs)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        running["httpd"] = httpd

    monkeypatch.setattr(server, "serve", serve_in_background)
    aangan.main(["serve", "--config", ini, "--no-browser"])
    httpd = running["httpd"]
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def post(path, body):
        req = urllib.request.Request(url + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Origin": url})
        return json.loads(client.open(req).read())

    try:
        post("/api/session/setup", {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
        saved = post("/api/encounter", {"form": "first_visit", "date": "2026-12-01",
                                        "values": {"name": NAME, "mobile": MOBILE, "sex": "Female",
                                                   "address_text": "Kalimati"}})
        assert not saved.get("errors"), saved
        found = json.loads(client.open(url + "/api/search?q=" + urllib.parse.quote(NAME)).read())
        pid = found[0]["id"] if isinstance(found, list) else found["results"][0]["id"]
        client.open(url + f"/api/patient/{pid}").read()

        real_search = server.search

        def search_that_fails(con, q, cat=None):  # an unexpected fault while a name is being looked up
            real_search(con, q, cat=cat)
            raise ValueError(f"could not read {q}")

        monkeypatch.setattr(server, "search", search_that_fails)
        with pytest.raises((urllib.error.URLError, ConnectionError, OSError)):
            client.open(url + "/api/search?q=" + urllib.parse.quote(NAME)).read()

        def background_fault():
            raise KeyError(f"{NAME} {MOBILE}")

        t = threading.Thread(target=background_fault, name="sample-fault")
        t.start()
        t.join()
    finally:
        httpd.shutdown()
        httpd.server_close()
    log = read_log(data)
    assert "A request failed: ValueError at" in log
    assert "An error in the background (sample-fault): KeyError at" in log
    for detail in (NAME, *NAME.split(), MOBILE):
        assert detail not in log
