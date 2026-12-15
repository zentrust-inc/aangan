"""D0a: restore before Sync. A fresh install never makes a new clinic key over an existing cloud copy."""
import gzip
import json
import os
import shutil
import threading
import urllib.error
import urllib.request
from contextlib import closing
from http.server import ThreadingHTTPServer

import pytest

from fixtures import seed_clinic
from register import accounts, db, mirror, mirror_folder, restore, server
from test_mirror import FakeDrive


def make_clinic(folder, owner=True):
    folder.mkdir()
    dbp = str(folder / "register.db")
    seed_clinic(dbp)
    if owner:
        with closing(db.connect(dbp)) as con:
            accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    return dbp


def sync(dbp, drive):
    return mirror.sync(dbp, drive, server.patient, lambda c, pid, d: [], mirror.Status(),
                       search_fn=server.search_rows, api_fn=server.read_api_all)


def snapshot(drive):
    return {fid: value for fid, value in drive.files.items()}


def index_opens_with(drive, key):
    root = drive.find_folder(mirror.ROOT_NAME)
    index_id = next(fid for fid, name in drive.list(root) if name == "index.aan")
    return json.loads(gzip.decompress(mirror.unseal(key, drive.get(index_id), "index")))


@pytest.fixture
def synced_clinic(tmp_path):
    """A clinic that has synced once, then lost its PC. The recovery key was printed."""
    drive = FakeDrive()
    old = tmp_path / "old"
    dbp = make_clinic(old)
    assert sync(dbp, drive).get("synced_at")
    printed = mirror.recovery_text(mirror.load_key(str(old)))
    shutil.rmtree(old)
    return drive, printed


def test_fresh_install_refuses_to_sync_over_an_existing_clinic(tmp_path, synced_clinic):
    drive, _ = synced_clinic
    before, puts = snapshot(drive), len(drive.puts)
    dbp = make_clinic(tmp_path / "fresh")
    status = mirror.Status()
    result = mirror.sync(dbp, drive, server.patient, lambda c, pid, d: [], status)
    assert result["error"] == mirror.RESTORE_FIRST
    assert status.as_dict()["error"] == mirror.RESTORE_FIRST
    assert not os.path.exists(tmp_path / "fresh" / mirror.KEY_FILE)  # refused before any key was made
    assert snapshot(drive) == before and len(drive.puts) == puts  # the cloud copy is untouched
    with pytest.raises(mirror.DriveError, match="Restore the existing clinic first"):
        mirror.preview(dbp, drive, server.patient, lambda c, pid, d: [])


def test_a_cloud_folder_without_an_index_is_also_protected(tmp_path):
    drive = FakeDrive()
    root = drive.folder(mirror.ROOT_NAME)
    drive.folder("files", root)  # a first Sync that stopped before its index
    dbp = make_clinic(tmp_path / "fresh")
    assert sync(dbp, drive)["error"] == mirror.RESTORE_FIRST
    assert not os.path.exists(tmp_path / "fresh" / mirror.KEY_FILE)


def test_a_new_clinic_with_no_cloud_copy_syncs_as_before(tmp_path):
    drive = FakeDrive()
    dbp = make_clinic(tmp_path / "new")
    assert mirror.needs_restore(str(tmp_path / "new"), drive) is None
    assert sync(dbp, drive).get("synced_at")
    assert os.path.exists(tmp_path / "new" / mirror.KEY_FILE)
    assert mirror.needs_restore(str(tmp_path / "new"), drive) is None


@pytest.mark.directive("39")
def test_restore_then_incremental_sync_keeps_the_printed_key(tmp_path, synced_clinic):
    drive, printed = synced_clinic
    fresh = tmp_path / "fresh"
    dbp = make_clinic(fresh, owner=False)
    with closing(db.connect(dbp)) as con:
        actor = accounts.bootstrap(con, {"username": "fresh", "display_name": "SAMPLE Fresh", "pin": "483027"})[0]
        restore.apply(con, dbp, str(fresh / "documents"), actor, {"source": "cloud", "key": printed}, drive)
    assert mirror.recovery_text(mirror.load_key(str(fresh))) == printed
    assert mirror.needs_restore(str(fresh), drive) is None
    result = sync(dbp, drive)
    assert result.get("synced_at") and result["files_sent"] == 0  # incremental: nothing new to send
    assert index_opens_with(drive, mirror.key_from_recovery(printed))["made_at"] == result["synced_at"]


def test_a_different_key_on_this_pc_is_refused_in_plain_words(tmp_path, synced_clinic):
    drive, printed = synced_clinic
    before = snapshot(drive)
    fresh = tmp_path / "fresh"
    dbp = make_clinic(fresh)
    mirror.load_key(str(fresh))  # a key made here earlier, by an older version
    assert sync(dbp, drive)["error"] == mirror.WRONG_KEY
    assert snapshot(drive) == before
    assert index_opens_with(drive, mirror.key_from_recovery(printed))


@pytest.mark.parametrize("existing_copy", [True, False])
def test_key_pages_make_no_key_over_an_existing_clinic(tmp_path, existing_copy):
    cloud = tmp_path / "cloud"
    cloud.mkdir()
    if existing_copy:
        (cloud / mirror.ROOT_NAME).mkdir()
    fresh = tmp_path / "fresh"
    dbp = make_clinic(fresh, owner=False)  # no accounts yet: the pages open without a sign-in, as in test_mirror
    con = db.connect(dbp)
    mirror_folder.select(con, str(cloud), str(fresh))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), None, dbp))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    try:
        status = json.loads(urllib.request.urlopen(base + "/api/mirror").read())
        if existing_copy:
            assert status["restore_first"] == mirror.RESTORE_FIRST
            for path in ("/recovery-key", "/enrol"):
                with pytest.raises(urllib.error.HTTPError) as refused:
                    urllib.request.urlopen(base + path)
                assert refused.value.code == 409 and "Restore the existing clinic first" in refused.value.read().decode()
            assert not os.path.exists(fresh / mirror.KEY_FILE)
        else:
            assert status["restore_first"] is None
            assert "recovery key" in urllib.request.urlopen(base + "/recovery-key").read().decode()
            assert os.path.exists(fresh / mirror.KEY_FILE)
    finally:
        httpd.shutdown()
        con.close()
