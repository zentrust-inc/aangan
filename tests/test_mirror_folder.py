import gzip
import json

import pytest

from fixtures import seed_clinic
from register import db, mirror, mirror_folder, outbox, server


@pytest.mark.directive("39")
def test_folder_backup_and_manual_import_are_encrypted(tmp_path):
    clinic, cloud = tmp_path / "clinic", tmp_path / "cloud"
    clinic.mkdir()
    cloud.mkdir()
    dbp = str(clinic / "register.db")
    patient = seed_clinic(dbp)["sita"]
    con = db.connect(dbp)
    with pytest.raises(ValueError, match="separate"):
        mirror_folder.select(con, str(clinic), str(clinic))
    assert mirror_folder.select(con, str(cloud), str(clinic)) == str(cloud)
    drive = mirror_folder.Folder(mirror_folder.selected(con))

    def sync():
        return mirror.sync(dbp, drive, server.patient, lambda *_: [], mirror.Status(),
                           take_in_fn=lambda dest, folder: outbox.take_in(con, dest, mirror.load_key(str(clinic)), folder, None))

    assert sync()["phone"]["applied"] == 0
    root = cloud / "Aangan mirror"
    key = mirror.load_key(str(clinic))
    cipher = (root / "index.aan").read_bytes()
    assert b"Sita" not in cipher and cipher.startswith(mirror.MAGIC)
    snapshot = json.loads(gzip.decompress(mirror.unseal(key, cipher, "index")))
    assert snapshot["transport"] == "folder"
    assert mirror.last_synced(con, drive) and mirror.last_synced(con) is None
    assert drive.get(snapshot["recovery"]["db"]).startswith(mirror.MAGIC)
    with pytest.raises(ValueError, match="outside"):
        drive.get("../clinic/clinic-key.json")

    nid = "a" * 32
    note = {"id": nid, "path": "/api/encounter", "body": {"patient_key": patient["key"], "entered_by": "Test Doctor",
                                                      "date": "2026-12-10", "form": "vitals_only", "values": {"weight": 63}}}
    locked = mirror.seal(key, gzip.compress(json.dumps(note).encode()), "outbox/" + nid)
    f = root / "outbox" / (nid + ".aan")
    f.write_bytes(locked)
    assert not con.execute("SELECT 1 FROM outbox").fetchone()
    assert sync()["phone"]["applied"] == 1 and not f.exists()
    assert sync()["phone"]["applied"] == 0
    con.close()
