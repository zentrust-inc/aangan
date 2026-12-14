"""One-click sample-only clinic install, Sync and restore drill."""
from __future__ import annotations

import argparse
import base64
from contextlib import closing, contextmanager
import ctypes
from getpass import GetPassWarning, getpass
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
import urllib.parse
import venv
import warnings

ROOT = Path(__file__).resolve().parents[1]
REPORT = "Aangan pilot drill report.txt"
PILOT_FOLDER = "Aangan pilot drill"
STEPS = ("Install first SAMPLE register", "Accounts", "Usual forms", "Sample visits, lab and paper",
         "Recovery key on paper", "Drive sign-in", "Drive Sync", "B2d local-folder Sync and verification",
         "Real restore path from a folder copy",
         "Wipe first SAMPLE register", "Install fresh SAMPLE register", "Restore from Drive", "Compare restored records",
         "Delete Drive folder", "Delete temporary files")

sys.path.insert(0, str(ROOT))


class DrillError(Exception):
    """A fixed, report-safe description of a failed drill check."""


def require(condition, message):
    if not condition:
        raise DrillError(message)


def write_text(path, text):
    # Replace the report as a directory entry, even if an old report was a link.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".pilot-report-", delete=False) as output:
        temp = Path(output.name)
        try:
            output.write(text)
            output.close()
            temp.replace(path)
        finally:
            output.close()
            temp.unlink(missing_ok=True)


class Report:
    def __init__(self, path, fake, version, browser):
        self.path = path
        self.info = {
            "Transport": "Fake Drive" if fake else "Google Drive",
            "Windows version" if os.name == "nt" else "Operating system": platform.platform(),
            "RAM": memory(),
            "Browser": browser,
            "Aangan version": version,
        }
        self.steps = {}
        self.counts = {}

    @contextmanager
    def step(self, name):
        started = time.monotonic()
        try:
            yield
        except (Exception, KeyboardInterrupt) as exc:
            safe = str(exc) if isinstance(exc, DrillError) else type(exc).__name__
            self.steps[name] = f"FAIL ({safe}, {time.monotonic() - started:.2f} s)"
            raise
        else:
            self.steps[name] = f"PASS ({time.monotonic() - started:.2f} s)"

    def write(self):
        passed = all(self.steps.get(step, "").startswith("PASS") for step in STEPS)
        lines = ["Aangan pilot drill — SAMPLE", f"Result: {'PASS' if passed else 'FAIL'}", ""]
        lines += [f"{key}: {value}" for key, value in self.info.items()]
        lines += ["", *(f"{step}: {self.steps.get(step, 'NOT RUN')}" for step in STEPS)]
        lines += ["", *(f"{key}: {value}" for key, value in self.counts.items())]
        write_text(self.path, "\n".join(lines) + "\n")
        return passed


def memory():
    if os.name == "nt":
        # MEMORYSTATUSEX contains two DWORDs followed by seven DWORDLONGs.
        status = (ctypes.c_ulonglong * 8)()
        status[0] = ctypes.sizeof(status)
        total = status[1] if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else 0
    else:
        try:
            total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        except (OSError, ValueError):
            total = 0
    return f"{total / (1024 ** 3):.2f} GiB" if total else "Unavailable"


def account_details(role):
    return {"username": "sample-" + role, "display_name": "SAMPLE " + role,
            "pin": str(10000000 + secrets.randbelow(90000000)), "role": role}


def seed_accounts(con):
    from register import accounts

    details = {role: account_details(role) for role in ("owner", "doctor", "staff")}
    owner, token = accounts.bootstrap(con, details["owner"])
    accounts.logout(con, token)
    for role in ("doctor", "staff"):
        accounts.create(con, owner, details[role])
    return details, check_accounts(con, details)


def check_accounts(con, details):
    from register import accounts

    actors = {}
    for role, payload in details.items():
        actor, token = accounts.login(con, payload)
        try:
            require(accounts.session(con, token)["role"] == role, "An account has the wrong role.")
            require(accounts.can_save(con, actor, "/api/encounter", {"form": "first_visit"}),
                    "A sample account cannot use its form.")
            if role == "staff":
                require(not accounts.can_save(con, actor, "/api/encounter", {"form": "follow_up"}),
                        "The staff account can edit a doctor visit.")
            actors[role] = actor
        finally:
            accounts.logout(con, token)
    return actors


