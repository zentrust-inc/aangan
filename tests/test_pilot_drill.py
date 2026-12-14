"""The sample drill exercises Sync and restore without clinic files or credentials."""
import os
import shutil
import threading
import urllib.parse

import pytest

from register import app, mirror
from test_mirror import FakeDrive
from tools import pilot_drill as pilot


class PilotDrive(FakeDrive):
    def create_folder(self, name, parent=None):
        assert name == pilot.PILOT_FOLDER and parent is None
        self.root = self.folder(name)
        return self.root

    def put(self, name, data, parent, file_id=None):
        # Every upload is encrypted and inside the newly created folder.
        assert parent == self.root or self.parents[parent] == self.root
        assert data[:4] == mirror.MAGIC
        return super().put(name, data, parent, file_id)

    def get(self, file_id):
        assert not (self.workspace / "first-install").exists()
        assert not (self.workspace / "folder-readback").exists()
        assert not list(self.workspace.rglob(mirror.KEY_FILE))
        return super().get(file_id)

    def delete(self, fid, *, strict=False):
        assert strict and fid == self.root
        for child in list(self.files):
            current = child
            while current is not None and current != fid:
                current = self.parents[current]
            if current == fid:
                super().delete(child)


@pytest.mark.parametrize("correct_key", [True, False])
def test_sample_drill_is_isolated_and_cleans_up(tmp_path, monkeypatch, correct_key):
    existing = tmp_path / "register.db"
    existing.write_bytes(b"Simulated existing register")
    monkeypatch.chdir(tmp_path)
    # The key reaches disk only in the real-path step's own temporary installs, and they are wiped with the workspace.
    saved, real_save = [], mirror.save_key

    def guarded_save(data_dir, key):
        if os.path.basename(data_dir) not in ("real-source", "real-fresh"):
            pytest.fail("The recovery key was written to disk.")
        saved.append(data_dir)
        real_save(data_dir, key)
    monkeypatch.setattr(mirror, "save_key", guarded_save)
    drive = PilotDrive()
    ordinary = drive.folder(mirror.ROOT_NAME)
    older_drill = drive.folder(pilot.PILOT_FOLDER)
    untouched = drive.add("existing", b"Simulated existing cloud file", older_drill)
    before = drive.files.copy()

    def sign_in(workspace):
        drive.workspace = workspace
        return drive

    paper = []
    wrong = mirror.recovery_text(bytes(32))
    report = pilot.Report(tmp_path / pilot.REPORT, True, "TEST", "fake")
    assert pilot.run_drill(report, sign_in, paper.append, lambda: paper[0] if correct_key else wrong) is correct_key
    assert len(paper) == 1
    assert not drive.workspace.exists()
    assert {os.path.basename(d) for d in saved} == {"real-source", "real-fresh"} and not any(os.path.exists(d) for d in saved)
    assert drive.files == before
    assert {ordinary, older_drill, untouched} <= drive.files.keys()
    assert existing.read_bytes() == b"Simulated existing register"
    text = report.path.read_text(encoding="utf-8")
    assert paper[0] not in text and wrong not in text and "SAMPLE Patient" not in text and "SAMPLE owner" not in text
    assert "Patients: 20" in text and "Accounts: 3" in text and "Papers: 1" in text
    assert "B2d local-folder Sync and verification: PASS" in text
    assert "Real restore path from a folder copy: PASS" in text
    assert "Delete Drive folder: PASS" in text and "Delete temporary files: PASS" in text
    assert ("New restore audit lines: 1" in text) is correct_key
    assert ("Restore from Drive: FAIL" in text) is not correct_key


def test_drill_reports_an_unconfirmed_drive_deletion(tmp_path):
    class Failure(PilotDrive):
        def delete(self, fid, *, strict=False):
            assert fid == self.root and strict
            raise mirror.DriveError("Secret provider response")

    drive = Failure()

    def sign_in(workspace):
        drive.workspace = workspace
        return drive

    paper = []
    report = pilot.Report(tmp_path / pilot.REPORT, True, "TEST", "fake")
    assert not pilot.run_drill(report, sign_in, paper.append, paper.pop)
    text = report.path.read_text(encoding="utf-8")
    assert "Delete Drive folder: FAIL" in text
    assert "Secret provider response" not in text
    assert "Delete temporary files: PASS" in text
    assert not drive.workspace.exists() and drive.root in drive.files


BROWSER = app.browser() or shutil.which("chromium") or shutil.which("google-chrome") or shutil.which("msedge")


@pytest.mark.skipif(not BROWSER, reason="no Chrome or Chromium")
@pytest.mark.parametrize("width", [1280, 390])
def test_browser_sign_in_callback_is_local_and_tokens_stay_in_memory(tmp_path, monkeypatch, width):
    playwright = pytest.importorskip("playwright.sync_api")
    done = threading.Event()
    errors = []
    opened = []

    def open_browser(argv):
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(argv[1]).query)
        assert params["scope"] == [mirror.SCOPE] and params["code_challenge_method"] == ["S256"]
        opened.append(argv[0])

        def browse():
            try:
                target = params["redirect_uri"][0]
                with playwright.sync_playwright() as p:
                    browser = p.chromium.launch(executable_path=BROWSER, args=["--no-sandbox"])
                    page = browser.new_page(viewport={"width": width, "height": 850})
                    rejected = page.goto(target + "?state=incorrect&code=SAMPLE")
                    assert rejected.status == 400
                    query = urllib.parse.urlencode({"state": params["state"][0], "code": "SAMPLE"})
                    response = page.goto(target + "?" + query)
                    assert response.ok
                    assert page.get_by_text("Return to the Aangan pilot drill window.").is_visible()
                    page.screenshot(path=tmp_path / f"callback-{width}.png")
                    browser.close()
            except Exception as exc:
                errors.append(exc)
            finally:
                done.set()

        thread = threading.Thread(target=browse, daemon=True)
        thread.start()

    def token_call(self, fields):
        assert fields["code"] == "SAMPLE"
        return {"refresh_token": "fake", "access_token": "fake", "expires_in": 3600}

    # Patch just the launcher used by the drill; Playwright starts its own driver.
    monkeypatch.setattr(pilot, "subprocess", type("BrowserLauncher", (), {"Popen": staticmethod(open_browser)})())
    monkeypatch.setattr(mirror.Drive, "_token_call", token_call)
    monkeypatch.chdir(tmp_path)
    drive = pilot.authorize({"client_id": "fake.apps.googleusercontent.com"}, BROWSER, timeout=15)
    assert done.wait(10) and not errors
    assert opened == [BROWSER] and drive.connected
    assert not (tmp_path / mirror.TOKEN_FILE).exists()
