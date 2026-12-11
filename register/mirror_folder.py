"""A mirror transport for a folder the clinic owns, such as a desktop cloud-sync folder."""
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

SETTING = "mirror_folder"


def selected(con):
    row = con.execute("SELECT v FROM meta WHERE k=?", (SETTING,)).fetchone()
    return row[0] if row else ""


def select(con, path, data_dir):
    if not isinstance(path, str):
        raise ValueError("Choose a folder on this PC.")
    path = path.strip()
    if path:
        p, data = Path(path).expanduser(), Path(data_dir).resolve()
        if not p.is_absolute() or not p.is_dir():
            raise ValueError("Choose an existing folder with its full path.")
        p = p.resolve()
        if p.is_relative_to(data) or data.is_relative_to(p):
            raise ValueError("Choose a cloud folder separate from the clinic register folder.")
        path = str(p)
    with con:
        con.execute("INSERT OR REPLACE INTO meta(k,v) VALUES (?,?)", (SETTING, path))
    return path


class Folder:
    unique_backup_names = True

    def __init__(self, path):
        self.root = Path(path).resolve()
        self.connected = self.root.is_dir()
        self.manifest_suffix = hashlib.sha256(os.fsencode(self.root)).hexdigest()[:24]

    def _path(self, ref):
        p = self.root / ref
        if not p.resolve().is_relative_to(self.root):
            raise ValueError("That file is outside the chosen folder.")
        return p

    def exists(self, ref):
        return self._path(ref).exists()

    def find_folder(self, name, parent=None):
        ref = f"{parent}/{name}" if parent else name
        return ref if self._path(ref).is_dir() else None

    def folder(self, name, parent=None):
        ref = f"{parent}/{name}" if parent else name
        self._path(ref).mkdir(exist_ok=True)
        return ref

    def create_folder(self, name, parent=None):
        ref = f"{parent}/{name}" if parent else name
        self._path(ref).mkdir()
        return ref

    def put(self, name, data, parent, file_id=None):
        ref = f"{parent}/{name}"
        p = self._path(ref)
        with NamedTemporaryFile(dir=p.parent, prefix=".aangan-", delete=False) as temp:
            tmp = Path(temp.name)
            try:
                temp.write(data)
                temp.close()
                os.replace(tmp, p)
            finally:
                tmp.unlink(missing_ok=True)
        return ref

    def list(self, parent):
        return [(f"{parent}/{p.name}", p.name) for p in self._path(parent).iterdir() if p.is_file()]

    def get(self, ref):
        return self._path(ref).read_bytes()

    def delete(self, ref, *, strict=False):
        self._path(ref).unlink(missing_ok=not strict)
