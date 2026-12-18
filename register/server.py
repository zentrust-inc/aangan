"""Local web page. Listens on 127.0.0.1 only, so no other computer can reach it."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import sqlite3
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import CookieError, SimpleCookie

import datetime as dt
import glob
from html import escape
import secrets
import shutil

from . import abhilekh_checkin, abhilekh_return, abhilekh_share, accounts, bs, builder, hmis, layouts, plugins
from . import db as dbm
from . import dictionary as dic
from . import documents
from . import corrections
from . import entries
from . import extra_backup
from . import logs
from . import twofactor
from . import fhir
from . import formdefs
from . import mirror, mirror_folder
from . import outbox
from . import preferences
from . import remote_access
from . import reports
from . import restore
from . import saving
from . import clinic, legacy_views
from . import snap
from . import story
from . import version
from .search import search

STATIC = os.path.join(os.path.dirname(__file__), "static")
# Routes that read the register or the clinic's keys. Everything else under STATIC is the app's own files.
REGISTER_ROUTES = {"api", "page", "photo", "doc", "enrol", "recovery-key", "oauth2callback"}
mimetypes.add_type("application/manifest+json", ".webmanifest")  # so Edge and Chrome offer "Install Aangan"
mimetypes.add_type("image/x-icon", ".ico")

LAB_ORDER = ["weight", "height", "waist", "sbp", "dbp", "pulse", "glucose", "insulin", "hba1c", "tg", "hdl",
             "ldl", "total_cholesterol", "uric_acid", "creatinine", "urine_protein", "urine_creatinine",
             "alt", "ast", "ggt", "hscrp", "ft3", "ft4", "tsh", "glucose_pp", "ldl", "urine_albumin", "haemoglobin",
             "vitamin_d", "vitamin_b12", "spo2", "temperature", "resp_rate", "age"]
LAB_NAMES = {
    "weight": "Weight", "height": "Height", "waist": "Waist", "sbp": "Systolic BP", "dbp": "Diastolic BP",
    "pulse": "Pulse", "glucose": "Glucose (fasting)", "insulin": "Insulin", "hba1c": "HbA1c", "tg": "Triglycerides",
    "hdl": "HDL", "ldl": "LDL", "total_cholesterol": "Total cholesterol", "uric_acid": "Uric acid",
    "creatinine": "Creatinine", "urine_protein": "Urine protein", "urine_creatinine": "Spot urine creatinine",
    "alt": "ALT (SGPT)", "ast": "AST (SGOT)", "ggt": "GGT", "hscrp": "hsCRP", "ft3": "FT3", "ft4": "FT4",
    "tsh": "TSH", "age": "Age recorded", "sex": "Sex",
}
for _c in dic.concepts().values():  # everything else is named by the dictionary
    LAB_NAMES.setdefault(_c["id"], _c["name_en"])



# Sent with every answer (Annex 2.6 security testing, OWASP ZAP baseline). The page itself uses inline
# scripts, so 'unsafe-inline' stays until they move to files; everything else is limited to this PC.
SECURITY_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; "
     "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; frame-src 'self' blob:; "
     "worker-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
     "form-action 'none'; frame-ancestors 'none'"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Permissions-Policy", "camera=(self), microphone=(), geolocation=()"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Cross-Origin-Embedder-Policy", "require-corp"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
)

def _clinic_qr(clinic_id: str) -> str | None:
    """The clinic number as a QR code for the printed page (directive 2081, §18(6)). A scanner at the front desk types
    it into Search. Blank where the QR library is missing (the browser demo)."""
    try:
        from .snap import qr_svg
        return qr_svg(clinic_id)
    except Exception:
        return None


def patient(con: sqlite3.Connection, pid: int) -> dict | None:
    p = con.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    if not p:
        return None
    obs = con.execute("SELECT date, code, value_num, value_text, unit FROM observations WHERE patient_id=? ORDER BY date",
                      (pid,)).fetchall()
    dates = sorted({o["date"] for o in obs})
    table: dict[str, dict] = {}
    for o in obs:
        if o["code"] == "sex":
            continue
        row = table.setdefault(o["code"], {"code": o["code"], "name": LAB_NAMES.get(o["code"]) or dic.concepts().get(o["code"], {}).get("name_en") or o["code"],
                                           "unit": "", "values": {}})
        if o["unit"] and not row["unit"]:
            row["unit"] = o["unit"]
        if o["date"] in row["values"]:
            continue
        row["values"][o["date"]] = o["value_num"] if o["value_num"] is not None else o["value_text"]
    rows = sorted(table.values(), key=lambda r: (LAB_ORDER.index(r["code"]) if r["code"] in LAB_ORDER else 99, r["name"]))
    review = [dict(r) for r in con.execute(
        "SELECT kind, detail, patient_ids FROM review WHERE ','||patient_ids||',' LIKE ?", (f"%,{pid},%",))]
    reg = con.execute("SELECT clinic_id FROM registry WHERE key=?", (p["key"],)).fetchone()
    meds = entries.medicine_timeline(con, p["key"])
    page = {"patient": dict(p), "dates": dates, "labs": rows, "review": review,
            "clinic_id": reg["clinic_id"] if reg else None,
            "encounters": [e for e in entries.encounters_for(con, p["key"]) if e["form"] != "story"],
            "changes": entries.history_of_changes(con, p["key"]),
            "corrections": {str(k): v for k, v in corrections.for_patient(con, p["key"]).items()},
            "medicines": meds,
            "story": story.build(con, p["key"], meds),
            "documents": documents.for_patient(con, p["key"]),
            "shared_records": abhilekh_share.for_patient(con, p["key"]),
            "phone_held": outbox.held_for(con, p["key"])}
    return legacy_views.add_view(con, pid, page) if legacy_views.available(con) else page


def blank_patient(con: sqlite3.Connection) -> dict:
    """The page of a patient with nothing yet: the phone fills in a new patient's name until the PC takes it in."""
    none = "\x00none"
    meds = entries.medicine_timeline(con, none)
    return {"patient": {}, "dates": [], "labs": [], "review": [], "clinic_id": None, "encounters": [],
            "changes": entries.history_of_changes(con, none), "corrections": {}, "medicines": meds, "story": story.build(con, none, meds),
            "documents": [], "phone_held": []}


