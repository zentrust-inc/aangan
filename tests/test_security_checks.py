"""R6a: the free security checks Annex 2.6 asks for (vulnerability scanning, security testing) run in CI
(.github/workflows/security.yml). These tests keep the parts that live in the code honest."""
import os
import re
import urllib.request

import pytest

from register import mirror

pytestmark = pytest.mark.directive("Annex 2.6")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("url", ["http://www.googleapis.com/drive/v3/files", "file:///etc/passwd", "ftp://x/y"])
def test_sync_opens_only_https_addresses(url):
    with pytest.raises(mirror.DriveError):
        mirror._https(urllib.request.Request(url))
    assert mirror._https(urllib.request.Request("https://www.googleapis.com/drive/v3/files"))


def test_the_security_workflow_audits_libraries_code_and_the_running_app():
    text = open(os.path.join(ROOT, ".github/workflows/security.yml"), encoding="utf-8").read()
    for step in ("pip_audit -r requirements.txt", "npm audit", "bandit -r register tools -lll", "zap-baseline.py"):
        assert step in text, step
    assert re.search(r"schedule:\s*\n\s*- cron:", text)  # weekly, for problems found after a release


def test_shipped_libraries_are_pinned_exactly():
    for line in open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8"):
        line = line.split("#")[0].strip()
        if line:
            assert re.match(r"[A-Za-z0-9_.-]+==[0-9][^ ;]*", line), line  # an audit needs exact versions
