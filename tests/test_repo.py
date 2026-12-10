"""The public repository holds Aangan's code and its shared lists only: no patient files, and no one clinic's parts."""
import os
import re
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _files():
    return subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True).stdout.split("\n")


def test_no_patient_files_in_repo():
    banned = (".xls", ".xlsx", ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".db", ".sqlite", ".csv")
    allowed = ("register/dictionary/", "register/static/icons/icon-")
    shared_lists = {"codes/labs.csv", "codes/vitals.csv"}
    assert not [f for f in _files() if f.lower().endswith(banned) and not f.startswith(allowed) and f not in shared_lists]


def test_cloudflare_is_the_only_hosting_configuration():
    files = _files()
    assert "wrangler.jsonc" in files
    assert not any(path.startswith("deploy/azure/") for path in files)


def test_no_clinic_is_named_in_the_code():
    """One core for every clinic: a clinic's name, number prefix, Google account and folders are settings."""
    words = re.compile(r"zen ?healthcare|zenmet|balaju|reliable lab|own_lab|status_sheet|[A-Za-z]:\\\\Aangan\\\\Health|"
                       r"\"Z-|'Z-|@zentrust\.", re.I)
    roadmap = {
        "- AGPL-3.0 with the copyright holder **Zen Healthcare** (decided 9 Dec 2026)",
        "- **Then stop.** Real patient data goes into Aangan only when Dr. Shrestha says so, at Zen Healthcare first.",
        "- **Rebuilding Four Pillars** in the builder is Zen Healthcare's own work. It never ships. Codex doesn't build it",
    }
    hits = []
    for f in _files():
        if not f or f.startswith("tests/") or f.endswith((".png", ".ico", ".woff", ".woff2")) or "jsQR" in f:
            continue
        with open(os.path.join(REPO, f), encoding="utf-8", errors="ignore") as fh:
            for n, line in enumerate(fh, 1):
                if f == "AGENTS.md" and line.strip() in roadmap:
                    continue
                if words.search(line) and not line.lstrip().startswith("Copyright"):
                    hits.append(f"{f}:{n}")
    assert not hits, hits