def mirror_files(con: sqlite3.Connection, pid: int, data: dict, docs_dir: str | None) -> list:
    """The papers a patient's page names, for the mirror: (ref, identity, loader)."""
    out = list(legacy_views.media(con, data)) if "photos" in data and legacy_views.available(con) else []

    def stamp(path):
        try:
            st = os.stat(path)
            return f"{st.st_size}:{int(st.st_mtime)}"
        except OSError:
            return "missing"

    for doc in data.get("documents") or []:
        for pg in doc.get("pages") or []:
            r = con.execute("SELECT sha256, mime FROM document_pages WHERE id=?", (pg["id"],)).fetchone()
            if r and docs_dir:
                path = documents.page_path(docs_dir, r["sha256"], r["mime"])
                out.append((f"page:{pg['id']}", f"page:{r['sha256']}", lambda p=path: open(p, "rb").read()))
    return out


def search_rows(con: sqlite3.Connection) -> dict:
    """The desktop's search lines, for the phone app, so a search there finds what it finds on the clinic PC."""
    out: dict[str, list] = {}
    for r in con.execute("SELECT patient_id, field, display, weight, raw, skel FROM search"):
        out.setdefault(str(r[0]), []).append([r[1], r[2], r[3], r[4], r[5]])
    return out


def backup(db_path: str, dirs: list[str], keep: int = 30) -> list[str]:
    """One copy per day, made with SQLite's own backup so it is consistent; keep the last `keep`.

    Any folder other than the register's own `backups` is the extra backup folder (config.ini backup_dir): an
    unlocked copy, so a folder inside a cloud-synced folder, or the Sync folder, is refused and nothing is written
    there (extra_backup.py)."""
    made = []
    day = dt.date.today().isoformat()
    own = own_backups(db_path)
    for d in dirs:
        if os.path.normcase(os.path.abspath(d)) != own:
            why = extra_backup.refused(str(d), extra_backup.sync_folder_of(db_path))
            if why:
                extra_backup.log_once(why, str(d))
                continue
        try:
            os.makedirs(d, exist_ok=True)
            target = os.path.join(d, f"register-{day}.db")
            if not os.path.exists(target):
                from contextlib import closing
                temporary = target + ".part"
                try:
                    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(temporary)) as dst:
                        src.backup(dst)
                        # Publish the dated file only after all of its referenced papers are copied.
                        for sha, mime in restore.paper_rows(dst):
                            source = documents.page_path(os.path.join(os.path.dirname(db_path), "documents"), sha, mime)
                            paper = documents.page_path(os.path.join(d, "documents"), sha, mime)
                            if not os.path.exists(paper):
                                os.makedirs(os.path.dirname(paper), exist_ok=True)
                                shutil.copy2(source, paper + ".part")
                                os.replace(paper + ".part", paper)
                    os.replace(temporary, target)
                    made.append(target)
                finally:
                    if os.path.exists(temporary):
                        os.remove(temporary)
            for old in sorted(glob.glob(os.path.join(d, "register-????-??-??.db")))[:-keep]:
                os.remove(old)
        except (OSError, sqlite3.Error) as e:  # a missing USB stick must not stop the app
            print(f"Backup to {d} skipped: {logs.describe(e)}")
    return made


def own_backups(db_path: str) -> str:
    """The register's own backup folder, data_dir/backups, as compared with the folders passed to backup()."""
    return os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(db_path)), "backups")))


# The read requests that answer the same for any visitor, used by the clinic PC's own screens and, through the
# sync, by the phone app's copy of the same screens: one table, so the two can never answer differently.
def _status(con):
    meta = {r["k"]: r["v"] for r in con.execute("SELECT k, v FROM meta")}
    n = con.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
    return {"patients": n, "version": version.VERSION, **{k: v for k, v in meta.items() if not k.startswith("admin")}, **clinic.public()}


def _toles(con):
    addrs = [r[0] for r in con.execute("SELECT value FROM entries WHERE concept='address_text' AND voided=0")]
    typed = [r[0] for r in con.execute("SELECT value FROM entries WHERE concept='tole' AND voided=0")]
    return [t for t, _ in dic.tole_suggestions(addrs, typed)][:3000]


READ_API = {
    "status": _status,
    "review": lambda con: [dict(r) for r in con.execute("SELECT kind, detail, patient_ids FROM review")],
    "forms": lambda con: [f for f in formdefs.forms_list() if not f["retired"]],
    "concepts": lambda con: {k: {x: v for x, v in c.items() if not x.startswith("_")} for k, c in dic.concepts().items()},
    "document-types": lambda con: documents.TYPES,
    "favourites": lambda con: entries.favourites(con),
    "places": lambda con: dic.places_tree(),
    "toles": _toles,
    "patient-blank": blank_patient,
    "layouts": layouts.in_use,
    "bs-calendar": lambda con: {"first_year": bs.FIRST_BS_YEAR, "ref_ad": bs.REF_AD.isoformat(),
                                "months": bs._table(), "names": bs.MONTHS_NE},
}


def read_api_all(con: sqlite3.Connection) -> dict:
    """Every answer in READ_API, and every form, as the phone app's copy of the screens asks for them."""
    out = {f"/api/{k}": fn(con) for k, fn in READ_API.items()}
    out["remote_grants"] = remote_access.grants(con)
    out["/api/reports/questions"] = reports.questions(con)
    out["report_data"] = reports.snapshot(con)
    names = {f["name"] for f in out["/api/forms"]} | {"first_visit", "follow_up", "vitals_only", "lab_report", "story", "details"}
    for n in sorted(names):
        f = dic.form(n)
        if f:
            out[f"/api/form/{n}"] = f
    return out


# Open Aangan windows on this PC (each page says "still here" every few seconds, and "bye" when it closes), so
# "python -m register app" can stop Aangan when its last window is closed.
WINDOWS: dict[str, float] = {}
WINDOWS_LOCK = threading.Lock()


def busy() -> bool:
    """Work that must not be cut off by closing the window."""
    return mirror.STATUS.as_dict()["state"] == "running"