def seed_forms(con, owner):
    from register import dictionary, formdefs

    require(formdefs.choose_start(con, {"choice": "usual", "saved_by": owner["display_name"]}).get("ok"),
            "The usual forms could not be installed.")
    found = {form["name"] for form in formdefs.forms_list() if not form["retired"]}
    require({"first_visit", "follow_up", "vitals_only"} <= found, "A usual form is missing.")
    definition = dictionary.form_info("follow_up")
    result = formdefs.save_form(con, "follow_up", {**definition, "saved_by": owner["display_name"]})
    require(result.get("version") == 1, "The usual follow-up form version could not be saved.")


def seed_records(con, root, actors):
    from PIL import Image, ImageDraw
    from io import BytesIO
    from register import entries, saving

    keys = []
    for index in range(1, 21):
        row = entries.save(con, {"form": "first_visit", "values": {"name": f"SAMPLE Patient {index:02}"}},
                           actor=actors["staff"])
        require("patient_key" in row, "A sample first visit could not be saved.")
        keys.append(row["patient_key"])
        visit = {"form": "follow_up", "form_version": 1, "patient_key": keys[-1], "values": {"weight": 60 + index}}
        result = entries.save(con, visit, actor=actors["doctor"])
        require("encounter_id" in result, "A sample follow-up visit could not be saved.")
        if index == 1:
            corrected = entries.save(con, {**visit, "values": {"weight": 62}}, result["encounter_id"], actors["doctor"])
            require("encounter_id" in corrected, "The sample visit correction could not be saved.")
            require(not entries.sign(con, result["encounter_id"], actors["doctor"]).get("errors"),
                    "The sample visit could not be signed.")
    lab = entries.save(con, {"form": "lab_report", "patient_key": keys[0], "values": {"hba1c": 5.4}},
                       actor=actors["staff"])
    require("encounter_id" in lab, "The sample lab report could not be saved.")
    image = Image.new("RGB", (160, 45), "white")
    ImageDraw.Draw(image).text((8, 10), "SAMPLE PAPER", fill="black")
    with BytesIO() as file:
        image.save(file, "PNG")
        paper = base64.b64encode(file.getvalue()).decode("ascii")
    result = saving.apply(con, "/api/document", {
        "patient_key": keys[0], "doc_type": "Lab report", "note": "SAMPLE paper",
        "pages": [{"name": "SAMPLE.png", "data": paper}],
    }, str(root / "documents"), actor=actors["doctor"])
    require(result and "document_id" in result, "The sample paper could not be saved.")


TABLES = {
    "patients": ("Patients", "id"), "registry": ("Registry entries", "key"),
    "encounters": ("Visits including typed lab reports", "id"), "entries": ("Visit answers and revisions", "id"),
    "observations": ("Observations", "rowid"), "documents": ("Papers", "id"),
    "document_pages": ("Paper pages", "id"), "clinic_users": ("Accounts", "id"),
    "dict_versions": ("Form and dictionary versions", "id"), "form_drafts": ("Form drafts", "name"),
    "clinic_audit": ("Original audit lines", "id"),
}


def snapshot(con, root):
    from register import documents, formdefs, restore

    formdefs.load(con)
    rows = {table: [tuple(row) for row in con.execute(f"SELECT * FROM {table} ORDER BY {order}")]
            for table, (_, order) in TABLES.items()}
    papers = {}
    for sha, mime in restore.paper_rows(con):
        copy = Path(documents.page_path(root / "documents", sha, mime)).read_bytes()
        restore.checked_paper(sha, mime, copy)
        papers[sha] = hashlib.sha256(copy).digest()
    forms = {item["name"]: formdefs.form_detail(con, item["name"]) for item in formdefs.forms_list()}
    return rows, papers, forms


def compare(before, after, *, restored):
    restored_rows, paper, forms = after
    if restored:
        audit = restored_rows["clinic_audit"]
        require(bool(audit) and audit[-1][4:6] == ("backup.restored", "cloud"), "The restore audit line is missing.")
        audit.pop()
    for table, (label, _) in TABLES.items():
        require(before[0][table] == restored_rows[table], f"Comparison failed for {label.lower()}.")
    require(before[1] == paper, "The paper contents differ.")
    require(before[2] == forms, "The form definitions differ.")


