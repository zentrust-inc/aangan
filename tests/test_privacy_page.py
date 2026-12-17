"""The public privacy page states what Aangan does, in Nepali and English, and the start page links to it.

Google's sign-in setup asks for this page's address, so it must stay at /privacy/ and keep saying what the code does.
"""
from pathlib import Path
import re

STATIC = Path(__file__).resolve().parents[1] / "register" / "static"
PAGE = (STATIC / "privacy" / "index.html").read_text(encoding="utf-8")


def test_both_languages_are_on_the_page():
    assert 'id="ne" lang="ne"' in PAGE and 'id="en" lang="en"' in PAGE
    assert "गोपनीयता नीति" in PAGE and "Privacy policy" in PAGE


def test_the_page_names_the_one_google_permission_the_code_asks_for():
    asked = set()
    for path in [STATIC / "remote" / "drive.js", STATIC.parent / "mirror.py"]:
        asked |= set(re.findall(r"https://www\.googleapis\.com/auth/([a-z.]+)", path.read_text(encoding="utf-8")))
    assert asked == {"drive.file"}
    assert PAGE.count("<code>drive.file</code>") == 2
    assert "Limited Use" in PAGE


def test_the_page_loads_nothing_from_elsewhere():
    assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)=\"https?://", PAGE)


def test_the_start_page_links_to_it_and_phones_keep_it():
    assert 'href="/privacy/"' in (STATIC / "welcome" / "index.html").read_text(encoding="utf-8")
    assert '"/privacy/"' in (STATIC / "sw.js").read_text(encoding="utf-8")