def make_handler(con: sqlite3.Connection, lock: threading.Lock, docs_dir: str | None = None,
                 db_path: str | None = None, require_accounts: bool = False, extra_backup_dir: str = ""):
    data_dir = os.path.dirname(os.path.abspath(db_path)) if db_path else None
    pending_auth: dict[str, str] = {}  # sign-in state -> PKCE verifier, for the one Google sign-in in progress
    formdefs.load(con)  # what the superadmin changed in the Forms screen
    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "Aangan", ""  # don't tell the network which Python runs the register
        def _mirror_destination(self):
            folder = mirror_folder.selected(con)
            return (mirror_folder.Folder(folder) if folder else mirror.Drive(data_dir)), folder

        def _clinic_key(self):
            """The clinic key, made the first time only when that is safe (D0a): (key, None) or (None, why not)."""
            key = mirror.load_key(data_dir, make=False)
            if key:
                return key, None
            dr, folder = self._mirror_destination()
            if not dr.connected:
                return None, ("Open the selected folder first" if folder else "Connect Google Drive first") + \
                    ", so Aangan can check for an existing clinic copy before it makes a clinic key."
            try:
                refusal = mirror.needs_restore(data_dir, dr)
            except (OSError, ValueError, mirror.DriveError):
                return None, "Aangan could not check the cloud copy just now. Try again when the connection works."
            return (None, refusal) if refusal else (mirror.load_key(data_dir), None)

        def _drive_pass(self):
            """The clinic's own Google Drive pass goes into the device code only while Sync goes to Google Drive."""
            return None if mirror_folder.selected(con) else mirror.drive_pass(data_dir)

        def _key_refused(self, why):
            page = f"<!doctype html><meta charset=utf-8><body style='font:18px sans-serif;padding:40px'><p>{escape(why)}</p>"
            return self._send(409, page.encode(), "text/html; charset=utf-8")
        def log_message(self, *args):  # no request log: an address can carry a search word or a name (D1)
            pass

        def _send(self, code: int, body: bytes, ctype: str, cookie=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in SECURITY_HEADERS:
                self.send_header(name, value)
            if cookie is not None:
                self.send_header("Set-Cookie", f"{accounts.COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict" +
                                 ("; Max-Age=0" if not cookie else ""))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200, cookie=None):
            self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode(), "application/json; charset=utf-8", cookie)

        def _session_token(self):
            try:
                entry = SimpleCookie(self.headers.get("Cookie", "")).get(accounts.COOKIE)
            except CookieError:
                return None
            return entry.value if entry else None

        def _session(self):
            configured = accounts.configured(con)
            return {"required": require_accounts or configured, "configured": configured,
                    "user": accounts.session(con, self._session_token(), touch=False),
                    "legacy_pin": not configured and formdefs.has_pin(con)}

        def _session_write(self, action, body):
            if action == "logout":
                accounts.logout(con, self._session_token())
                return self._json({"ok": True}, cookie="")
            try:
                if action == "setup":
                    actor, token = accounts.bootstrap(con, body)
                elif action == "login":
                    actor, token = accounts.login(con, body)
                else:
                    return self._json({"errors": ["Session action not found."]}, 404)
            except ValueError as exc:
                return self._json({"errors": [str(exc)]}, 400)
            return self._json({"user": actor}, cookie=token)

        def _authorize(self, parts):
            """Return the clinic actor, or send the error and signal the caller to stop."""
            key = plugins.bearer(self.headers.get("Authorization"))
            if key is not None:  # R5a: a plugin, acting as the one role the owner gave it
                actor = plugins.actor(con, key)
                if not actor:
                    self._json({"errors": ["This plugin key is not valid, or the owner switched the plugin off."]}, 401)
                    return None, False
                if not plugins.allowed(self.command, parts):
                    with con:
                        accounts.audit(con, actor, "plugin.refused", "/" + "/".join(parts), self.command)
                    self._json({"errors": ["Plugins can't use this part of Aangan."]}, 403)
                    return actor, False
            else:
                if not (require_accounts or accounts.configured(con)):
                    return None, True
                actor = accounts.session(con, self._session_token())
                if not actor:
                    self._json({"errors": ["Sign in to Aangan."]}, 401)
                    return None, False
            owner_only = parts[:2] in (["api", "admin"], ["api", "mirror"], ["api", "accounts"], ["api", "backup"], ["api", "restore"],
                                       ["api", "corrections"], ["api", "plugins"])
            owner_only |= bool(parts and parts[0] in {"enrol", "recovery-key", "oauth2callback"})
            owner_only |= parts[:3] in (["api", "reports", "csv"], ["api", "fhir", "register"])
            if owner_only and actor["role"] != "owner":
                self._json({"errors": ["Only the clinic owner can open this."]}, 403)
                return actor, False
            # directive 2081 §46(10): once the owner has set up two-step sign-in, sensitive actions need a fresh code
            if (actor["role"] == "owner" and twofactor.sensitive(self.command, parts) and twofactor.enabled(con, actor["id"])
                    and not twofactor.stepped_up(con, self._session_token())):
                self._json({"errors": ["Type the code from your authenticator app to continue."], "needs_code": True}, 403)
                return actor, False
            if parts[:2] == ["api", "fhir"] and actor["role"] not in {"owner", "doctor"}:
                self._json({"errors": ["The FHIR export is for doctors and the clinic owner."]}, 403)
                return actor, False
            if parts[:2] == ["api", "reports"] and actor["role"] not in {"owner", "doctor"}:
                self._json({"errors": ["Reports are for doctors and the clinic owner."]}, 403)
                return actor, False
            if actor.get("plugin_id"):
                plugins.record_call(con, actor, self.command, parts)
            return actor, True

        def _file(self, path: str | None):
            if not path or not os.path.isfile(path):
                return self._send(404, b"not found", "text/plain")
            with open(path, "rb") as f:
                data = f.read()
            self._send(200, data, mimetypes.guess_type(path)[0] or "application/octet-stream")

        def _abhilekh(self, body):
            parts = ["api", "abhilekh-share"]
            with lock:
                actor, allowed = self._authorize(parts)
                if not allowed:
                    return
                if not actor or actor["role"] not in {"doctor", "owner"}:
                    return self._json({"errors": ["Sign in as a doctor or owner to open an Abhilekh share."]}, 403)
            action = body.get("action")
            if action not in ("open", "check", "save"):
                return self._json({"errors": ["Choose how to open the Abhilekh share."]}, 400)
            try:
                share = abhilekh_share.fetch_share(body.get("url"), check=action == "check")
                if action == "save":
                    with lock:
                        actor, allowed = self._authorize(parts)
                        if not allowed:
                            return
                        if not actor or actor["role"] not in {"doctor", "owner"}:
                            return self._json({"errors": ["Only a doctor or owner can save an Abhilekh share."]}, 403)
                        share = abhilekh_share.save_to_patient(con, body.get("patient_id"), share, body.get("fingerprint"), actor)
            except ValueError as exc:
                return self._json({"errors": [str(exc)]}, 400)
            return self._json(share)

        def _abhilekh_return(self, parts, doc_id):
            """R4.2: offer a paper the clinic keeps to the patient's own Abhilekh, as a QR they scan (abhilekh_return)."""
            with lock:
                actor, allowed = self._authorize(parts)
                if not allowed:
                    return
                if actor and actor["role"] not in {"owner", "doctor", "staff"}:
                    return self._json({"errors": ["A read-only account cannot send papers."]}, 403)
                if not docs_dir:
                    return self._json({"errors": ["Papers are kept on the clinic PC only."]}, 400)
            try:
                return self._json(abhilekh_return.send(con, docs_dir, doc_id, actor, guard=lock))
            except ValueError as exc:
                return self._json({"errors": [str(exc)]}, 400)

        def _checkin(self, body):
            """R4.3: QR check-in at the desk. Make the QR, then ask whether the patient shared (abhilekh_checkin)."""
            parts = ["api", "checkin"]
            with lock:
                actor, allowed = self._authorize(parts)
                if not allowed:
                    return
                if actor and actor["role"] not in {"owner", "doctor", "staff"}:
                    return self._json({"errors": ["A read-only account cannot check patients in."]}, 403)
            action = body.get("action")
            try:
                if action == "start":
                    return self._json(abhilekh_checkin.start(con, actor, guard=lock))
                if action == "status":
                    return self._json(abhilekh_checkin.status(con, actor, body.get("id"), guard=lock))
            except ValueError as exc:
                return self._json({"errors": [str(exc)]}, 400)
            return self._json({"errors": ["Choose how to check in."]}, 400)

        def do_GET(self):
            # refuse requests that did not come to the loopback address (DNS-rebinding guard)
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost"):
                return self._send(403, b"forbidden", "text/plain")
            url = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(url.query)
            parts = [p for p in url.path.split("/") if p]
            if parts == ["api", "mirror", "preview"] and db_path and data_dir:
                with lock:
                    _, allowed = self._authorize(parts)
                    if not allowed:
                        return
                    if mirror.STATUS.as_dict()["state"] == "running":
                        return self._json({"errors": ["Wait for the current Sync to finish."]}, 409)
                    drive, folder = self._mirror_destination()
                if not drive.connected:
                    return self._json({"errors": ["Open the selected folder first." if folder else "Connect Google Drive first."]}, 400)
                try:
                    return self._json(mirror.preview(db_path, drive, patient,
                                                     lambda c, pid, d: mirror_files(c, pid, d, docs_dir)))
                except (OSError, ValueError, mirror.DriveError, sqlite3.Error) as exc:
                    message = str(exc) if isinstance(exc, mirror.DriveError) else "The Sync preview could not be made."
                    return self._json({"errors": [message]}, 400)
            # The page, the app's own files and the open-window signal touch no register, so they never wait for the
            # register lock: a slow request elsewhere must not stop a window from loading or saying it is open.
            if not parts:
                return self._file(os.path.join(STATIC, "index.html"))
            if parts == ["api", "alive"]:  # an open Aangan window
                wid = (qs.get("w") or [""])[0][:40]
                if wid:
                    with WINDOWS_LOCK:
                        WINDOWS[wid] = time.time()
                return self._json({"ok": True})
            if parts[0] not in REGISTER_ROUTES:
                path = os.path.normpath(os.path.join(STATIC, *parts))
                if path.startswith(STATIC + os.sep) and os.path.isfile(path):
                    return self._file(path)
            with lock:
                if parts == ["api", "display-preferences"] and data_dir:
                    return self._json({"text_size": preferences.read(data_dir)})
                if parts == ["api", "session"]:
                    return self._json(self._session())
                actor = None
                if parts[0] in REGISTER_ROUTES and parts != ["api", "bs-calendar"]:
                    actor, allowed = self._authorize(parts)
                    if not allowed:
                        return
                if actor and parts == ["api", "accounts"]:
                    return self._json(accounts.users(con))
                if actor and parts == ["api", "accounts", "audit"]:
                    cursor = (qs.get("before") or [""])[0]
                    return self._json([dict(row) for row in con.execute(
                        "SELECT * FROM clinic_audit WHERE id<? ORDER BY id DESC LIMIT 100",
                        (int(cursor) if cursor.isdigit() else 9223372036854775807,))])
                if len(parts) == 2 and parts[0] == "api" and parts[1] in READ_API:
                    return self._json(READ_API[parts[1]](con))
                if parts == ["api", "search"]:
                    matches = search(con, (qs.get("q") or [""])[0], cat=(qs.get("cat") or [None])[0])
                    return self._json(legacy_views.search_photos(con, matches) if legacy_views.available(con) else matches)
                if parts == ["api", "fhir", "register"]:  # the whole register, NP Core FHIR (directive 2081, §47)
                    data, report = fhir.register_zip(con)
                    accounts.audit(con, actor, "fhir.register.downloaded", "register",
                                   f"{report['resources'].get('Patient', 0)} patients")
                    con.commit()
                    return self._send(200, data, "application/zip")
                if len(parts) == 4 and parts[:3] == ["api", "fhir", "patient"] and parts[3].isdigit():
                    row = con.execute("SELECT key FROM patients WHERE id=?", (int(parts[3]),)).fetchone()
                    if not row:
                        return self._json({"errors": ["Patient not found."]}, 404)
                    b, report = fhir.bundle(con, row["key"])
                    accounts.audit(con, actor, "fhir.patient.downloaded", row["key"])
                    con.commit()
                    return self._send(200, json.dumps(b, ensure_ascii=False, indent=1).encode("utf-8"),
                                      "application/fhir+json; charset=utf-8")
                if actor and parts == ["api", "twofactor"]:
                    return self._json(twofactor.status(con, actor, self._session_token()))
                if parts == ["api", "plugins"]:  # owner only (_authorize)
                    return self._json(plugins.listing(con))
                if parts == ["api", "corrections"]:  # what waits for the owner's decision (§35)
                    return self._json(corrections.pending(con))
                if parts == ["api", "national-id"]:  # is this NIN already on another patient? (directive 2081, §18)
                    return self._json({"same": entries.national_id_owners(
                        con, (qs.get("n") or [""])[0], except_key=(qs.get("key") or [""])[0] or None)})
                if parts == ["api", "reports", "questions"]:
                    return self._json(reports.questions(con))
                if parts == ["api", "reports", "hmis"]:  # R8a, R8e: counts for the HMIS monthly report (doctors, owner)
                    try:
                        y, m = ((qs.get(k) or [""])[0] for k in ("y", "m"))
                        if not (y.isdigit() and m.isdigit()):
                            raise ValueError("Choose a Nepali year and month.")
                        sheet = hmis.month(con, int(y), int(m), (qs.get("form") or [hmis.DEFAULT_FORM])[0])
                    except ValueError as exc:
                        return self._json({"errors": [str(exc) or "Choose a Nepali year and month."]}, 400)
                    accounts.audit(con, actor, "report.hmis", "reports",
                                   f"HMIS {sheet['form_id']} · {sheet['year']} {sheet['month_ne']}")
                    con.commit()
                    return self._json(sheet)
                if parts in (["api", "reports", "run"], ["api", "reports", "csv"]):
                    try:
                        req = reports.parse(json.loads((qs.get("r") or ["{}"])[0]))
                        if parts[2] == "run":
                            return self._json(reports.run(con, req))
                        result = reports.run(con, req, limit=None, include_codes=True)
                    except (ValueError, TypeError) as exc:  # a bad request, or a date outside the BS calendar
                        return self._json({"errors": [str(exc) or "The report could not be made."]}, 400)
                    accounts.audit(con, actor, "report.downloaded", "reports",
                                   f"{result['matched']} patients · {'; '.join(result['conditions']) or 'everyone seen'}")
                    con.commit()
                    return self._send(200, reports.csv_bytes(result), "text/csv; charset=utf-8")
                if len(parts) == 3 and parts[:2] == ["api", "patient"] and parts[2].isdigit():
                    data = patient(con, int(parts[2]))
                    if data and data.get("clinic_id"):  # for the printed page only; the phone copy does without it
                        data["clinic_qr"] = _clinic_qr(data["clinic_id"])
                    return self._json(data) if data else self._json({"error": "not found"}, 404)
                if parts == ["api", "mirror"] and data_dir:  # the Sync page
                    dr, folder = self._mirror_destination()
                    has_key = mirror.load_key(data_dir, make=False) is not None
                    restore_first = None
                    if not has_key and dr.connected:
                        try:
                            restore_first = mirror.needs_restore(data_dir, dr)
                        except (OSError, ValueError, mirror.DriveError):
                            restore_first = None  # Sync and the key pages check again and refuse on their own
                    return self._json({**mirror.STATUS.as_dict(), "has_client": getattr(dr, "has_client", False),
                                       "connected": dr.connected, "folder": folder, "restore_first": restore_first,
                                       "has_key": has_key,
                                       "synced_at": mirror.last_synced(con, dr), "local_backup_at": restore.last_local(data_dir),
                                       "data_dir": data_dir, "extra_backup_dir": extra_backup_dir,
                                       "extra_backup_refused": bool(extra_backup.refused(
                                           extra_backup_dir, mirror_folder.selected(con)))})
                if len(parts) == 3 and parts[:2] == ["api", "snap"]:  # photos a phone sent for Add document
                    since = (qs.get("from") or ["0"])[0]
                    res = snap.received(parts[2], int(since) if since.isdigit() else 0)
                    return self._json(res, 404 if res.get("errors") else 200)
                if parts == ["api", "outbox", "held"]:  # changes from the phone the PC did not apply
                    return self._json([dict(r) for r in con.execute(
                        "SELECT o.id, o.path, o.made_at, o.device, o.entered_by, o.reason, o.patient_key, p.id AS patient_id, p.name "
                        "FROM outbox o LEFT JOIN patients p ON p.key=o.patient_key WHERE o.status='held' ORDER BY o.made_at")])
                if parts == ["api", "mirror", "connect"] and data_dir:
                    dr = mirror.Drive(data_dir)
                    if not dr.has_client:
                        return self._json({"errors": ["google-client.json is not in the register folder yet"]}, 400)
                    state, verifier = secrets.token_urlsafe(16), secrets.token_urlsafe(48)
                    pending_auth.clear()
                    pending_auth[state] = verifier
                    port = self.server.server_address[1]
                    return self._json({"url": dr.auth_url(f"http://127.0.0.1:{port}/oauth2callback", state, verifier)})
                if parts == ["oauth2callback"] and data_dir:  # Google sends the browser back here after sign-in
                    state, code = (qs.get("state") or [""])[0], (qs.get("code") or [""])[0]
                    verifier = pending_auth.pop(state, None)
                    if not verifier or not code:
                        msg = "Sign-in was not completed. Close this tab and click Connect again."
                    else:
                        try:
                            port = self.server.server_address[1]
                            mirror.Drive(data_dir).exchange(code, f"http://127.0.0.1:{port}/oauth2callback", verifier)
                            msg = "Google Drive is connected. You can close this tab and go back to Aangan."
                        except mirror.DriveError as e:
                            msg = f"Google Drive could not be connected: {e}"
                    return self._send(200, f"<!doctype html><meta charset=utf-8><body style='font:18px sans-serif;padding:40px'>{msg}".encode(),
                                      "text/html; charset=utf-8")
                if parts == ["enrol"] and data_dir:  # the QR code a phone scans, once, to receive the clinic key
                    key, why = self._clinic_key()
                    if not key:
                        return self._key_refused(why)
                    options = "".join(f'<option value="{u["id"]}">{escape(u["display_name"])} ({u["role"]})</option>'
                                      for u in accounts.users(con) if not u["disabled"])
                    page = ENROL_PAGE.replace("{QR}", mirror.enrol_qr_svg(key, None, self._drive_pass())).replace("{ACCOUNTS}", options)
                    return self._send(200, page.encode(), "text/html; charset=utf-8")
                if parts == ["recovery-key"] and data_dir:  # printed once and kept at home
                    key, why = self._clinic_key()
                    if not key:
                        return self._key_refused(why)
                    page = RECOVERY_PAGE.replace("{KEY}", mirror.recovery_text(key)).replace("{DATE}", dt.date.today().isoformat())
                    return self._send(200, page.encode(), "text/html; charset=utf-8")
                if parts == ["api", "drugs"]:
                    return self._json(dic.find_drugs((qs.get("q") or [""])[0]))
                if len(parts) == 3 and parts[:2] == ["api", "form"]:
                    f = dic.form(parts[2])
                    return self._json(f) if f else self._json({"error": "not found"}, 404)
                if parts == ["api", "admin", "status"]:
                    return self._json({"has_pin": formdefs.has_pin(con), "signed_in": bool(actor) or formdefs.check(self.headers.get("X-Admin-Token"))})
                if parts[:2] == ["api", "admin"]:
                    if not actor and not formdefs.check(self.headers.get("X-Admin-Token")):
                        return self._json({"errors": ["superadmin PIN needed"]}, 401)
                    if parts[2:3] == ["builder"]:
                        try:
                            result = builder.api_get(con, parts[3:], qs)
                            return self._json(result, 404 if result.get("errors") else 200)
                        except (ValueError, TypeError, KeyError) as exc:
                            return self._json({"errors": [str(exc)]}, 400)
                    if parts == ["api", "admin", "forms"]:
                        return self._json(formdefs.forms_list())
                    if parts == ["api", "admin", "library"]:
                        return self._json(formdefs.library())
                    if len(parts) == 4 and parts[2] == "form":
                        f = formdefs.form_detail(con, parts[3])
                        return self._json(f) if f else self._json({"errors": ["not found"]}, 404)
                    if parts == ["api", "admin", "start"]:
                        return self._json({"needed": formdefs.start_needed(con)})
                    if len(parts) == 5 and parts[2] == "history" and parts[3] in ("section", "concept"):
                        return self._json(formdefs.history(con, parts[3], parts[4]))
                if len(parts) == 2 and parts[0] == "page" and parts[1].isdigit() and docs_dir:
                    r = con.execute("SELECT sha256, mime FROM document_pages WHERE id=?", (int(parts[1]),)).fetchone()
                    return self._file(documents.page_path(docs_dir, r["sha256"], r["mime"]) if r else None)
                if (len(parts) == 2 and parts[0] in {"photo", "doc"} and parts[1].isdigit()
                        and legacy_views.available(con)):
                    is_photo = parts[0] == "photo"
                    table = "photos" if is_photo else "docs"
                    row = con.execute(f"SELECT path FROM {table} WHERE id=?", (int(parts[1]),)).fetchone()
                    if not is_photo:
                        return self._file(row[0] if row else None)
                    image = legacy_views.photo_at(row[0]) if row else None
                    if image and "s" in qs:
                        small = mirror.thumbnail(image[0])
                        image = (small, "image/jpeg") if small else None
                    return self._send(200, *image) if image else self._send(404, b"not found", "text/plain")
                # the app's own files (icons, manifest, the phone's helpers): served here too, though only phones use them
                path = os.path.normpath(os.path.join(STATIC, *parts))
                if path.startswith(STATIC + os.sep) and os.path.isfile(path):
                    return self._file(path)
            return self._send(404, b"not found", "text/plain")

        def do_POST(self):
            host = (self.headers.get("Host") or "").split(":")[0]
            origin = self.headers.get("Origin") or ""
            # only this page may write: same host, and an Origin header from the loopback address
            # A plugin (R5a) sends its key in an Authorization header instead. A web page elsewhere can't send that
            # header to us without a CORS preflight, which this server never answers, so it is no way around the check.
            from_plugin = plugins.bearer(self.headers.get("Authorization")) is not None
            if host not in ("127.0.0.1", "localhost") or (origin != "http://" + (self.headers.get("Host") or "")
                                                          and not (from_plugin and not origin)):
                return self._send(403, b"forbidden", "text/plain")
            if self.path.startswith("/api/bye?w="):  # a window closing (sent as it closes, so not JSON)
                with WINDOWS_LOCK:
                    WINDOWS.pop(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("w", [""])[0], None)
                return self._send(204, b"", "text/plain")
            if (self.headers.get("Content-Type") or "").split(";")[0] != "application/json":
                return self._send(415, b"json only", "text/plain")
            n = int(self.headers.get("Content-Length") or 0)
            is_doc = self.path.split("?")[0] == "/api/document"
            if n > (200_000_000 if is_doc else 1_000_000):
                return self._send(413, b"too large", "text/plain")
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json({"errors": ["bad request"]}, 400)
            if not isinstance(body, dict):
                return self._json({"errors": ["Expected a JSON object."]}, 400)
            parts = [p for p in urllib.parse.urlparse(self.path).path.split("/") if p]
            if parts == ["api", "abhilekh-share"]:
                return self._abhilekh(body)
            if parts == ["api", "checkin"]:
                return self._checkin(body)
            if len(parts) == 4 and parts[:2] == ["api", "document"] and parts[3] == "abhilekh" and parts[2].isdigit():
                return self._abhilekh_return(parts, int(parts[2]))
            with lock:
                if parts == ["api", "display-preferences"] and data_dir:
                    try:
                        preferences.save(data_dir, body.get("text_size") if isinstance(body, dict) else None)
                    except (ValueError, OSError):
                        return self._json({"errors": ["Could not save the text size on this PC."]}, 400)
                    return self._json({"ok": True})
                if len(parts) == 3 and parts[:2] == ["api", "session"]:
                    return self._session_write(parts[2], body)
                actor, allowed = self._authorize(parts)
                if not allowed:
                    return
                if parts == ["api", "restore"]:
                    if not (actor and actor["role"] == "owner" and db_path and docs_dir):
                        return self._json({"errors": ["Only the owner can restore on the clinic PC."]}, 403)
                    if body.get("confirmed") is not True:
                        return self._json({"errors": ["Confirm that you want to replace the current register."]}, 400)
                    if mirror.STATUS.as_dict()["state"] == "running":
                        return self._json({"errors": ["Wait for Sync to finish before restoring."]}, 409)
                    drive = self._mirror_destination()[0] if body.get("source") == "cloud" else None
                    if drive and not drive.connected:
                        return self._json({"errors": ["Connect to the clinic's Google Drive before restoring."]}, 400)
                    try:
                        name = restore.apply(con, db_path, docs_dir, actor, body, drive)
                    except (ValueError, OSError, sqlite3.Error, mirror.DriveError) as exc:
                        message = str(exc) if type(exc) is ValueError else "The backup could not be read. The current register was kept."
                        return self._json({"errors": [message]}, 400)
                    formdefs.load(con)
                    return self._json({"ok": True, "snapshot": name}, cookie="")
                if actor and parts[:2] == ["api", "twofactor"] and len(parts) == 3:
                    token = self._session_token()
                    try:
                        if parts[2] == "start":
                            return self._json(twofactor.start(con, actor))
                        if parts[2] == "confirm":
                            return self._json(twofactor.confirm(con, actor, body.get("code"), token))
                        if parts[2] == "verify":
                            return self._json(twofactor.verify(con, actor, body.get("code"), token))
                        if parts[2] == "off":
                            return self._json(twofactor.turn_off(con, actor, body.get("code"), token))
                    except ValueError as exc:
                        return self._json({"errors": [str(exc)]}, 400)
                    return self._json({"errors": ["Two-step action not found."]}, 404)
                if actor and parts[:2] == ["api", "accounts"]:
                    try:
                        if len(parts) == 2:
                            return self._json(accounts.create(con, actor, body))
                        if len(parts) == 3 and parts[2].isdigit():
                            return self._json(accounts.update(con, actor, int(parts[2]), body))
                    except ValueError as exc:
                        return self._json({"errors": [str(exc)]}, 400)
                    return self._json({"errors": ["Account action not found."]}, 404)
                if parts[:2] == ["api", "admin"]:
                    res = self._admin(parts[2:], body, actor)
                    return self._json(res, 401 if res.get("signin") else 400 if res.get("errors") else 200)
                path = "/" + "/".join(parts)
                if saving.PHONE_PATHS.fullmatch(path) and actor and not accounts.can_save(con, actor, path, body):
                    return self._json({"errors": ["Your role cannot make this change."]}, 403)
                res = saving.apply(con, path, body, docs_dir, actor=actor) if saving.PHONE_PATHS.fullmatch(path) else None
                if res is not None:
                    pass
                elif len(parts) == 4 and parts[:2] == ["api", "encounter"] and parts[2].isdigit() and parts[3] == "sign":
                    if not actor or actor["role"] not in {"owner", "doctor"}:
                        return self._json({"errors": ["Only a doctor or owner can sign notes."]}, 403)
                    res = entries.sign(con, int(parts[2]), actor)
                elif parts == ["api", "backup"] and db_path and data_dir:
                    made = backup(db_path, [os.path.join(data_dir, "backups")])
                    with con:
                        accounts.audit(con, actor, "backup.created", "clinic")
                    res = {"ok": bool(made), "copies": len(made)}
                elif parts == ["api", "mirror", "enrol"] and data_dir:
                    try:
                        key, why = self._clinic_key()
                        if not key:
                            return self._json({"errors": [why]}, 409)
                        grant = remote_access.issue(con, actor, int(body.get("user_id", "")))
                        drive_pass = self._drive_pass()
                        res = {"code": mirror.device_code(key, grant, drive_pass), "qr": mirror.enrol_qr_svg(key, grant, drive_pass)}
                    except (TypeError, ValueError):
                        return self._json({"errors": ["Choose an active clinic account."]}, 400)
                elif parts == ["api", "mirror", "source"] and data_dir:
                    if busy():
                        return self._json({"errors": ["Wait for the current Sync to finish."]}, 409)
                    try:
                        folder = mirror_folder.select(con, body.get("folder"), data_dir)
                    except (OSError, ValueError) as exc:
                        return self._json({"errors": [str(exc)]}, 400)
                    mirror.STATUS.set(state="idle", message="", error="", done=0, total=0)
                    res = {"ok": True, "folder": folder}
                elif parts == ["api", "mirror", "sync"] and data_dir and db_path:
                    if mirror.STATUS.as_dict()["state"] == "running":
                        res = {"ok": True, "already": True}
                    else:
                        dr, folder = self._mirror_destination()
                        if not dr.connected:
                            res = {"errors": ["Open the chosen folder first." if folder else "Connect Google Drive first."]}
                        else:
                            mirror.STATUS.set(state="running", message="Starting", error="", done=0, total=0)
                            threading.Thread(target=mirror.sync, daemon=True, args=(
                                db_path, dr, patient, lambda c, pid, d: mirror_files(c, pid, d, docs_dir)),
                                kwargs={"status": mirror.STATUS, "search_fn": search_rows, "api_fn": read_api_all,
                                        "take_in_fn": take_in_fn(con, lock, data_dir, docs_dir)}).start()
                            res = {"ok": True}
                elif parts == ["api", "snap"]:
                    # staff may take a patient's photo with a phone, not their papers (accounts.can_save)
                    if actor and actor["role"] not in ({"owner", "doctor", "staff"} if body.get("photo") else {"owner", "doctor"}):
                        return self._json({"errors": ["Your role cannot add documents."]}, 403)
                    key = body.get("patient_key") or ""
                    res = snap.open_code(key, self.server.server_address[1] + 1) if con.execute(
                        "SELECT 1 FROM patients WHERE key=?", (key,)).fetchone() else {"errors": ["patient not found"]}
                elif len(parts) == 4 and parts[:2] == ["api", "snap"] and parts[3] == "close":
                    if actor and actor["role"] not in {"owner", "doctor", "staff"}:
                        return self._json({"errors": ["Your role cannot add documents."]}, 403)
                    res = snap.close(parts[2])
                elif parts == ["api", "plugins"]:  # owner only (_authorize); the key is shown once
                    try:
                        res = plugins.add(con, actor, body)
                    except ValueError as exc:
                        res = {"errors": [str(exc)]}
                elif len(parts) == 4 and parts[:2] == ["api", "plugins"] and parts[2].isdigit() and parts[3] == "off":
                    try:
                        res = plugins.switch_off(con, actor, int(parts[2]))
                    except ValueError as exc:
                        res = {"errors": [str(exc)]}
                elif len(parts) == 3 and parts[:2] == ["api", "corrections"] and parts[2].isdigit():
                    # the owner permits or declines a correction to a saved visit (directive 2081, §35)
                    if actor is None and accounts.configured(con):
                        return self._json({"errors": ["Sign in to Aangan."]}, 401)
                    res = corrections.decide(con, int(parts[2]), body.get("decision") == "approve", body.get("note"),
                                             actor, lambda a, e, b: saving.carry_out(con, a, e, b, actor))
                    if res.get("errors") and "owner" in res["errors"][0]:
                        return self._json(res, 403)
                elif len(parts) == 4 and parts[:2] == ["api", "outbox"] and parts[3] in ("apply", "dismiss"):
                    if actor and actor["role"] not in {"owner", "doctor"}:
                        return self._json({"errors": ["Only a clinician can review device changes."]}, 403)
                    res = outbox.resolve(con, parts[2], parts[3], docs_dir, actor=actor)
                else:
                    return self._send(404, b"not found", "text/plain")
            return self._json(res, 400 if res.get("errors") else 200)

        def _admin(self, parts: list[str], body: dict, actor=None) -> dict:
            """The Forms screen. Everything except setting up and signing in needs the superadmin's token."""
            if actor and parts != ["start"] and parts[:1] != ["builder"]:
                return {"errors": ["Use the production form editor or named clinic account controls."]}
            if parts == ["setup"]:
                return formdefs.setup_pin(con, str(body.get("pin") or ""))
            if parts == ["login"]:
                return formdefs.login(con, str(body.get("pin") or ""))
            token = self.headers.get("X-Admin-Token")
            if parts == ["logout"]:
                formdefs.logout(token)
                return {"ok": True}
            if not actor and not formdefs.check(token):
                return {"errors": ["superadmin PIN needed"], "signin": True}
            if actor:
                body = {**body, "saved_by": accounts.name(actor)}
            if parts[:1] == ["builder"]:
                try:
                    return builder.api_post(con, parts[1:], body, actor or formdefs._who(body))
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
                    return {"errors": [str(exc)]}
            if parts == ["pin"]:
                return formdefs.change_pin(con, str(body.get("old") or ""), str(body.get("new") or ""))
            if parts == ["forms"]:
                return formdefs.new_form(con, body)
            if len(parts) == 2 and parts[0] == "form":
                return formdefs.save_form(con, parts[1], body)
            if parts == ["section"]:
                return formdefs.new_section(con, body)
            if len(parts) == 2 and parts[0] == "section":
                return formdefs.save_section(con, parts[1], body)
            if parts == ["concept"]:
                return formdefs.new_concept(con, body)
            if len(parts) == 2 and parts[0] == "concept":
                return formdefs.save_concept(con, parts[1], body)
            if parts == ["start"]:
                result = formdefs.choose_start(con, body)
                if result.get("ok"):
                    with con:
                        accounts.audit(con, actor, "form.start_selected", "clinic", result["choice"])
                return result
            if parts == ["restore"]:
                return formdefs.restore(con, body)
            return {"errors": ["not found"]}

    return Handler


