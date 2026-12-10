"""The locked mirror, with made-up patients and a pretend Google Drive (no network)."""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import make_jpg, seed_clinic  # noqa: E402
from register import db, mirror, server  # noqa: E402


class FakeDrive:
    connected = True

    def __init__(self):
        self.files, self.n, self.puts = {}, 0, []

    def folder(self, name, parent=None):
        self.n += 1
        fid = f"folder{self.n}"
        self.files[fid] = ("folder", name)
        return fid

    def put(self, name, data, parent, file_id=None):
        if not file_id:
            self.n += 1
            file_id = f"f{self.n}"
        self.files[file_id] = (name, data)
        self.puts.append(name)
        return file_id

    def exists(self, fid):
        return fid in self.files

    parents: dict = {}

    def add(self, name, data, parent):
        """A file a phone put in a folder."""
        self.n += 1
        fid = f"p{self.n}"
        self.files[fid] = (name, data)
        self.parents = {**self.parents, fid: parent}
        return fid

    def list(self, parent):
        return [(fid, self.files[fid][0]) for fid, p in self.parents.items() if p == parent and fid in self.files]

    def get(self, fid):
        return self.files[fid][1]

    def delete(self, fid):
        self.files.pop(fid, None)


@pytest.fixture()
def clinic(tmp_path):
    import base64

    from register import documents
    dbp = str(tmp_path / "Register" / "register.db")
    os.makedirs(os.path.dirname(dbp))
    info = seed_clinic(dbp)
    docs_dir = os.path.join(os.path.dirname(dbp), "documents")
    con = db.connect(dbp)
    jpg = open(make_jpg(str(tmp_path / "p.jpg")), "rb").read()
    res = documents.add(con, docs_dir, {"patient_key": info["sita"]["key"], "doc_type": "Lab report", "date_written": "2022-03-09",
                                        "entered_by": "Test Nurse", "pages": [{"name": "p.jpg", "data": base64.b64encode(jpg).decode()}]})
    assert not res.get("errors"), res
    con.commit()
    con.close()
    info.update(dbp=dbp, data_dir=os.path.dirname(dbp), docs_dir=docs_dir)
    return info


def _sync(clinic, drive):
    return mirror.sync(clinic["dbp"], drive, server.patient, lambda c, pid, d: server.mirror_files(c, pid, d, clinic["docs_dir"]),
                       mirror.Status(), search_fn=server.search_rows)


def test_everything_sent_is_locked_and_opens_with_the_key(clinic):
    drive = FakeDrive()
    res = _sync(clinic, drive)
    assert not res.get("error"), res
    key = mirror.load_key(clinic["data_dir"])
    names = {v[0]: v[1] for v in drive.files.values() if v[0] != "folder"}
    assert {"register.db.aan", "index.aan"} <= set(names)
    for name, blob in names.items():
        assert blob[:4] == mirror.MAGIC
        assert b"Sita" not in blob and b"Maharjan" not in blob and b"\xff\xd8\xff" not in blob and b"SQLite" not in blob
    index = json.loads(gzip.decompress(mirror.unseal(key, names["index.aan"], "index")))
    assert res["patients"] == len(index["patients"]) and any(p["patient"]["name"] == "Sita Maharjan" for p in index["patients"].values())
    assert gzip.decompress(mirror.unseal(key, names["register.db.aan"], "register.db"))[:15] == b"SQLite format 3"
    # each paper: its own locked file, found through the index; the file name says nothing
    ref, fid = next((r, f) for r, f in index["files"].items() if r.startswith("page:"))
    name, blob = drive.files[fid]
    assert name.endswith(".aan") and len(name) == 36
    assert mirror.unseal(key, blob, name[:-4])[:3] == b"\xff\xd8\xff"
    with pytest.raises(ValueError):
        mirror.unseal(os.urandom(32), names["index.aan"], "index")      # another key: nothing
    with pytest.raises(ValueError):
        mirror.unseal(key, names["index.aan"], "register.db")           # passed off as another file: refused


def test_second_sync_sends_only_what_is_new(clinic):
    drive = FakeDrive()
    _sync(clinic, drive)
    first = len(drive.puts)
    drive.puts.clear()
    res = _sync(clinic, drive)
    assert res["files_sent"] == 0 and sorted(drive.puts) == ["index.aan", "register.db.aan"]  # papers already sent: not again
    assert first > 2


def test_recovery_key_round_trip_and_key_stays_put(clinic):
    key = mirror.load_key(clinic["data_dir"])
    assert mirror.load_key(clinic["data_dir"]) == key                   # made once
    text = mirror.recovery_text(key)
    assert len(text.split()) == 13 and mirror.key_from_recovery(text.lower()) == key


def test_drive_asks_only_for_its_own_files(tmp_path):
    (tmp_path / "google-client.json").write_text(json.dumps({"installed": {"client_id": "made-up.apps.googleusercontent.com",
                                                                            "client_secret": "x"}}))
    d = mirror.Drive(str(tmp_path))
    assert d.has_client and not d.connected
    url = d.auth_url("http://127.0.0.1:8765/oauth2callback", "s", "v" * 50)
    assert "scope=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fdrive.file" in url and "code_challenge=" in url
    assert "drive.readonly" not in url and "auth%2Fdrive&" not in url


def test_sync_page_routes(clinic):
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    con = db.connect(clinic["dbp"])
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), None, clinic["dbp"]))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    try:
        st = json.loads(urllib.request.urlopen(base + "/api/mirror").read())
        assert st["has_client"] is False and st["connected"] is False and st["synced_at"] is None
        page = urllib.request.urlopen(base + "/recovery-key").read().decode()
        assert "recovery key" in page and os.path.exists(os.path.join(clinic["data_dir"], "clinic-key.json"))
    finally:
        httpd.shutdown()


def test_start_does_not_schedule_cloud_work(clinic, monkeypatch):
    def unexpected(**kwargs):
        pytest.fail(f"Started a background thread: {kwargs}")

    monkeypatch.setattr(server.threading, "Thread", unexpected)
    httpd = server.start(clinic["dbp"], port=0)
    httpd.server_close()


def test_index_carries_search_lines_but_not_the_lab_test_lines(clinic):
    drive = FakeDrive()
    _sync(clinic, drive)
    key = mirror.load_key(clinic["data_dir"])
    names = {v[0]: v[1] for v in drive.files.values() if v[0] != "folder"}
    index = json.loads(gzip.decompress(mirror.unseal(key, names["index.aan"], "index")))
    fields = {row[0] for rows in index["search"].values() for row in rows}
    assert {"name", "phone", "clinic number"} <= fields and "lab test" not in fields  # the phone makes those from the values
    assert "thumbs.aan" not in names and "thumbs_digest" not in index
