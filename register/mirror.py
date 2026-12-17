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
from contextlib import closing
import datetime as dt
import gzip
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
from tempfile import TemporaryDirectory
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


def enrol_qr_svg(key: bytes, grant: str | None = None, drive_pass: str | None = None) -> str:
    from .snap import qr_svg

    return qr_svg(device_code(key, grant, drive_pass), small=True)


def device_code(key: bytes, grant: str | None = None, drive_pass: str | None = None) -> str:
    """What a phone scans once. "aangan:1:<key>" (the clinic key), "aangan:2:<key>:<grant>" (and a clinic account),
    "aangan:3:<key>:<grant or nothing>:<pass>" (and the pass to the clinic's own Google Drive copy)."""
    code = enrol_text(key)
    if drive_pass:
        return "aangan:3:" + code[9:] + ":" + (grant or "") + ":" + drive_pass
    return "aangan:2:" + code[9:] + ":" + grant if grant else code


GOOGLE_CLIENT_TAIL = ".apps.googleusercontent.com"


def drive_pass(data_dir: str) -> str | None:
    """The pass to the clinic's own Google Drive copy, for the phones the doctor adds: the clinic's own Desktop sign-in
    (client ID and secret from google-client.json) and the lasting Drive access the clinic PC got when it connected.
    It reaches only the files Aangan made (drive.file). With it a phone fetches the locked copy and sends its locked
    notes without a Google sign-in of its own. None when this PC has no Google Drive connection."""
    d = Drive(data_dir)
    if not (d.has_client and d.connected and d.client.get("client_secret")):
        return None
    client_id = d.client["client_id"]
    if client_id.endswith(GOOGLE_CLIENT_TAIL):
        client_id = client_id[: -len(GOOGLE_CLIENT_TAIL)]
    text = "\n".join((client_id, d.client["client_secret"], d.token["refresh_token"]))
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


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


def _https(req):
    """Sync talks only to Google over HTTPS: refuse any other address (file:, http:) before opening it."""
    if not req.full_url.lower().startswith("https://"):
        raise DriveError("Sync can only reach Google Drive over HTTPS.")
    return req


RESTORE_FIRST = ("This installation has no clinic key. Restore the existing clinic first. "
                 "Sync is disabled to protect your cloud backup.")
WRONG_KEY = ("This PC's clinic key does not open the existing cloud copy. Restore the existing clinic first. "
             "Sync is disabled to protect your cloud backup.")


def needs_restore(data_dir: str, drive) -> str | None:
    """Restore before Sync (D0a). A fresh install has no clinic key and no Sync history. If the clinic's cloud folder
    already exists, a Sync here would make a new key and write into that folder, and the printed recovery key could
    no longer open the copy. So this answers the refusal, before anything could make a key. None: safe to go on."""
    if load_key(data_dir, make=False) is not None or _manifest(data_dir, drive)["folders"].get("root"):
        return None
    return RESTORE_FIRST if drive.find_folder(ROOT_NAME) else None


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
            with urllib.request.urlopen(_https(req), timeout=30) as r:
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
                with urllib.request.urlopen(_https(req), timeout=120) as r:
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
        folders = r.get("files", [])
        if len(folders) > 1:
            raise DriveError(f"More than one {name} folder exists. The current cloud copy was kept.")
        return folders[0]["id"] if folders else None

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
                with urllib.request.urlopen(_https(req), timeout=300) as resp:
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


def _suffix(drive):
    value = getattr(drive, "manifest_suffix", "")
    return "-" + value if value else ""


def _manifest_path(data_dir, drive):
    return os.path.join(data_dir, MANIFEST_FILE.removesuffix(".json") + _suffix(drive) + ".json")


def _manifest(data_dir: str, drive=None) -> dict:
    p = _manifest_path(data_dir, drive)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"files": {}, "folders": {}}


def _save_manifest(data_dir: str, m: dict, drive=None) -> None:
    p = _manifest_path(data_dir, drive)
    with open(p + ".part", "w", encoding="utf-8") as f:
        json.dump(m, f)
    os.replace(p + ".part", p)