def sync(path, drive, root_id, key):
    from register import mirror, server

    documents = str(path.parent / "documents")
    reply = mirror.sync(str(path), drive, server.patient,
                       lambda con, pid, item: server.mirror_files(con, pid, item, documents),
                       mirror.Status(), search_fn=server.search_rows, api_fn=server.read_api_all,
                       isolated_root=root_id, key=key)
    require(reply.get("patients") == 20, "Sync did not copy the complete sample register.")


def verify_folder(workspace, path, before, key):
    from register import db, restore
    from register.mirror_folder import Folder

    folder = workspace / "local-mirror"
    folder.mkdir()
    drive = Folder(folder)
    root_id = drive.create_folder(PILOT_FOLDER)
    sync(path, drive, root_id, key)
    check = workspace / "folder-readback"
    check.mkdir()
    staged = check / "register.db"
    read, _, _ = restore.cloud_copy(drive, key, staged, isolated_root=root_id)
    from register import documents
    with closing(db.connect(staged)) as con:
        for sha, mime in restore.paper_rows(con):
            dest = Path(documents.page_path(check / "documents", sha, mime))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(read(sha, mime))
        compare(before, snapshot(con, check), restored=False)


def real_restore(workspace, path, before, details):
    """The fresh-install restore a clinic does, with no isolated root: Sync makes the clinic key, a fresh install
    refuses to Sync before it restores, the restore writes the key and manifest, and the next Sync is incremental.
    Runs on a folder copy only, so it never touches a Drive account."""
    from register import accounts, db, mirror, restore, server
    from register.mirror_folder import Folder

    def run_sync(target):
        docs = str(target.parent / "documents")
        return mirror.sync(str(target), drive, server.patient,
                           lambda con, pid, item: server.mirror_files(con, pid, item, docs),
                           mirror.Status(), search_fn=server.search_rows, api_fn=server.read_api_all)

    source = workspace / "real-source"
    shutil.copytree(path.parent, source)
    (workspace / "real-mirror").mkdir()
    drive = Folder(workspace / "real-mirror")
    first = run_sync(source / "register.db")
    require(first.get("patients") == 20 and not first.get("error"), "The real-path Sync did not copy the register.")
    key = mirror.load_key(str(source), make=False)
    require(key is not None, "The real-path Sync made no clinic key.")
    fresh = workspace / "real-fresh"
    fresh.mkdir()
    target = fresh / "register.db"
    with closing(db.connect(target)) as con:
        owner, _ = accounts.bootstrap(con, account_details("owner"))
    refused = run_sync(target)
    require(refused.get("error") == mirror.RESTORE_FIRST, "A fresh install did not refuse to Sync before restore.")
    require(not (fresh / mirror.KEY_FILE).exists(), "The refused Sync made a clinic key.")
    with closing(db.connect(target)) as con:
        restore.apply(con, target, fresh / "documents", owner,
                      {"source": "cloud", "key": mirror.recovery_text(key)}, drive)
        require((fresh / mirror.KEY_FILE).exists(), "The restore did not write the clinic key.")
        require(mirror.load_key(str(fresh), make=False) == key, "The restored key differs from the printed key.")
        require(Path(mirror._manifest_path(str(fresh), drive)).exists(), "The restore did not write the Sync manifest.")
        compare(before, snapshot(con, fresh), restored=True)
        check_accounts(con, details)
    second = run_sync(target)
    require(not second.get("error") and second.get("patients") == 20, "Sync after the restore failed.")
    require(second.get("files_sent", 0) < first.get("files_sent", 0), "Sync after the restore was not incremental.")


