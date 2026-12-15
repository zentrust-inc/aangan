"""R9a: the extra backup folder (config.ini backup_dir) is an unlocked copy for a disk kept at the clinic, so Aangan
never writes it into a cloud-synced folder or the Sync folder. Made-up clinic only."""
import base64
from contextlib import closing
from pathlib import Path

import pytest

from fixtures import PATIENTS as seed_names, make_jpg, seed_clinic
from register import db, documents, extra_backup, mirror_folder, restore, server


@pytest.fixture()
def clinic(tmp_path):
    """A made-up clinic with one paper, in tmp_path/Register."""
    data = tmp_path / "Register"
    data.mkdir()
    path = data / "register.db"
    info = seed_clinic(path)
    paper = Path(make_jpg(tmp_path / "sample.jpg")).read_bytes()
    with closing(db.connect(path)) as con:
        added = documents.add(con, str(data / "documents"), {
            "patient_key": info["sita"]["key"], "doc_type": "Lab report", "entered_by": "SAMPLE owner",
            "pages": [{"name": "SAMPLE", "data": base64.b64encode(paper).decode()}],
        })
        assert "document_id" in added
        con.commit()
    extra_backup._logged.clear()
    return path


def own_copy(path):
    return list(Path(path).parent.joinpath("backups").glob("register-????-??-??.db"))


@pytest.mark.directive("39")
@pytest.mark.parametrize("cloud", ["OneDrive", "OneDrive - SAMPLE Clinic", "Dropbox", "Google Drive", "My Drive",
                                   "iCloudDrive", "onedrive"])
def test_an_extra_backup_folder_inside_a_cloud_folder_is_refused_and_nothing_is_written(clinic, tmp_path, cloud, capsys):
    target = tmp_path / "Users" / "SAMPLE" / cloud / "Aangan" / "extra backup"
    made = server.backup(str(clinic), [str(clinic.parent / "backups"), str(target)])
    assert len(made) == 1 and len(own_copy(clinic)) == 1  # the register's own backup is still made
    assert not (tmp_path / "Users" / "SAMPLE" / cloud).exists()  # not even the folder was made
    said = capsys.readouterr().out
    assert f"Extra backup folder {target} not used" in said and "cloud app syncs" in said and "unlocked copy" in said
    server.backup(str(clinic), [str(target)])  # the hourly run says it once, not every hour
    assert "not used" not in capsys.readouterr().out


@pytest.mark.directive("39")
def test_a_plain_folder_still_gets_the_dated_copy_and_its_papers(clinic, tmp_path):
    usb = tmp_path / "E" / "Aangan backup"
    made = server.backup(str(clinic), [str(clinic.parent / "backups"), str(usb)])
    copy, = usb.glob("register-????-??-??.db")
    assert str(copy) in made
    with closing(db.connect(copy)) as con:
        rows = restore.paper_rows(con)
        assert rows and con.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == len(seed_names)
    for sha, mime in rows:
        assert Path(documents.page_path(str(usb / "documents"), sha, mime)).is_file()


@pytest.mark.directive("39")
@pytest.mark.parametrize("where", ["the folder", "inside it"])
def test_the_sync_folder_is_refused_as_an_extra_backup_folder(clinic, tmp_path, where, capsys):
    sync = tmp_path / "Nepal cloud"
    sync.mkdir()
    with closing(db.connect(clinic)) as con:
        assert mirror_folder.select(con, str(sync), str(clinic.parent)) == str(sync.resolve())
    target = sync if where == "the folder" else sync / "Aangan backup"
    assert server.backup(str(clinic), [str(target)]) == []
    assert list(sync.iterdir()) == []
    assert "chosen for Sync" in capsys.readouterr().out


def test_refused_says_why_in_plain_words_and_lets_a_disk_through(tmp_path):
    assert extra_backup.refused(str(tmp_path / "E" / "Aangan")) == ""
    assert extra_backup.refused("") == ""
    assert extra_backup.refused(str(tmp_path / "OneDriveBackup")) == ""  # only the sync folder's own name counts
    assert "'Dropbox (SAMPLE)'" in extra_backup.refused(str(tmp_path / "Dropbox (SAMPLE)" / "x"))
    sync = tmp_path / "s"
    assert "chosen for Sync" in extra_backup.refused(str(sync / "a"), str(sync))
    assert extra_backup.refused(str(tmp_path / "s2"), str(sync)) == ""  # a neighbour of the Sync folder is fine