def last_synced(con: sqlite3.Connection, drive=None) -> str | None:
    r = con.execute("SELECT v FROM meta WHERE k=?", ("mirror_synced_at" + _suffix(drive),)).fetchone()
    return r[0] if r else None


def _taken(con: sqlite3.Connection) -> list[str]:
    try:
        from . import outbox
        return outbox.taken_ids(con)
    except sqlite3.OperationalError:  # a register from before the outbox
        return []


def outbox_folder(data_dir: str) -> str | None:
    return _manifest(data_dir)["folders"].get("outbox")


def thumbnail(data: bytes, size: int = 96) -> bytes | None:
    """A small square photo for the search list (a few KB)."""
    try:
        import io

        from PIL import Image, ImageOps

        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        im = ImageOps.fit(im, (size, size))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=70, optimize=True)
        return out.getvalue()
    except Exception:  # an unreadable photo simply has no thumbnail
        return None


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


def _named(files, name):
    matches = [file_id for file_id, filename in files if filename == name]
    if len(matches) > 1:
        raise DriveError(f"More than one {name} exists in this mirror. The current cloud copy was kept.")
    return matches[0] if matches else None


def _inventory(drive, manifest, key, isolated_root=None):
    root = isolated_root or manifest["folders"].get("root")
    if root and not drive.exists(root):
        raise DriveError("The existing mirror folder cannot be reached. No new folder was created.")
    if not root:
        root = drive.find_folder(ROOT_NAME)
    contents = drive.list(root) if root else []
    index_id = _named(contents, "index.aan")
    if manifest["folders"].get("index") and not index_id:
        raise DriveError("The existing mirror index cannot be reached. The current cloud copy was kept.")
    if index_id and not key:
        raise DriveError("This mirror already contains a copy. Use its clinic key before syncing.")
    try:
        previous = json.loads(gzip.decompress(unseal(key, drive.get(index_id), "index"))) if index_id else {}
    except ValueError:
        raise DriveError(WRONG_KEY) from None
    files = drive.find_folder("files", root) if root else None
    inventory = drive.list(files) if files else []
    return root, files, index_id, previous, contents, inventory


def _attachments(con, data_dir, patient_fn, files_fn):
    from . import documents

    pages, todo = {}, []
    for (pid,) in con.execute("SELECT id FROM patients ORDER BY id"):
        page = patient_fn(con, pid)
        if page:
            pages[str(pid)] = page
            todo.extend(files_fn(con, pid, page))
    papers = con.execute("SELECT DISTINCT sha256,mime FROM document_pages").fetchall()
    for sha, mime in papers:
        path = documents.page_path(os.path.join(data_dir, "documents"), sha, mime)
        todo.append((f"backup:{sha}", f"page:{sha}", lambda p=path: _read_paper(p)))
    return pages, todo, [sha for sha, _ in papers]


