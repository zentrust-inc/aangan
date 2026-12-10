"""Offline application version and pre-update register snapshots."""
from pathlib import Path
from contextlib import closing
import os
import sqlite3
import tempfile

VERSION = "1.0.0"


def before_update(path):
    path = Path(path)
    if not path.is_file() or not path.stat().st_size:
        return None
    target = path.with_name(path.name + ".before-v" + VERSION)
    if target.exists():
        return target
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        if source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone():
            current = source.execute("SELECT v FROM meta WHERE k='app_version'").fetchone()
            if current and current[0] == VERSION:
                return None
        fd, tmp = tempfile.mkstemp(prefix=target.name + ".", dir=path.parent)
        os.close(fd)
        try:
            with closing(sqlite3.connect(tmp)) as destination:
                source.backup(destination)
            if not target.exists():
                os.replace(tmp, target)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return target
