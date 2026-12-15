"""The locked mirror, with made-up patients and a pretend Google Drive (no network)."""
import gzip
import hashlib
from pathlib import Path
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import make_jpg, seed_clinic  # noqa: E402
from register import clinic as clinic_settings, db, mirror, server  # noqa: E402


class FakeDrive:
    connected = True

    def __init__(self):
        self.files, self.n, self.puts, self.parents = {}, 0, [], {}

    def find_folder(self, name, parent=None):
        return next((fid for fid, value in self.files.items()
                     if value == ("folder", name) and self.parents[fid] == parent), None)

    def folder(self, name, parent=None):
        self.n += 1
        fid = f"folder{self.n}"
        self.files[fid] = ("folder", name)
        self.parents[fid] = parent
        return fid

    def put(self, name, data, parent, file_id=None):
        if not file_id:
            self.n += 1
            file_id = f"f{self.n}"
        self.files[file_id] = (name, data)
        self.parents[file_id] = parent
        self.puts.append(name)
        return file_id

    def exists(self, fid):
        return fid in self.files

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
                       mirror.Status(), search_fn=server.search_rows, api_fn=server.read_api_all)


@pytest.mark.directive("39")
def test_everything_sent_is_locked_and_opens_with_the_key(clinic):
    drive = FakeDrive()
    res = _sync(clinic, drive)
    assert not res.get("error"), res
    key = mirror.load_key(clinic["data_dir"])
    names = {v[0]: v[1] for v in drive.files.values() if v[0] != "folder"}
    assert {"register.db.aan", "index.aan"} <= set(names)
    # Locked bytes are random, so a short pattern such as the 3-byte JPEG start turns up in a large file by chance
    # (about once in 16 MB). Look only for markers long enough never to appear by chance.
    jpeg_head = bytes.fromhex("ffd8ffe000104a464946")             # the test photo's first 10 bytes (JPEG + "JFIF")
    for name, blob in names.items():
        assert blob[:4] == mirror.MAGIC
        assert blob[4:7] != b"\xff\xd8\xff"                    # no plain photo behind the header
        for plain in (b"Sita Maharjan", b"SQLite format 3", jpeg_head):
            assert plain not in blob, (name, plain)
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
    assert res["files_sent"] == 0 and res["unchanged"] and drive.puts == []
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
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer
    con = db.connect(clinic["dbp"])
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), None, clinic["dbp"]))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    try:
        st = json.loads(urllib.request.urlopen(base + "/api/mirror").read())
        assert st["has_client"] is False and st["connected"] is False and st["synced_at"] is None
        with pytest.raises(urllib.error.HTTPError) as refused:  # D0a: no key before Aangan can check the cloud
            urllib.request.urlopen(base + "/recovery-key")
        assert refused.value.code == 409 and "Connect Google Drive first" in refused.value.read().decode()
        assert not os.path.exists(os.path.join(clinic["data_dir"], "clinic-key.json"))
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


