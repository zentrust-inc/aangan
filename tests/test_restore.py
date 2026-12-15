import base64
import os
from pathlib import Path
import shutil
from contextlib import closing

import pytest

from fixtures import make_jpg, seed_clinic
from register import accounts, db, documents, mirror, restore, server
from test_mirror import FakeDrive

TABLES = ("patients", "encounters", "entries", "documents", "document_pages", "clinic_users",
          "dict_versions", "form_drafts", "clinic_audit")


def register_contents(con):
    return {table: [tuple(row) for row in con.execute(f"SELECT * FROM {table} ORDER BY 1")]
            for table in TABLES}


def setup_owner(con, username):
    return accounts.bootstrap(con, {"username": username, "display_name": "SAMPLE " + username, "pin": "483027"})[0]


@pytest.mark.directive("39")
@pytest.mark.parametrize("method", ["local", "cloud"])
def test_fresh_install_recovers_register_and_hidden_paper(tmp_path, method):
    old = tmp_path / "old"
    old.mkdir()
    path = old / "register.db"
    info = seed_clinic(path)
    paper = Path(make_jpg(tmp_path / "sample.jpg")).read_bytes()
    drive = FakeDrive()
    with closing(db.connect(path)) as source:
        setup_owner(source, "original")
        added = documents.add(source, str(old / "documents"), {
            "patient_key": info["sita"]["key"], "doc_type": "Lab report", "entered_by": "SAMPLE original",
            "pages": [{"name": "SAMPLE", "data": base64.b64encode(paper).decode()}],
        })
        assert "document_id" in added
        assert documents.void(source, added["document_id"], "SAMPLE original", "SAMPLE retake").get("patient_key") == info["sita"]["key"]
        source.execute("INSERT INTO dict_versions(kind,key,version,data,saved_by,saved_at) VALUES (?,?,?,?,?,?)",
                       ("form", "sample_form", 1, '{"name":"SAMPLE form"}', "SAMPLE original", "2026-01-01"))
        source.execute("INSERT INTO form_drafts VALUES (?,?,?,?,?)",
                       ("sample_draft", "{}", 1, "SAMPLE original", "2026-01-01"))
        source.commit()
        original = register_contents(source)
    local_backup, = server.backup(path, [tmp_path / "usb"])
    assert mirror.sync(path, drive, server.patient, lambda c, pid, data: [],
                       mirror.Status()).get("synced_at")
    key = mirror.recovery_text(mirror.load_key(old))
    shutil.rmtree(old)

    fresh = tmp_path / "fresh"
    fresh.mkdir()
    new_path = fresh / "register.db"
    with closing(db.connect(new_path)) as target:
        actor = setup_owner(target, "temporary")
        before = register_contents(target)
        if method == "cloud":
            with pytest.raises(ValueError, match="could not open"):
                restore.apply(target, new_path, fresh / "documents", actor,
                              {"source": "cloud", "key": mirror.recovery_text(os.urandom(32))}, drive)
            assert register_contents(target) == before
        snapshot = restore.apply(target, new_path, fresh / "documents", actor,
                                 {"source": method, "path": local_backup, "key": key}, drive)
        recovered = register_contents(target)
        audit = recovered["clinic_audit"].pop()
        assert audit[4:6] == ("backup.restored", method)
        assert original == recovered
        assert not target.execute("SELECT 1 FROM clinic_sessions").fetchone()
        assert accounts.login(target, {"username": "original", "pin": "483027"})
        sha, mime = restore.paper_rows(target)[0]
        assert Path(documents.page_path(fresh / "documents", sha, mime)).read_bytes() == paper
    with closing(db.connect(fresh / snapshot)) as kept:
        assert register_contents(kept) == before
    if method == "cloud":
        assert mirror.recovery_text(mirror.load_key(fresh)) == key
        assert mirror.sync(new_path, drive, server.patient, lambda c, pid, data: [],
                           mirror.Status())["files_sent"] == 0