def _plan(drive, key, manifest, prior, contents, inventory, pages, todo, thumbnail_data=None, prior_paths=None):
    names = dict(inventory)
    by_name = {}
    for fid, name in inventory:
        by_name.setdefault(name, []).append(fid)
    pending, by_ref, reused, missing = {}, {}, {}, set()
    thumbnail_patients = {
        f"photo:{page['photos'][0]}": pid for pid, page in pages.items() if page.get("photos")
    } if thumbnail_data is not None else {}
    for ref, identity, load in todo:
        old_objects = []
        if key and identity.startswith(("photo:", "doc:")):
            old_objects.append(object_id(key, identity))
            if prior_paths and ref in prior_paths:
                kind, _ = identity.split(":", 1)
                _, size, timestamp = identity.rsplit(":", 2)
                old_objects.extend(object_id(key, f"{kind}:{path}:{size}:{timestamp}")
                                   for path in sorted(prior_paths[ref]))
        # Modern papers already have a verified content digest. Older callers may use a path in identity.
        local = None
        if identity.startswith("page:"):
            digest = identity.removeprefix("page:")
        else:
            try:
                local = load()
            except OSError:
                local = None
            if local is None:
                missing.add(ref)
                continue
            if ref in thumbnail_patients:
                small = thumbnail(local)
                if not small:
                    missing.add(ref)
                    continue
                thumbnail_data[thumbnail_patients[ref]] = base64.b64encode(small).decode("ascii")
            digest = hashlib.sha256(local).hexdigest()
            identity = "content:" + digest
        oid = object_id(key, identity) if key else identity
        by_ref[ref] = oid
        if oid in reused or oid in pending:
            continue
        fid = manifest["files"].get(oid)
        if fid in names:
            reused[oid] = fid
            continue

        # Earlier desktop versions recorded completed uploads by path, size and modification time.
        # Reuse that same authenticated object when the original source still has that identity.
        if old_objects:
            current_path_oid = old_objects[0]
            legacy_file = manifest["files"].get(current_path_oid)
            if names.get(legacy_file) == current_path_oid + ".aan":
                reused[oid] = legacy_file
                continue

        # An interrupted upload may have reached Drive before the manifest was saved. Older
        # indexes may also point to the same bytes under a path-based encrypted object name.
        candidates = [*by_name.get(oid + ".aan", [])]
        for old_object in old_objects:
            candidates.extend(by_name.get(old_object + ".aan", []))
        ancestor = prior.get("files", {}).get(ref)
        if not identity.startswith("page:") and isinstance(ancestor, str) and ancestor in names:
            candidates = [*candidates, ancestor]
        for candidate in dict.fromkeys(candidates):
            try:
                stored = unseal(key, drive.get(candidate), names[candidate].removesuffix(".aan"))
            except ValueError:
                continue
            if hashlib.sha256(stored).hexdigest() == digest:
                reused[oid] = candidate
                break
        if oid in reused:
            continue
        try:
            data = local if local is not None else load()
        except OSError:
            data = None
        if data is None or hashlib.sha256(data).hexdigest() != digest:
            missing.add(oid)
        else:
            pending[oid] = (digest, load)

    legacy_refs = {}
    thumbnail_digest = _carry_clinic_views(prior, pages, legacy_refs)
    patient_keys = {page["patient"]["key"] for page in pages.values()}
    for page in prior.get("patients", {}).values():
        if page["patient"]["key"] not in patient_keys:
            continue
        expected = [f"photo:{photo}" for photo in page.get("photos", [])]
        expected.extend(f"doc:{paper['id']}" for paper in page.get("docs", []))
        missing.update(ref for ref in expected if ref not in by_ref and ref not in legacy_refs)
    for ref, value in legacy_refs.items():
        fid = value if isinstance(value, str) else value.get("id")
        if ref not in by_ref and fid not in names:
            missing.add(ref)
    if thumbnail_digest and legacy_refs:
        thumb_id = _named(contents, prior.get("thumbs_file", "thumbs.aan"))
        if not thumb_id:
            missing.add("thumbs")
        else:
            try:
                data = gzip.decompress(unseal(key, drive.get(thumb_id), "thumbs"))
                if hashlib.sha256(data).hexdigest() != thumbnail_digest:
                    missing.add("thumbs")
            except (OSError, ValueError):
                missing.add("thumbs")
    stats = {"reuse": len(set(reused.values()) | {
                v if isinstance(v, str) else v.get("id") for ref, v in legacy_refs.items()
                if ref not in by_ref and ref not in missing}),
             "upload": len(pending), "missing": len(missing)}
    return stats, reused, pending, by_ref, legacy_refs, thumbnail_digest


def preview(db_path, drive, patient_fn, files_fn):
    from . import legacy_views
    data_dir = os.path.dirname(os.path.abspath(db_path))
    manifest = _manifest(data_dir, drive)
    refusal = needs_restore(data_dir, drive)
    if refusal:
        raise DriveError(refusal)
    key = load_key(data_dir, make=False)
    _, _, _, prior, contents, inventory = _inventory(drive, manifest, key)
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        con.execute("BEGIN")
        pages, todo, _ = _attachments(con, data_dir, patient_fn, files_fn)
        aliases = legacy_views.prior_paths(data_dir, con) if legacy_views.available(con) else None
        return _plan(drive, key, manifest, prior, contents, inventory, pages, todo, prior_paths=aliases)[0]