class LocalServer(logs.SafeErrors, ThreadingHTTPServer):
    """The clinic PC's web server. A failed request goes to aangan.log without patient details (D1)."""


def take_in_fn(con, lock, data_dir, docs_dir):
    def run(drive, folder):
        return outbox.take_in(con, drive, mirror.load_key(data_dir), folder, docs_dir, lock)
    return run


def start(db_path: str, port: int = 8765, drug_index: str | None = None,
          backup_dirs: list[str] | None = None) -> ThreadingHTTPServer:
    """Everything serve() does except waiting: returns the server, not yet answering (call serve_forever)."""
    version.before_update(db_path)
    con = dbm.connect(db_path)
    fixed = entries.refresh_imported(con)  # Excel patients whose Aangan visits were left out of the count
    if fixed:
        print(f"Visit counts brought up to date for {fixed} patients from the Excel register")
    n = dic.load_drug_index(drug_index)
    where = "from the drug_index setting" if drug_index and os.path.exists(drug_index) else "the list that ships with Aangan"
    print(f"Medicine list: {n} registered products ({where})" if n else "Medicine list: the common list only")
    lock = threading.Lock()
    if backup_dirs:
        def daily():
            with lock:
                backup(db_path, backup_dirs)
            t = threading.Timer(3600, daily)
            t.daemon = True
            t.start()
        daily()
    docs_dir = os.path.join(os.path.dirname(os.path.abspath(db_path)), "documents")
    extra = [d for d in backup_dirs or [] if os.path.normcase(os.path.abspath(d)) != own_backups(db_path)]
    httpd = LocalServer(("127.0.0.1", port), make_handler(con, lock, docs_dir, db_path, require_accounts=True,
                                                                  extra_backup_dir=extra[0] if extra else ""))
    return httpd


