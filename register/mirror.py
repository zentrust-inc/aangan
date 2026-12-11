"""The locked mirror in Google Drive: a copy of the register for the phone and notebook app, and the off-site backup.

The register stays on the clinic PC; that copy is the master. When the doctor clicks "Sync", Aangan sends to a
folder "Aangan mirror" in the clinic's Google Drive:
  * index.aan        every patient's page (text and numbers), for the app to search and show;
  * register.db.aan  the whole register, as the off-site backup;
  * files/<id>.aan   each page of each paper, once; the app fetches one only when it is opened.
Every file is locked (AES-256-GCM) with the clinic key before it leaves the PC. The key is made on the PC, is kept
only there (clinic-key.json in the register folder) and on the phones the doctor enrols, and is printed once as a
recovery key. Google stores the files but cannot read them; file names are random and say nothing.
Aangan asks Google only for "drive.file": it can see the files it made, never the rest of the Drive.
"""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import clinic

KEY_FILE = "clinic-key.json"
CLIENT_FILE = "google-client.json"
TOKEN_FILE = "google-token.json"
MANIFEST_FILE = "mirror-manifest.json"
MAGIC = b"AAN1"
SCOPE = "https://www.googleapis.com/auth/drive.file"
ROOT_NAME = "Aangan mirror"
FOLDER = "application/vnd.google-apps.folder"


# ---------------------------------------------------------------- the clinic key
def load_key(data_dir: str, make: bool = True) -> bytes | None:
    path = os.path.join(data_dir, KEY_FILE)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return base64.b64decode(json.load(f)["key"])
    if not make:
        return None
    key = secrets.token_bytes(32)
    save_key(data_dir, key)
    return key


def save_key(data_dir, key):
    path = os.path.join(data_dir, KEY_FILE)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"key": base64.b64encode(key).decode(), "made": dt.datetime.now().isoformat(timespec="seconds"),
                   "note": "The clinic key of Aangan. Never copy this file to Google Drive, e-mail or any AI."}, f)
    os.replace(tmp, path)


def recovery_text(key: bytes) -> str:
    """The key as 13 groups of 4 letters and digits, to print and keep at home."""
    s = base64.b32encode(key).decode().rstrip("=")
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4))


def enrol_text(key: bytes) -> str:
    """What the enrol QR code carries: the clinic key, for the app to keep (locked with the phone's PIN)."""
    return "aangan:1:" + base64.urlsafe_b64encode(key).decode().rstrip("=")


def enrol_qr_svg(key: bytes) -> str:
    from .snap import qr_svg

    return qr_svg(enrol_text(key))


def key_from_recovery(text: str) -> bytes:
    s = "".join(text.split()).upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def seal(key: bytes, data: bytes, label: str) -> bytes:
    """AES-256-GCM: MAGIC + 12-byte nonce + ciphertext + 16-byte tag. `label` is bound in, so a file cannot be
    passed off as another (the app checks it the same way with WebCrypto)."""
    from Cryptodome.Cipher import AES

    nonce = secrets.token_bytes(12)
    c = AES.new(key, AES.MODE_GCM, nonce=nonce)
    c.update(label.encode())
    ct, tag = c.encrypt_and_digest(data)
    return MAGIC + nonce + ct + tag


def unseal(key: bytes, blob: bytes, label: str) -> bytes:
    from Cryptodome.Cipher import AES

    if blob[:4] != MAGIC:
        raise ValueError("not an Aangan file")
    c = AES.new(key, AES.MODE_GCM, nonce=blob[4:16])
    c.update(label.encode())
    return c.decrypt_and_verify(blob[16:-16], blob[-16:])


def object_id(key: bytes, what: str) -> str:
    """A name for a file in Drive that says nothing about what it is."""
    return hmac.new(key, what.encode(), hashlib.sha256).hexdigest()[:32]


# ---------------------------------------------------------------- Google Drive
class DriveError(Exception):
    pass


