"""The extra backup folder (config.ini `backup_dir`): a second daily copy, meant for a USB disk kept at the clinic.

That copy is a plain register file plus the paper photos, not locked, so a clinic can restore from it without the
clinic key. For the same reason it must never sit inside a folder that a cloud app syncs: readable patient records
would leave the PC. The locked (encrypted) copy for the cloud goes through Sync (mirror.py, mirror_folder.py).

A folder is refused when it, or any folder above it, is a known cloud sync folder, or when it is the folder chosen
for Sync → Use folder, or inside it. Nothing is written to a refused folder."""
from __future__ import annotations

import fnmatch
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from . import mirror_folder

# The folders the usual desktop sync apps make. Matched by name, ignoring case, at any level of the path.
SYNC_ROOTS = ("OneDrive", "OneDrive - *", "Dropbox", "Dropbox (*)", "Google Drive", "My Drive", "iCloudDrive",
              "iCloud Drive")

_logged: set[tuple[str, str]] = set()


def _same_or_inside(path: str, folder: str) -> bool:
    p, f = (os.path.normcase(os.path.realpath(os.path.abspath(x))) for x in (path, folder))
    return p == f or p.startswith(f.rstrip(os.sep) + os.sep)


def _sync_root(path: str) -> str:
    """The name of the cloud sync folder that holds `path` (or is it), or ""."""
    for candidate in {os.path.abspath(path), os.path.realpath(os.path.abspath(path))}:
        head = candidate
        while True:
            head, name = os.path.split(head)
            if name and any(fnmatch.fnmatchcase(name.casefold(), root.casefold()) for root in SYNC_ROOTS):
                return name
            if not name:
                break
    return ""


def refused(path: str, sync_folder: str = "") -> str:
    """Why `path` is not used as the extra backup folder, in plain words; "" when it may be used."""
    if not path:
        return ""
    if sync_folder and _same_or_inside(path, sync_folder):
        return (f"Extra backup folder {path} not used: it is the folder chosen for Sync, or inside it, and the extra "
                "backup is an unlocked copy. The locked copy goes through Sync.")
    root = _sync_root(path)
    if root:
        return (f"Extra backup folder {path} not used: it is inside '{root}', a folder a cloud app syncs, and the "
                "extra backup is an unlocked copy. The locked copy goes through Sync.")
    return ""


def sync_folder_of(db_path: str) -> str:
    """The folder chosen for Sync → Use folder, read from the register itself ("" for Google Drive or none)."""
    try:
        uri = Path(os.path.abspath(db_path)).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as con:
            row = con.execute("SELECT v FROM meta WHERE k=?", (mirror_folder.SETTING,)).fetchone()
        return row[0] if row and row[0] else ""
    except sqlite3.Error:
        return ""


def log_once(reason: str, path: str) -> None:
    """Write the reason to the console and aangan.log once per run, not at every hourly backup."""
    if (path, reason) not in _logged:
        _logged.add((path, reason))
        print(reason)
