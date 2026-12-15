import sqlite3
from pathlib import Path
from zipfile import ZipFile

import pytest

from register import db, server, version
from tools.windows_release import release


@pytest.mark.directive("39")
def test_legacy_database_is_copied_before_numbered_migration(tmp_path):
    path = tmp_path / "register.db"
    old = sqlite3.connect(path)
    old.executescript((Path(__file__).parent / "old_versions" / "pre-release.sql").read_text())
    old.close()
    httpd = server.start(str(path), port=0)
    httpd.server_close()
    previous = sqlite3.connect(tmp_path / f"register.db.before-v{version.VERSION}")
    current = db.connect(path)
    for table, expected in (("encounters", "sample"), ("dict_versions", "form"), ("clinic_audit", "2026-01-01")):
        assert previous.execute(f"SELECT * FROM {table}").fetchone()[1] == expected
        row = previous.execute(f"SELECT * FROM {table}").fetchone()
        assert tuple(current.execute(f"SELECT * FROM {table}").fetchone())[:len(row)] == row
    assert previous.execute("PRAGMA user_version").fetchone()[0] == 0
    assert current.execute("PRAGMA user_version").fetchone()[0] == 5
    previous.close()
    current.close()


def test_release_package_excludes_live_settings_and_records(tmp_path):
    archive = release(tmp_path, f"v{version.VERSION}")
    assert archive.with_suffix(".zip.sha256").is_file()
    with ZipFile(archive) as z:
        names = z.namelist()
        assert any(name.endswith("/Start Aangan.bat") for name in names)
        assert any(name.endswith("/Pilot drill.bat") for name in names)
        assert any(name.endswith("/tools/pilot_drill.py") for name in names)
        assert not any(name.endswith(("/config.ini", "/register.db", "/clinic-key.json")) for name in names)