class Drive:
    """The few Google Drive calls Aangan needs, with the clinic PC's own sign-in (the "Desktop app" client)."""

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.client = self._read(CLIENT_FILE)
        self.token = self._read(TOKEN_FILE) or {}

    def _read(self, name):
        p = os.path.join(self.data_dir, name)
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("installed") or d.get("web") or d if name == CLIENT_FILE else d

    def _save_token(self):
        p = os.path.join(self.data_dir, TOKEN_FILE)
        with open(p + ".part", "w", encoding="utf-8") as f:
            json.dump(self.token, f)
        os.replace(p + ".part", p)

    @property
    def has_client(self) -> bool:
        return bool(self.client and self.client.get("client_id"))

    @property
    def connected(self) -> bool:
        return bool(self.token.get("refresh_token"))

    # sign-in (the browser on the clinic PC comes back to Aangan's own address)
    def auth_url(self, redirect_uri: str, state: str, verifier: str) -> str:
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        q = {"client_id": self.client["client_id"], "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPE,
             "access_type": "offline", "prompt": "consent", "state": state, "code_challenge": challenge,
             "code_challenge_method": "S256"}
        from . import clinic

        if clinic.GOOGLE_ACCOUNT:  # fills in the clinic's own account on Google's sign-in page
            q["login_hint"] = clinic.GOOGLE_ACCOUNT
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(q)

    def _token_call(self, fields: dict) -> dict:
        body = urllib.parse.urlencode({"client_id": self.client["client_id"],
                                       "client_secret": self.client.get("client_secret", ""), **fields}).encode()
        req = urllib.request.Request(self.client.get("token_uri") or "https://oauth2.googleapis.com/token", body,
                                     {"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise DriveError(f"Google sign-in failed: {e.read()[:200]!r}") from None

    def exchange(self, code: str, redirect_uri: str, verifier: str) -> None:
        t = self._token_call({"code": code, "redirect_uri": redirect_uri, "grant_type": "authorization_code",
                              "code_verifier": verifier})
        t["expires_at"] = time.time() + int(t.get("expires_in", 3600)) - 60
        self.token = t
        self._save_token()

    def access_token(self) -> str:
        if not self.connected:
            raise DriveError("Google Drive is not connected yet")
        if time.time() >= self.token.get("expires_at", 0):
            t = self._token_call({"refresh_token": self.token["refresh_token"], "grant_type": "refresh_token"})
            self.token.update(access_token=t["access_token"], expires_at=time.time() + int(t.get("expires_in", 3600)) - 60)
            self._save_token()
        return self.token["access_token"]

    def _call(self, method: str, url: str, data: bytes | None = None, ctype: str | None = None, headers: dict | None = None,
              raw: bool = False):
        h = {"Authorization": "Bearer " + self.access_token(), **(headers or {})}
        if ctype:
            h["Content-Type"] = ctype
        for attempt in range(4):
            req = urllib.request.Request(url, data, h, method=method)
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    body = r.read()
                    return (r, body) if raw else (json.loads(body) if body else {})
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(2 ** attempt * 2)
                    continue
                raise DriveError(f"Google Drive said {e.code}: {e.read()[:200]!r}") from None
            except OSError as e:
                if attempt < 3:
                    time.sleep(2 ** attempt * 2)
                    continue
                raise DriveError(f"no connection to Google Drive: {e}") from None

    def find_folder(self, name: str, parent: str | None = None) -> str | None:
        q = f"name='{name}' and mimeType='{FOLDER}' and trashed=false" + (f" and '{parent}' in parents" if parent else "")
        r = self._call("GET", "https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode({"q": q, "fields": "files(id)"}))
        if r.get("files"):
            return r["files"][0]["id"]
    def folder(self, name: str, parent: str | None = None) -> str:
        found = self.find_folder(name, parent)
        if found:
            return found
        return self.create_folder(name, parent)

    def create_folder(self, name: str, parent: str | None = None) -> str:
        meta = {"name": name, "mimeType": FOLDER, **({"parents": [parent]} if parent else {})}
        return self._call("POST", "https://www.googleapis.com/drive/v3/files?fields=id", json.dumps(meta).encode(),
                          "application/json")["id"]

    def put(self, name: str, data: bytes, parent: str, file_id: str | None = None) -> str:
        """Create or replace a file. Big files go up in pieces."""
        meta = {} if file_id else {"name": name, "parents": [parent]}
        base = "https://www.googleapis.com/upload/drive/v3/files"
        url = (f"{base}/{file_id}" if file_id else base) + "?uploadType=resumable&fields=id"
        r, _ = self._call("PATCH" if file_id else "POST", url, json.dumps(meta).encode(), "application/json; charset=UTF-8",
                          {"X-Upload-Content-Type": "application/octet-stream", "X-Upload-Content-Length": str(len(data))},
                          raw=True)
        session = r.headers["Location"]
        chunk = 8 * 1024 * 1024
        pos, result = 0, None
        while True:
            piece = data[pos:pos + chunk]
            end = pos + len(piece) - 1
            hdr = {"Content-Range": f"bytes {pos}-{end}/{len(data)}" if piece else f"bytes */{len(data)}"}
            req = urllib.request.Request(session, piece, {**hdr, "Content-Type": "application/octet-stream"}, method="PUT")
            try:
                with urllib.request.urlopen(req, timeout=300) as resp:
                    result = json.loads(resp.read() or b"{}")
                    break
            except urllib.error.HTTPError as e:
                if e.code == 308:  # piece received, send the next one
                    pos = end + 1
                    continue
                raise DriveError(f"upload of {name} failed: {e.code}") from None
        return result["id"]

    def list(self, parent: str) -> list[tuple[str, str]]:
        """(id, name) of the files in a folder: the phones' notes in the outbox."""
        out, page = [], None
        while True:
            q = {"q": f"'{parent}' in parents and trashed=false", "fields": "nextPageToken,files(id,name)", "pageSize": 1000}
            if page:
                q["pageToken"] = page
            r = self._call("GET", "https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode(q))
            out += [(f["id"], f["name"]) for f in r.get("files", [])]
            page = r.get("nextPageToken")
            if not page:
                return out

    def get(self, file_id: str) -> bytes:
        _, body = self._call("GET", f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media", raw=True)
        return body

    def delete(self, file_id: str, *, strict=False) -> None:
        try:
            self._call("DELETE", f"https://www.googleapis.com/drive/v3/files/{file_id}")
        except DriveError:
            if strict:
                raise
            # Phone notes are listed as applied, so a failed deletion can be retried.

    def exists(self, file_id: str) -> bool:
        try:
            r = self._call("GET", f"https://www.googleapis.com/drive/v3/files/{file_id}?fields=id,trashed")
            return not r.get("trashed")
        except DriveError:
            return False


# ---------------------------------------------------------------- the sync
class Status:
    def __init__(self):
        self.lock = threading.Lock()
        self.state, self.done, self.total, self.message, self.error = "idle", 0, 0, "", ""

    def set(self, **kw):
        with self.lock:
            for k, v in kw.items():
                setattr(self, k, v)

    def as_dict(self):
        with self.lock:
            return {"state": self.state, "done": self.done, "total": self.total, "message": self.message, "error": self.error}


STATUS = Status()


def _manifest(data_dir: str) -> dict:
    p = os.path.join(data_dir, MANIFEST_FILE)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"files": {}, "folders": {}}


def _save_manifest(data_dir: str, m: dict) -> None:
    p = os.path.join(data_dir, MANIFEST_FILE)
    with open(p + ".part", "w", encoding="utf-8") as f:
        json.dump(m, f)
    os.replace(p + ".part", p)


def last_synced(con: sqlite3.Connection) -> str | None:
    r = con.execute("SELECT v FROM meta WHERE k='mirror_synced_at'").fetchone()
    return r[0] if r else None


def _taken(con: sqlite3.Connection) -> list[str]:
    try:
        from . import outbox
        return outbox.taken_ids(con)
    except sqlite3.OperationalError:  # a register from before the outbox
        return []


def outbox_folder(data_dir: str) -> str | None:
    return _manifest(data_dir)["folders"].get("outbox")


def _read_paper(path):
    with open(path, "rb") as paper:
        return paper.read()



def _carry_clinic_views(previous: dict, pages: dict, refs: dict) -> str | None:
    """Retain materials already in this clinic's sealed copy when updating the desktop."""
    old_by_key = {page["patient"]["key"]: (pid, page) for pid, page in previous.get("patients", {}).items()}
    old_refs = previous.get("files", {})
    has_legacy_photos = False
    for page in pages.values():
        old = old_by_key.get(page["patient"]["key"])
        if old is None:
            continue
        old_id, old_page = old
        if old_page.get("criteria") and not page.get("criteria"):
            page["criteria"] = old_page["criteria"]
            page["criteria_dates"] = old_page.get("criteria_dates", old_page.get("dates", []))
        if not page.get("photos"):
            photos = [photo for photo in old_page.get("photos", []) if f"photo:{photo}" in old_refs]
            if photos:
                page["photos"] = photos
                page["thumbnail_patient_id"] = old_page.get("thumbnail_patient_id", old_id)
                has_legacy_photos = True
                for photo in photos:
                    refs.setdefault(f"photo:{photo}", old_refs[f"photo:{photo}"])
        if not page.get("docs"):
            papers = [paper for paper in old_page.get("docs", []) if f"doc:{paper['id']}" in old_refs]
            if papers:
                page["docs"] = papers
                for paper in papers:
                    ref = f"doc:{paper['id']}"
                    refs.setdefault(ref, old_refs[ref])
    return previous.get("thumbs_digest") if has_legacy_photos else None


def sync(db_path: str, drive, patient_fn, files_fn, status: Status = STATUS, search_fn=None,
         api_fn=None, take_in_fn=None, *, isolated_root=None, key=None) -> dict:
    """patient_fn(con, pid) -> the patient page's data; files_fn(con, pid, data) -> [(ref, identity, loader)], where
    ref is how the page names the file ("page:12"), identity changes when the file changes, loader() -> bytes.
    search_fn(con) -> {pid: [[field, display, weight, raw, skel], ...]}: the desktop's search lines for the app.
    api_fn(con) -> {"/api/forms": ..., ...}: the PC's own answers to the screens' read requests, so the app's copy of
    the same screens gets the same answers.
    take_in_fn(drive, outbox_folder) -> {"applied", "held"}: first, the changes saved on phones (outbox.py).
    An isolated run uses a caller-created root and memory-only key, with a new manifest for each copy."""
    data_dir = os.path.dirname(os.path.abspath(db_path))
    isolated = isolated_root is not None
    if isolated:
        if not isolated_root or not isinstance(key, bytes) or len(key) != 32 or take_in_fn is not None:
            raise ValueError("An isolated copy requires its own root and recovery key.")
    elif key is not None:
        raise ValueError("A supplied key requires an isolated root.")
    else:
        key = load_key(data_dir)
    status.set(state="running", done=0, total=0, message="Starting", error="")
    con = sqlite3.connect(db_path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    m = {"folders": {"root": isolated_root}, "files": {}} if isolated else _manifest(data_dir)

    def remember():
        if not isolated:
            _save_manifest(data_dir, m)

    try:
        root = m["folders"].get("root")
        if not root or not drive.exists(root):
            if isolated:
                raise DriveError("The isolated copy folder is missing.")
            root = drive.folder(ROOT_NAME)
            m["folders"] = {"root": root}
            m["files"] = {}  # a new folder: everything goes up again
        if "files" not in m["folders"]:
            m["folders"]["files"] = drive.folder("files", root)
        files_dir = m["folders"]["files"]
        if "outbox" not in m["folders"]:
            m["folders"]["outbox"] = drive.folder("outbox", root)
        remember()
        previous = {}
        old_index = m["folders"].get("index")
        if old_index and (m.get("legacy_clinic_views") is not False or m["folders"].get("thumbs_digest")):
            status.set(message="Reading the earlier locked clinic copy")
            previous = json.loads(gzip.decompress(unseal(key, drive.get(old_index), "index")))

        # 0. what was saved on phones since the last sync, so it goes into the backup and the new index
        took = {"applied": 0, "held": 0}
        if take_in_fn:
            status.set(message="Taking in changes from the phone")
            took = take_in_fn(drive, m["folders"]["outbox"])

        # 1. the whole register, as the off-site backup
        status.set(message="Locking the register (backup)")
        snap = os.path.join(data_dir, "backups", "mirror-snapshot.db.part")
        os.makedirs(os.path.dirname(snap), exist_ok=True)
        dst = sqlite3.connect(snap)
        with dst:
            con.backup(dst)
        papers = dst.execute("SELECT DISTINCT sha256,mime FROM document_pages").fetchall()
        dst.close()
        with open(snap, "rb") as f:
            blob = seal(key, gzip.compress(f.read(), 6), "register.db")
        os.remove(snap)
        status.set(message="Sending the register (backup)")
        old_db = m["folders"].get("db")
        new_db = drive.put("register.db.aan", blob, root)

        # 2. every patient's page, and the papers they name
        pids = [r[0] for r in con.execute("SELECT id FROM patients ORDER BY id")]
        pages, todo = {}, []
        status.set(message="Reading the patients", total=len(pids))
        for i, pid in enumerate(pids, 1):
            d = patient_fn(con, pid)
            if d:
                pages[str(pid)] = d
                todo += files_fn(con, pid, d)
            if i % 100 == 0:
                status.set(done=i)
        from . import documents

        # A complete recovery includes papers the patient screen no longer shows.
        for sha, mime in papers:
            path = documents.page_path(os.path.join(data_dir, "documents"), sha, mime)
            todo.append((f"backup:{sha}", f"page:{sha}", lambda p=path: _read_paper(p)))
        refs: dict[str, str] = {}
        sent = 0
        new = [(ref, ident, load) for ref, ident, load in todo if object_id(key, ident) not in m["files"]]
        for ref, ident, _ in todo:
            oid = object_id(key, ident)
            if oid in m["files"]:
                refs[ref] = m["files"][oid]
        status.set(message="Sending new papers", done=0, total=len(new))
        for i, (ref, ident, load) in enumerate(new, 1):
            oid = object_id(key, ident)
            if oid in m["files"]:
                refs[ref] = m["files"][oid]
                continue
            try:
                data = load()
            except OSError:
                continue  # a file that went missing is simply not sent
            if data is None:
                continue
            m["files"][oid] = refs[ref] = drive.put(oid + ".aan", seal(key, data, oid), files_dir)
            sent += 1
            status.set(done=i)
            if i % 25 == 0:
                remember()
        remember()

        missing = [sha for sha, _ in papers if f"backup:{sha}" not in refs]
        if missing:
            drive.delete(new_db)
            raise DriveError("Some paper files are missing from this PC. The last complete cloud copy was kept.")
        recovery = {"db": new_db, "folders": {k: m["folders"][k] for k in ("outbox", "files")},
                    "papers": {object_id(key, "page:" + sha): refs.pop(f"backup:{sha}") for sha, _ in papers}}

        thumbnail_digest = _carry_clinic_views(previous, pages, refs)
        # 3. the index the app reads: every page, where each paper is, and the desktop's search lines
        status.set(message="Sending the index")
        now = dt.datetime.now().isoformat(timespec="seconds")
        index = {"version": 3, "made_at": now, "recovery": recovery, "patients": pages, "files": refs,
                 "search": search_fn(con) if search_fn else {},
                 "api": api_fn(con) if api_fn else {}, "outbox": m["folders"]["outbox"], "taken_in": _taken(con)}
        if thumbnail_digest:
            index["thumbs_digest"] = thumbnail_digest
        heading = clinic.CRITERIA_HEADING or previous.get("criteria_heading")
        if isinstance(heading, str) and heading.strip() and any(page.get("criteria") for page in pages.values()):
            index["criteria_heading"] = heading.strip()[:100]
        blob = seal(key, gzip.compress(json.dumps(index, ensure_ascii=False, default=str).encode(), 6), "index")
        m["folders"]["index"] = drive.put("index.aan", blob, root, m["folders"].get("index"))
        m["legacy_clinic_views"] = any(page.get("criteria") or page.get("photos") or page.get("docs") for page in pages.values())
        m["folders"]["db"] = new_db
        remember()
        if old_db:
            drive.delete(old_db)
        con.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('mirror_synced_at', ?)", (now,))
        con.commit()
        phone = ""
        if took["applied"] or took["held"]:
            phone = f" Took in {took['applied']} change{'s' * (took['applied'] != 1)} from the phone" + (
                f"; {took['held']} wait{'s' * (took['held'] == 1)} in Review." if took["held"] else ".")
        status.set(state="done", message=f"Synced at {now[11:16]}.{phone} You can shut down now.", done=len(new), total=len(new))
        return {"patients": len(pages), "files_sent": sent, "synced_at": now, "phone": took}
    except Exception as e:  # shown on the Sync page; the next Sync carries on where this one stopped
        remember()
        status.set(state="error", error=str(e), message="Sync stopped. Nothing is lost: click Sync again to carry on.")
        return {"error": str(e)}
    finally:
        con.close()