def _register_digest(snapshot, key):
    """Compare the durable data without the old sync time and short-lived sign-in sessions."""
    mac = hmac.new(key, b"register-digest-v1\n", hashlib.sha256)
    for line in snapshot.iterdump():
        if not line.startswith(("INSERT INTO \"clinic_sessions\" VALUES(", "INSERT INTO \"meta\" VALUES('mirror_synced_at")):
            mac.update(line.encode() + b"\n")
    return mac.hexdigest()


def _same_index(old, new):
    def stable(index):
        durable = {k: v for k, v in index.items() if k != "made_at"}
        if "recovery" in durable:
            durable["recovery"] = {k: v for k, v in durable["recovery"].items() if k != "db"}
        if "/api/status" in durable.get("api", {}):
            status = {k: v for k, v in durable["api"]["/api/status"].items() if not k.startswith("mirror_synced_at")}
            durable["api"] = {**durable["api"], "/api/status": status}
        return json.dumps(durable, sort_keys=True, default=str)
    return stable(old) == stable(new)


def sync(db_path: str, drive, patient_fn, files_fn, status: Status = STATUS, search_fn=None,
         api_fn=None, take_in_fn=None, *, isolated_root=None, key=None) -> dict:
    """Publish the new index only once its paper files and recoverable register are ready."""
    from . import legacy_views
    data_dir = os.path.dirname(os.path.abspath(db_path))
    isolated = isolated_root is not None
    if isolated:
        if not isolated_root or not isinstance(key, bytes) or len(key) != 32 or take_in_fn is not None:
            raise ValueError("An isolated copy requires its own root and recovery key.")
    elif key is not None:
        raise ValueError("A supplied key requires an isolated root.")
    status.set(state="running", done=0, total=0, message="Checking the existing cloud copy", error="")
    manifest = {"folders": {"root": isolated_root}, "files": {}} if isolated else _manifest(data_dir, drive)

    def remember():
        if not isolated:
            _save_manifest(data_dir, manifest, drive)

    new_backup = None
    publishing = False
    try:
        if not isolated:
            refusal = needs_restore(data_dir, drive)  # before anything below could make a key
            if refusal:
                raise DriveError(refusal)
        key = key if isolated else load_key(data_dir, make=False)
        root, files, index_id, prior, contents, inventory = _inventory(drive, manifest, key, isolated_root)
        if not key:
            key = load_key(data_dir)
        if not root:
            root = drive.folder(ROOT_NAME)
        folders = manifest["folders"]
        folders["root"] = root
        folders["files"] = files = files or drive.folder("files", root)
        folders["outbox"] = outbox = drive.find_folder("outbox", root) or drive.folder("outbox", root)
        remember()

        took = {"applied": 0, "held": 0}
        if take_in_fn:
            status.set(message="Taking in changes from the phone")
            took = take_in_fn(drive, outbox)

        with TemporaryDirectory(prefix="mirror-", dir=data_dir) as temp, closing(sqlite3.connect(db_path)) as con:
            snap = Path(temp, "register.db")
            with closing(sqlite3.connect(snap)) as snapshot:
                con.backup(snapshot)
                snapshot.row_factory = sqlite3.Row
                digest = _register_digest(snapshot, key)
                status.set(message="Checking papers and photos")
                pages, todo, papers = _attachments(snapshot, data_dir, patient_fn, files_fn)
                search = search_fn(snapshot) if search_fn else {}
                api = api_fn(snapshot) if api_fn else {}
                taken = _taken(snapshot)
                legacy = legacy_views.available(snapshot)
                aliases = legacy_views.prior_paths(data_dir, snapshot) if legacy else None
            thumbnails = {} if legacy else None
            stats, reused, pending, by_ref, refs, thumbs = _plan(
                drive, key, manifest, prior, contents, inventory, pages, todo,
                thumbnail_data=thumbnails, prior_paths=aliases,
            )
            thumbnail_bytes = json.dumps(thumbnails, sort_keys=True).encode() if thumbnails else None
            thumbnail_name = prior.get("thumbs_file")
            if thumbnail_bytes:
                thumbs = hashlib.sha256(thumbnail_bytes).hexdigest()
                thumbnail_name = "thumbs-" + object_id(key, "thumbs:" + thumbs) + ".aan"
            thumbnail_ready = not thumbnail_bytes or _named(contents, thumbnail_name) is not None
            if stats["missing"]:
                raise DriveError("Some files for this mirror are missing or changed. The last complete cloud copy was kept.")
            manifest["files"].update(reused)
            status.set(message="Sending new papers and photos", done=0, total=len(pending))
            for i, (oid, (sha, load)) in enumerate(pending.items(), 1):
                data = load()
                if data is None or hashlib.sha256(data).hexdigest() != sha:
                    raise DriveError("A local file changed during Sync. The last complete cloud copy was kept.")
                reused[oid] = manifest["files"][oid] = drive.put(oid + ".aan", seal(key, data, oid), files)
                status.set(done=i)
                if i % 25 == 0:
                    remember()
            refs.update({ref: reused[oid] for ref, oid in by_ref.items()})
            old_backup = prior.get("recovery", {}).get("db")
            now = dt.datetime.now().isoformat(timespec="seconds")
            recovery = {"db": old_backup, "folders": {"files": files, "outbox": outbox},
                        "papers": {object_id(key, "page:" + sha): refs.pop(f"backup:{sha}") for sha in papers}}
            index = {"version": 3, "made_at": now, "recovery": recovery, "patients": pages, "files": refs,
                     "search": search, "api": api, "outbox": outbox, "taken_in": taken, "register_digest": digest,
                     **({"transport": "folder"} if _suffix(drive) else {})}
            if thumbs:
                index["thumbs_digest"] = thumbs
                if thumbnail_name:
                    index["thumbs_file"] = thumbnail_name
            heading = clinic.CRITERIA_HEADING or prior.get("criteria_heading")
            if not heading and legacy:
                heading = "Criteria for Health Restoration"
            if isinstance(heading, str) and heading.strip() and any(page.get("criteria") for page in pages.values()):
                index["criteria_heading"] = heading.strip()[:100]
            if (not pending and old_backup and thumbnail_ready and _same_index(prior, index)
                    and drive.exists(old_backup)):
                folders["index"], folders["db"] = index_id, old_backup
                remember()
                status.set(state="done", message="The cloud copy is current. No files were uploaded.", done=0, total=0)
                return {"patients": len(pages), "files_sent": 0, "unchanged": True, "synced_at": prior["made_at"], "phone": took}

            status.set(message="Sending the register backup")
            backup_name = (f"register-{secrets.token_hex(8)}.db.aan" if getattr(drive, "unique_backup_names", False)
                           else "register.db.aan")
            new_backup = drive.put(backup_name, seal(key, gzip.compress(snap.read_bytes(), 6), "register.db"), root)
            recovery["db"] = new_backup
            if not thumbnail_ready:
                status.set(message="Publishing the encrypted thumbnails")
                drive.put(thumbnail_name, seal(key, gzip.compress(thumbnail_bytes, 6), "thumbs"), root)
            status.set(message="Publishing the complete copy")
            blob = seal(key, gzip.compress(json.dumps(index, ensure_ascii=False, default=str).encode(), 6), "index")
            # A provider may accept a write even when the response is lost. Keep both backups in that case.
            publishing = True
            folders["index"] = drive.put("index.aan", blob, root, index_id)
            older = folders.get("previous_db")
            folders["db"], folders["previous_db"] = new_backup, old_backup
            remember()
            if older and older not in (old_backup, new_backup):
                drive.delete(older)
            con.execute("INSERT OR REPLACE INTO meta(k,v) VALUES (?,?)", ("mirror_synced_at" + _suffix(drive), now))
            con.commit()
        phone = ""
        if took["applied"] or took["held"]:
            phone = f" Took in {took['applied']} change{'s' if took['applied'] != 1 else ''} from the phone."
            if took["held"]:
                phone += f" {took['held']} waiting in Review."
        status.set(state="done", message=f"Synced at {now[11:16]}.{phone} You can shut down now.",
                   done=len(pending), total=len(pending))
        return {"patients": len(pages), "files_sent": len(pending), "synced_at": now, "phone": took}
    except Exception as exc:
        if new_backup and not publishing:
            drive.delete(new_backup)
        remember()
        status.set(state="error", error=str(exc), message="Sync stopped. The previous cloud copy remains available.")
        return {"error": str(exc)}