def test_desktop_upgrade_preserves_legacy_clinic_views(clinic, monkeypatch):
    drive = FakeDrive()
    assert _sync(clinic, drive)["patients"]
    key = mirror.load_key(clinic["data_dir"])
    manifest = mirror._manifest(clinic["data_dir"])
    index_id = manifest["folders"]["index"]
    old = json.loads(gzip.decompress(mirror.unseal(key, drive.get(index_id), "index")))
    patient_id, page = next(iter(old["patients"].items()))
    criteria = [{"name": "Sample value", "values": {"2026-12-05": 0}}]
    page.update(criteria=criteria, dates=["2026-12-05"], photos=[81], docs=[{"id": 17, "name": "Sample paper"}])
    thumbnails = b'{"1": "sample"}'
    old["thumbs_digest"] = hashlib.sha256(thumbnails).hexdigest()
    old["criteria_heading"] = "Imported sample measures"
    root = manifest["folders"]["root"]
    drive.put("thumbs.aan", mirror.seal(key, gzip.compress(thumbnails), "thumbs"), root)
    for ref, blob in (("photo:81", b"sample-photo"), ("doc:17", b"sample-paper")):
        old["files"][ref] = drive.put(ref + ".aan", mirror.seal(key, blob, ref), manifest["folders"]["files"])
    old["patients"]["999"] = {"patient": {"key": "different-patient"}, "photos": [444]}
    old["files"]["photo:444"] = "other-photo"
    drive.put("index.aan", mirror.seal(key, gzip.compress(json.dumps(old).encode()), "index"), root, index_id)
    mirror._save_manifest(clinic["data_dir"], manifest)

    for configured, expected in (("", "Imported sample measures"), ("Sample recovery measures", "Sample recovery measures"),
                                 ("", "Sample recovery measures")):
        monkeypatch.setattr(clinic_settings, "CRITERIA_HEADING", configured)
        assert _sync(clinic, drive)["patients"]
        updated = json.loads(gzip.decompress(mirror.unseal(key, drive.get(index_id), "index")))
        carried = updated["patients"][patient_id]
        assert carried["photos"] == [81] and carried["criteria"] == criteria
        assert carried["criteria_dates"] == ["2026-12-05"]
        assert carried["docs"] == page["docs"]
        assert updated["thumbs_digest"] == old["thumbs_digest"]
        assert updated["criteria_heading"] == expected
        assert updated["files"]["photo:81"] == old["files"]["photo:81"]
        assert updated["files"]["doc:17"] == old["files"]["doc:17"]
        assert "photo:444" not in updated["files"]
        assert "recovery" in updated

    # Failure to read the earlier copy keeps the last complete index and backup.
    last_index = drive.get(index_id)
    backup_id = mirror._manifest(clinic["data_dir"])["folders"]["db"]
    last_backup = drive.get(backup_id)
    get = drive.get

    def unreadable(file_id):
        if file_id == index_id:
            raise mirror.DriveError("Sample download failure")
        return get(file_id)

    drive.get = unreadable
    assert _sync(clinic, drive)["error"]
    assert get(index_id) == last_index and get(backup_id) == last_backup


def test_moving_the_register_and_papers_uploads_nothing(clinic):
    drive = FakeDrive()
    assert _sync(clinic, drive)["files_sent"] == 1
    old_folder = Path(clinic["data_dir"])
    folder = old_folder.rename(old_folder.with_name("Renamed clinic register"))
    clinic.update(data_dir=str(folder), dbp=str(folder / "register.db"), docs_dir=str(folder / "documents"))
    # Recover the attachment map from Drive even if the old local manifest is unavailable.
    (folder / mirror.MANIFEST_FILE).unlink()
    cloud_before = dict(drive.files)
    drive.puts.clear()

    counts = mirror.preview(clinic["dbp"], drive, server.patient,
                            lambda c, pid, d: server.mirror_files(c, pid, d, clinic["docs_dir"]))
    assert counts == {"reuse": 1, "upload": 0, "missing": 0}
    assert drive.files == cloud_before and not drive.puts
    assert not (folder / mirror.MANIFEST_FILE).exists()

    result = _sync(clinic, drive)
    assert result["unchanged"] and result["files_sent"] == 0
    assert drive.files == cloud_before and drive.puts == []