def serve(db_path: str, port: int = 8765, open_browser: bool = True, drug_index: str | None = None,
          backup_dirs: list[str] | None = None) -> None:
    httpd = start(db_path, port, drug_index, backup_dirs)
    url = f"http://127.0.0.1:{port}/"
    print(f"Register is running at {url}  (close this window to stop)")
    if open_browser:
        import webbrowser

        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


RECOVERY_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Aangan recovery key</title>
<style>body{font:16px/1.5 "Segoe UI",Arial,sans-serif;max-width:640px;margin:40px auto;color:#1a1d21}
.k{font:600 22px/1.6 Consolas,monospace;letter-spacing:.06em;border:2px solid #1a1d21;padding:16px 20px;margin:20px 0}
@media print{button{display:none}}</style></head><body>
<h1>Aangan · recovery key</h1>
<p>Printed {DATE}. This key unlocks Aangan's copies in Google Drive if the clinic PC is ever lost or broken.</p>
<div class="k">{KEY}</div>
<p><b>Keep this paper at home, away from the clinic.</b> Do not photograph it, e-mail it, save it in Google Drive
or give it to any AI. Whoever has this key and the Google account can read the records.</p>
<button onclick="window.print()">Print</button></body></html>"""


ENROL_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Aangan · add a phone</title>
<style>body{font:16px/1.5 "Segoe UI",Arial,sans-serif;max-width:720px;margin:30px auto;color:#1a1d21}
.qr{width:420px;height:420px;margin:18px 0;border:1px solid #c3c9cf;padding:6px}.qr svg{width:100%;height:100%}
#hide{font-size:15px;padding:6px 14px}</style></head><body>
<h1>Add a phone or notebook</h1>
<label>Clinic account <select id="account"><option value="">Read-only (no clinic account)</option>{ACCOUNTS}</select></label>
<button type="button" id="make">Make device code</button>
<p id="message" role="status"></p><output id="code" style="overflow-wrap:anywhere"></output>
<ol><li>On the phone, open clinic.abhilekh.org/remote/. For a new device, tap <b>Scan the code on the clinic PC</b>. If the app is already set up, use <b>Lock → Scan a new code</b> in the app you use to view records. The phone gets the records from the clinic's Google Drive with this code alone: nobody signs in to Google on the phone. On an iPhone, the home-screen app and Safari keep separate copies: scan in the home-screen app.</li>
<li>Point the phone at this code.</li>
<li>Close this page when done.</li></ol>
<div class="qr" id="qr">{QR}</div>
<p><b>This code is the clinic key, and the pass to the clinic's copy in Google Drive.</b> Show it only to your own phone,
never photograph it with another camera, and close this page as soon as the phone has it. It closes by itself after 2 minutes.</p>
<button id="hide" onclick="document.getElementById('qr').remove();this.remove()">Hide the code now</button>
<script>
const qr=document.getElementById('qr'), code=document.getElementById('code'), message=document.getElementById('message');
document.getElementById('make').onclick=async function(){
  const user_id=document.getElementById('account').value;
  if(!user_id) return;
  const r=await fetch('/api/mirror/enrol',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user_id})});
  const data=await r.json();
  if(!r.ok){message.textContent=data.errors?.join(' ') || 'Could not make the code.';return;}
  qr.innerHTML=data.qr; code.textContent=data.code;
  message.textContent='Scan the code or type it on your device, then click Sync now on the clinic PC. Until that Sync, and Get the latest sync on the device, the device stays read-only.';
};
function hide(){qr.replaceChildren();code.textContent='';message.textContent='The code is hidden.';}
document.getElementById('hide').onclick=hide;
setTimeout(hide,120000);
</script>
</body></html>"""
