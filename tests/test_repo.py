"""The public repository holds Aangan's code and its shared lists only: no patient files, and no one clinic's parts."""
import os
import re
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _files():
    return subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True).stdout.split("\n")


def test_no_patient_files_in_repo():
    banned = (".xls", ".xlsx", ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".db", ".sqlite", ".csv")
    allowed = ("register/dictionary/", "codes/labs.csv",  # code lists: definitions only, no patients
               "register/static/icons/icon-")                # the app's own icons
    assert not [f for f in _files() if f.lower().endswith(banned) and not f.startswith(allowed)]


def test_no_clinic_is_named_in_the_code():
    """One core for every clinic: a clinic's name, number prefix, Google account and folders are settings."""
    words = re.compile(r"zen ?healthcare|zenmet|balaju|reliable lab|own_lab|status_sheet|[A-Za-z]:\\\\Aangan\\\\Health|"
                       r"\"Z-|'Z-|@zentrust\.", re.I)
    hits = []
    for f in _files():
        if not f or f.startswith("tests/") or f.endswith((".png", ".ico", ".woff", ".woff2")) or "jsQR" in f:
            continue
        with open(os.path.join(REPO, f), encoding="utf-8", errors="ignore") as fh:
            for n, line in enumerate(fh, 1):
                if words.search(line) and not line.lstrip().startswith("Copyright"):
                    hits.append(f"{f}:{n}")
    assert not hits, hits