def test_adopts_an_authenticated_legacy_photo_after_its_path_changes(clinic, tmp_path):
    drive = FakeDrive()
    assert _sync(clinic, drive)["patients"]
    key = mirror.load_key(clinic["data_dir"])
    manifest = mirror._manifest(clinic["data_dir"])
    folders = manifest["folders"]
    original_path = tmp_path / "original"
    original_path.mkdir()
    photo = original_path / "sample.jpg"
    photo.write_bytes(b"sample encrypted photo contents")
    old_oid = mirror.object_id(key, "photo:" + str(photo))
    old_file = drive.put(old_oid + ".aan", mirror.seal(key, photo.read_bytes(), old_oid), folders["files"])
    index = json.loads(gzip.decompress(mirror.unseal(key, drive.get(folders["index"]), "index")))
    pid = str(clinic["sita"]["id"])
    index["patients"][pid]["photos"] = [41]
    index["files"]["photo:41"] = old_file
    drive.put("index.aan", mirror.seal(key, gzip.compress(json.dumps(index).encode()), "index"),
              folders["root"], folders["index"])
    renamed_photo = original_path.rename(tmp_path / "moved") / "sample.jpg"

    def patient(con, patient_id):
        page = server.patient(con, patient_id)
        if str(patient_id) == pid:
            page["photos"] = [41]
        return page

    def files(con, patient_id, page):
        standard = server.mirror_files(con, patient_id, page, clinic["docs_dir"])
        return standard + ([("photo:41", "photo:" + str(renamed_photo), renamed_photo.read_bytes)]
                           if str(patient_id) == pid else [])

    drive.puts.clear()
    assert mirror.preview(clinic["dbp"], drive, patient, files) == {"reuse": 2, "upload": 0, "missing": 0}
    assert not drive.puts
    result = mirror.sync(clinic["dbp"], drive, patient, files, mirror.Status(), search_fn=server.search_rows)
    assert result["files_sent"] == 0
    updated = json.loads(gzip.decompress(mirror.unseal(key, drive.get(folders["index"]), "index")))
    assert updated["files"]["photo:41"] == old_file

    renamed_photo.write_bytes(b"different sample photo contents")
    assert mirror.preview(clinic["dbp"], drive, patient, files)["upload"] == 1
    assert mirror.sync(clinic["dbp"], drive, patient, files, mirror.Status(),
                       search_fn=server.search_rows)["files_sent"] == 1
    assert drive.exists(old_file)


def test_missing_paper_blocks_replacement_of_last_good_mirror(clinic):
    drive = FakeDrive()
    assert _sync(clinic, drive)["patients"]
    key = mirror.load_key(clinic["data_dir"])
    folders = mirror._manifest(clinic["data_dir"])["folders"]
    old_index, old_backup = drive.get(folders["index"]), drive.get(folders["db"])
    index = json.loads(gzip.decompress(mirror.unseal(key, old_index, "index")))
    drive.delete(next(iter(index["recovery"]["papers"].values())))
    next(Path(clinic["docs_dir"]).rglob("*.jpg")).unlink()
    drive.puts.clear()
    assert mirror.preview(clinic["dbp"], drive, server.patient,
                          lambda c, pid, page: server.mirror_files(c, pid, page, clinic["docs_dir"]))["missing"] >= 1
    assert _sync(clinic, drive)["error"]
    assert not drive.puts
    assert drive.get(folders["index"]) == old_index and drive.get(folders["db"]) == old_backup



def test_failed_index_upload_keeps_previous_backup(clinic, monkeypatch):
    drive = FakeDrive()
    assert _sync(clinic, drive)["patients"]
    manifest = mirror._manifest(clinic["data_dir"])
    old_index, old_backup = (manifest["folders"][key] for key in ("index", "db"))
    encrypted = drive.get(old_index), drive.get(old_backup)
    with db.connect(clinic["dbp"]) as con:
        con.execute("UPDATE patients SET name=? WHERE id=?", ("Sample updated record", clinic["sita"]["id"]))
    put = drive.put

    def interrupted(name, data, parent, file_id=None):
        if name == "index.aan":
            raise mirror.DriveError("Simulated interrupted index upload")
        return put(name, data, parent, file_id)

    monkeypatch.setattr(drive, "put", interrupted)
    assert _sync(clinic, drive)["error"]
    assert (drive.get(old_index), drive.get(old_backup)) == encrypted
    assert mirror._manifest(clinic["data_dir"])["folders"]["db"] == old_backup