def run_drill(report, drive_factory, show_key, read_key):
    from register import db, formdefs, mirror, restore

    workspace = drive = drive_root = None
    creation_attempted = False
    try:
        with report.step("Install first SAMPLE register"):
            workspace = TemporaryDirectory(prefix="aangan-pilot-")
            work = Path(workspace.name)
            first = work / "first-install"
            first.mkdir()
            path = first / "register.db"
            con = db.connect(path)
        with closing(con):
            formdefs.load(con)
            with report.step("Accounts"):
                details, actors = seed_accounts(con)
            with report.step("Usual forms"):
                seed_forms(con, actors["owner"])
            with report.step("Sample visits, lab and paper"):
                seed_records(con, first, actors)
                before = snapshot(con, first)
                report.counts = {label: len(before[0][table]) for table, (label, _) in TABLES.items()}
                report.counts["Forms"] = len(before[2])
                report.counts["Lab reports"] = sum(row[2] == "lab_report" for row in before[0]["encounters"])
                require(report.counts["Patients"] == 20 and report.counts["Visits including typed lab reports"] == 41
                        and report.counts["Lab reports"] == 1 and report.counts["Accounts"] == 3
                        and report.counts["Papers"] == 1,
                        "The sample counts did not match the drill.")
        key = secrets.token_bytes(32)
        with report.step("Recovery key on paper"):
            show_key(mirror.recovery_text(key))
        with report.step("Drive sign-in"):
            drive = drive_factory(work)
        with report.step("Drive Sync"):
            creation_attempted = True
            drive_root = drive.create_folder(PILOT_FOLDER)
            require(bool(drive_root), "Drive did not return a folder ID.")
            sync(path, drive, drive_root, key)
        with report.step("B2d local-folder Sync and verification"):
            verify_folder(work, path, before, key)
        with report.step("Real restore path from a folder copy"):
            real_restore(work, path, before, details)
        del key
        with report.step("Wipe first SAMPLE register"):
            require(not (first / mirror.KEY_FILE).exists(), "A recovery key file was found in the first install.")
            for path_to_wipe in (first, work / "local-mirror", work / "folder-readback",
                                 work / "real-source", work / "real-mirror", work / "real-fresh"):
                shutil.rmtree(path_to_wipe)
            require(not first.exists(), "The first sample register could not be removed.")
        with report.step("Install fresh SAMPLE register"):
            second = work / "second-install"
            second.mkdir()
            target = second / "register.db"
            con = db.connect(target)
        with closing(con):
            with report.step("Restore from Drive"):
                from register import accounts

                owner, _ = accounts.bootstrap(con, account_details("owner"))
                restore.apply(con, target, second / "documents", owner, {"source": "cloud", "key": read_key()},
                              drive, isolated_root=drive_root)
                require(not (second / mirror.KEY_FILE).exists(), "A recovery key file was found in the fresh install.")
            with report.step("Compare restored records"):
                compare(before, snapshot(con, second), restored=True)
                check_accounts(con, details)
                report.counts["New restore audit lines"] = 1
    except (Exception, KeyboardInterrupt):
        # The report records the failed step without any provider response or local path.
        pass
    finally:
        try:
            if drive_root:
                with report.step("Delete Drive folder"):
                    drive.delete(drive_root, strict=True)
            elif creation_attempted:
                report.steps["Delete Drive folder"] = "FAIL (Drive returned no folder ID)"
            else:
                report.steps["Delete Drive folder"] = "NOT NEEDED (no folder created)"
        except (Exception, KeyboardInterrupt):
            pass
        try:
            with report.step("Delete temporary files"):
                if workspace:
                    workspace.cleanup()
                    require(not Path(workspace.name).exists(), "The temporary drill files could not be removed.")
        except (Exception, KeyboardInterrupt):
            pass
    return report.write()


def authorize(client, browser, *, timeout=300):
    """One browser sign-in. OAuth and the recovery key stay in the process."""
    from register import mirror

    class MemoryDrive(mirror.Drive):
        def _save_token(self):
            pass

        def __init__(self):
            self.client = client
            self.token = {}

    drive = MemoryDrive()
    verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    outcome = {}
    callback = "/pilot-oauth"

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            query = urllib.parse.parse_qs(url.query)
            if url.path != callback or query.get("state") != [state]:
                self.send_error(400, "This is not the current pilot sign-in.")
                return
            outcome["code"] = query.get("code", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"Return to the Aangan pilot drill window.")

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 1
        redirect = f"http://127.0.0.1:{server.server_port}{callback}"
        print("Choose the clinic's Google account in the browser. The drill uses its own Drive folder.", flush=True)
        subprocess.Popen([browser, drive.auth_url(redirect, state, verifier)])
        deadline = time.monotonic() + timeout
        while "code" not in outcome and time.monotonic() < deadline:
            server.handle_request()
    require(bool(outcome.get("code")), "The Google sign-in was declined or timed out.")
    drive.exchange(outcome["code"], redirect, verifier)
    require(drive.connected, "Google did not grant access for the drill.")
    return drive


