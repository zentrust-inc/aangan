"""Read the historical Excel photos, papers and calculated criteria without changing the register."""
import hashlib
import mimetypes
import sqlite3
from contextlib import closing
from pathlib import Path

from . import clinic, criteria, embedded_photos


def available(con):
    """Recognize the historical import tables without changing the register."""
    return ({"id", "patient_id", "path"} <= {r[1] for r in con.execute("PRAGMA table_info(photos)")}
            and {"id", "patient_id", "date", "path"} <= {r[1] for r in con.execute("PRAGMA table_info(docs)")})


def photo_at(path):
    source, sep, digest = path.rpartition("#")
    if sep:
        for data, extension in embedded_photos.images(source):
            # a fingerprint to find the same picture again, not a security check
            if hashlib.sha1(data, usedforsecurity=False).hexdigest() == digest:
                return data, "image/png" if extension == "png" else "image/jpeg"
        return None
    file = Path(path)
    if not file.is_file():
        return None
    return file.read_bytes(), mimetypes.guess_type(file)[0] or "image/jpeg"


def add_view(con, pid, page):
    page["criteria"] = criteria.table(page["labs"], page["dates"], page["patient"].get("sex"))
    page["criteria_heading"] = clinic.CRITERIA_HEADING or "Criteria for Health Restoration"
    page["photos"] = [r[0] for r in con.execute("SELECT id FROM photos WHERE patient_id=? ORDER BY id", (pid,))]
    page["docs"] = [
        {"id": r[0], "date": r[1], "name": Path(r[2]).name}
        for r in con.execute("SELECT id,date,path FROM docs WHERE patient_id=? ORDER BY date DESC", (pid,))
    ]
    return page


def search_photos(con, results):
    if not results:
        return results
    ids = [r["id"] for r in results]
    photos = dict(con.execute(
        f"SELECT patient_id,MIN(id) FROM photos WHERE patient_id IN ({','.join('?' for _ in ids)}) GROUP BY patient_id",
        ids,
    ))
    for r in results:
        if r["id"] in photos:
            r["photo"] = photos[r["id"]]
    return results


def _photo_only(path):
    image = photo_at(path)
    return image[0] if image else None


def media(con, page):
    for kind, table, records in (
        ("photo", "photos", page.get("photos", [])),
        ("doc", "docs", [doc["id"] for doc in page.get("docs", [])]),
    ):
        for ident in records:
            path = con.execute(f"SELECT path FROM {table} WHERE id=?", (ident,)).fetchone()[0]
            file = Path(path.rsplit("#", 1)[0] if kind == "photo" else path)
            try:
                st = file.stat()
                stamp = f"{st.st_size}:{int(st.st_mtime)}"
            except OSError:
                stamp = "missing"
            read = _photo_only if kind == "photo" else lambda filename: Path(filename).read_bytes()
            yield f"{kind}:{ident}", f"{kind}:{path}:{stamp}", lambda path=path, read=read: read(path)


def prior_paths(data_dir, con):
    """Match earlier paths by patient, record ID and filename across local register backups."""
    backups = sorted(Path(data_dir, "backups").rglob("register-*.db"), reverse=True)
    result = {}
    for kind, table in (("photo", "photos"), ("doc", "docs")):
        query = f"SELECT f.id,p.key,f.path FROM {table} f JOIN patients p ON p.id=f.patient_id"
        current = {(r[0], r[1]): r[2] for r in con.execute(query)}
        for backup in backups:
            try:
                with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as previous:
                    rows = previous.execute(query)
                    for ident, key, path in rows:
                        now = current.get((ident, key))
                        if now and path != now and Path(path).name.casefold() == Path(now).name.casefold():
                            result.setdefault(f"{kind}:{ident}", set()).add(path)
            except sqlite3.Error:
                continue
    return result
