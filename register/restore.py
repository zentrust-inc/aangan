"""Owner recovery from a local SQLite copy or the encrypted clinic mirror."""
from contextlib import closing
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from . import accounts, db, documents, mirror, mirror_folder


def open_readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def copy_register(source, target):
    with closing(sqlite3.connect(target)) as copy:
        source.backup(copy)


def paper_rows(con):
    return con.execute("SELECT DISTINCT sha256,mime FROM document_pages").fetchall()


def checked_paper(sha, mime, data):
    if documents._kind(data)[0] != mime or hashlib.sha256(data).hexdigest() != sha:
        raise ValueError("A paper copy is damaged. Choose another backup.")
    return data


def local_copy(path, staged):
    if not path.is_absolute() or not path.is_file():
        raise ValueError("Enter the full path to a register backup file on this PC.")
    with closing(open_readonly(path)) as source:
        copy_register(source, staged)
    return lambda sha, mime: Path(documents.page_path(path.parent / "documents", sha, mime)).read_bytes()


def cloud_copy(drive, key, staged, *, isolated_root=None):
    root = drive.find_folder(mirror.ROOT_NAME) if isolated_root is None else isolated_root
    if not root:
        raise ValueError("The selected storage has no Aangan backup folder.")
    index_id = next((fid for fid, name in drive.list(root) if name == "index.aan"), None)
    if not index_id:
        raise ValueError("The selected storage has no finished cloud copy.")
    try:
        index = json.loads(gzip.decompress(mirror.unseal(key, drive.get(index_id), "index")))
    except ValueError:
        raise ValueError("This recovery key could not open the cloud copy.") from None
    recovery = index.get("recovery")
    if not recovery:
        raise ValueError("Open Aangan on the clinic PC and Sync once to make a complete cloud backup for recovery.")
    staged.write_bytes(gzip.decompress(mirror.unseal(key, drive.get(recovery["db"]), "register.db")))

    def read(sha, mime):
        oid = mirror.object_id(key, "page:" + sha)
        fid = recovery["papers"].get(oid)
        if not fid:
            raise ValueError("The cloud copy is missing a paper. Choose another backup.")
        return mirror.unseal(key, drive.get(fid), oid)

    manifest = {"folders": {**recovery["folders"], "root": root, "index": index_id,
                             "db": recovery["db"]}, "files": recovery["papers"]}
    return read, manifest, index["made_at"]


def apply(con, db_path, docs_dir, actor, request, drive=None, *, isolated_root=None):
    data_dir = Path(db_path).resolve().parent
    source = request.get("source")
    with TemporaryDirectory(prefix="restore-", dir=data_dir) as temp:
        staged = Path(temp) / "register.db"
        if source == "cloud":
            key = mirror.key_from_recovery(str(request.get("key") or ""))
            if len(key) != 32:
                raise ValueError("Enter the 13 groups from the printed recovery key.")
            current = mirror.load_key(data_dir, make=False)
            if current and current != key:
                raise ValueError("This PC already has a different clinic key. Use a fresh install to restore this copy.")
            read, manifest, synced_at = cloud_copy(drive, key, staged, isolated_root=isolated_root)
        elif source == "local":
            read = local_copy(Path(str(request.get("path") or "")), staged)
        else:
            raise ValueError("Choose a local backup or the encrypted cloud copy.")

        with closing(open_readonly(staged)) as check:
            tables = {row[0] for row in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"patients", "encounters", "entries", "meta", "documents", "document_pages"} <= tables:
                raise ValueError("This file is not an Aangan register backup.")
            if check.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("This register copy is damaged. Choose another backup.")

        with closing(db.connect(staged)) as recovered:
            if not recovered.execute("SELECT 1 FROM clinic_users WHERE role='owner' AND disabled=0").fetchone():
                raise ValueError("This backup has no active owner account.")
            for sha, mime in paper_rows(recovered):
                if not re.fullmatch(r"[0-9a-f]{64}", sha or "") or not any(mime == item[1] for item in documents.SIGNATURES):
                    raise ValueError("The backup contains a paper with an invalid file reference.")
                contents = checked_paper(sha, mime, read(sha, mime))
                destination = Path(documents.page_path(temp, sha, mime))
                destination.parent.mkdir(exist_ok=True)
                destination.write_bytes(contents)
            snapshot = data_dir / ("register.db.before-restore-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
            copy_register(con, snapshot)
            # Paper files are content-addressed. Keep both the recovered and the original register's papers.
            for sha, mime in paper_rows(recovered):
                destination = Path(documents.page_path(docs_dir, sha, mime))
                if destination.exists():
                    checked_paper(sha, mime, destination.read_bytes())
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(documents.page_path(temp, sha, mime), destination)
            with recovered:
                recovered.execute("DELETE FROM clinic_sessions")
                accounts.audit(recovered, {"id": None, "display_name": actor["display_name"]},
                               "backup.restored", source, snapshot.name)
                if source == "cloud":
                    suffix = mirror._suffix(drive)
                    recovered.execute("INSERT OR REPLACE INTO meta(k,v) VALUES (?,?)",
                                      ("mirror_synced_at" + suffix, synced_at))
                    if isolated_root is None:
                        recovered.execute("INSERT OR REPLACE INTO meta(k,v) VALUES (?,?)",
                                          (mirror_folder.SETTING, str(drive.root) if suffix else ""))
            if source == "cloud" and isolated_root is None:
                mirror.save_key(data_dir, key)
                mirror._save_manifest(data_dir, manifest, drive)
            recovered.backup(con)
    return snapshot.name


def last_local(data_dir):
    paths = Path(data_dir, "backups").glob("register-????-??-??.db")
    modified = max((p.stat().st_mtime for p in paths), default=None)
    return dt.datetime.fromtimestamp(modified).isoformat(timespec="seconds") if modified else None
