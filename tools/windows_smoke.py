"""Check the Windows launcher reaches a fresh sample clinic's sign-in page."""
import time
import sys
from pathlib import Path
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8765/"
for _ in range(90):
    try:
        with urllib.request.urlopen(URL, timeout=2):
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("Aangan did not start.")

with sync_playwright() as playwright:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from register.app import browser as browser_path
    browser = playwright.chromium.launch(executable_path=browser_path())
    page = browser.new_page()
    page.goto(URL)
    page.get_by_role("button", name="Create owner account", exact=True).wait_for()
    browser.close()