def google_drive(browser):
    require(bool(browser), "Install Chrome or Edge for the clinic sign-in.")
    path = input("Full path to the clinic's Google Desktop OAuth client JSON file: ").strip().strip('"')
    with Path(path).expanduser().open(encoding="utf-8-sig") as source:
        client = json.load(source).get("installed", {})
    require(str(client.get("client_id", "")).endswith(".apps.googleusercontent.com"),
            "Use a Google Desktop application OAuth client file.")
    client["token_uri"] = "https://oauth2.googleapis.com/token"
    return authorize(client, browser)


def show_paper_key(text):
    ctypes.windll.user32.MessageBoxW(None, "Write this SAMPLE recovery key on paper. Keep it off the PC.\n\n"
                                    + text + "\n\nChoose OK after copying it onto paper.",
                                    "Aangan SAMPLE pilot drill", 0)


def read_paper_key():
    require(sys.stdin.isatty(), "Enter the paper key at the clinic PC console.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return getpass("Type the recovery key from the paper: ")


def fake_drive(work):
    from register.mirror_folder import Folder

    class FakeDrive(Folder):
        def delete(self, ref, *, strict=False):
            target = self._path(ref)
            if target.is_dir():
                shutil.rmtree(target)
            else:
                super().delete(ref, strict=strict)

    cloud = work / "fake-drive"
    cloud.mkdir()
    return FakeDrive(cloud)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fake-drive", action="store_true", help="CI only: simulated sign-in and Drive, using installed dependencies")
    parser.add_argument("--installed", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--setup-seconds", type=float, help=argparse.SUPPRESS)
    args = parser.parse_args()
    from register.version import VERSION

    report_path = ROOT / REPORT
    if not args.fake_drive and not args.installed:
        report = Report(report_path, False, VERSION, "Not opened")
        # A failed launch must never leave a previous successful drill as the latest report.
        report.write()
        started = time.monotonic()
        result = None
        try:
            require(os.name == "nt", "Run the live drill on the clinic's Windows PC.")
            with TemporaryDirectory(prefix="aangan-pilot-python-") as temp:
                print("Installing Aangan dependencies for the SAMPLE drill in a temporary folder.", flush=True)
                venv.EnvBuilder(with_pip=True).create(temp)
                executable = Path(temp, "Scripts", "python.exe")
                subprocess.run([executable, "-B", "-m", "pip", "install", "--disable-pip-version-check",
                                "--no-cache-dir", "-r", ROOT / "requirements.txt"], check=True)
                result = subprocess.call([executable, "-B", __file__, "--installed",
                                          "--setup-seconds", str(time.monotonic() - started)])
        except (Exception, KeyboardInterrupt) as exc:
            if result is None:
                safe = str(exc) if isinstance(exc, DrillError) else type(exc).__name__
                report.steps["Install first SAMPLE register"] = f"FAIL ({safe}, {time.monotonic() - started:.2f} s)"
                report.write()
            else:
                text = report_path.read_text(encoding="utf-8")
                write_text(report_path, text.replace("Result: PASS", "Result: FAIL", 1)
                           + "Delete temporary Python installation: FAIL\n")
            return 1
        text = report_path.read_text(encoding="utf-8")
        write_text(report_path, text + "Delete temporary Python installation: PASS\n")
        print("Delete temporary Python installation: PASS")
        return result

    from register.app import browser as system_browser

    browser = system_browser() or (shutil.which("chromium") if args.fake_drive else None)
    browser_name = Path(browser).stem if browser else "Unavailable"
    if args.fake_drive:
        browser_name += " (not used in fake mode)"
    report = Report(report_path, args.fake_drive, VERSION, browser_name)
    if args.setup_seconds is not None:
        report.info["Temporary Python setup"] = f"{args.setup_seconds:.2f} s"
    if args.fake_drive:
        paper = []
        passed = run_drill(report, fake_drive, paper.append, paper.pop)
    else:
        passed = run_drill(report, lambda work: google_drive(browser), show_paper_key, read_paper_key)
    print(f"{'PASS' if passed else 'FAIL'} — read {REPORT}.")
    for name in ("Delete Drive folder", "Delete temporary files"):
        print(f"{name}: {report.steps.get(name, 'NOT RUN')}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
