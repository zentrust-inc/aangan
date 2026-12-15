"""The help pages in register/static/help are the one home of Aangan's help text (C4).

They are written for laypeople, so the checks keep them short, bilingual, free of advice, and in step with the
screens: a bold button name that no longer exists in the app fails the test.
"""
import json
from pathlib import Path
import re

import pytest

from test_advice_words import ADVICE

ROOT = Path(__file__).resolve().parents[1]
HELP = ROOT / "register/static/help"
ROLES = {"owner", "doctor", "staff", "read-only"}
FIELDS = {"id", "title_ne", "title_en", "roles", "screens", "order", "nepali_review"}


def pages():
    index = json.loads((HELP / "index.json").read_text(encoding="utf-8"))
    assert index["format"] == "aangan.help.v1"
    return [HELP / name for name in index["pages"]]


def parse(path):
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    assert match, f"{path.name}: no header"
    head = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        head[key.strip()] = value.split("#")[0].strip()
    return head, match.group(2)


def sections(body):
    parts = re.split(r"^## (.+)$", body, flags=re.M)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts), 2)}


def app_text():
    static = ROOT / "register/static"
    dictionary = ROOT / "register/dictionary"  # labels of the usual forms' questions
    files = [static / "index.html", *static.glob("*.js"), *dictionary.glob("*.csv"), dictionary / "__init__.py"]
    return "\n".join(f.read_text(encoding="utf-8") for f in files)


def test_index_lists_every_page_and_only_pages():
    listed = {p.name for p in pages()}
    on_disk = {p.name for p in HELP.glob("*.md")} - {"README.md"}
    assert listed == on_disk
    assert all(p.exists() for p in pages())


def test_each_page_has_a_valid_header():
    orders = []
    for path in pages():
        head, _ = parse(path)
        assert FIELDS <= head.keys(), f"{path.name}: missing {FIELDS - head.keys()}"
        assert head["id"] == path.stem
        roles = {r.strip() for r in head["roles"].split(",")}
        assert roles and roles <= ROLES, f"{path.name}: roles {roles}"
        assert head["nepali_review"] in {"pending", "done"}
        orders.append(int(head["order"]))
    assert len(orders) == len(set(orders))


@pytest.mark.directive("46(6)")
def test_nepali_first_then_english_with_at_most_five_steps():
    for path in pages():
        _, body = parse(path)
        found = sections(body)
        assert list(found) == ["नेपाली", "English"], f"{path.name}: sections {list(found)}"
        for name, text in found.items():
            steps = re.findall(r"^\d+\. ", text, flags=re.M)
            assert 1 <= len(steps) <= 5, f"{path.name} ({name}): {len(steps)} steps"
        ne = len(re.findall(r"^\d+\. ", found["नेपाली"], flags=re.M))
        en = len(re.findall(r"^\d+\. ", found["English"], flags=re.M))
        assert ne == en, f"{path.name}: Nepali and English have different steps"


def test_help_gives_no_advice():
    for path in pages():
        head, body = parse(path)
        text = " ".join([head["title_ne"], head["title_en"], body])
        assert not ADVICE.search(text), f"{path.name}: {ADVICE.search(text).group()!r}"


def test_every_bold_button_name_is_still_on_a_screen():
    source = app_text()
    for path in pages():
        _, body = parse(path)
        for label in set(re.findall(r"\*\*(.+?)\*\*", body)):
            bare = label.removeprefix("+ ").removeprefix("← ")
            assert label in source or bare in source, f"{path.name}: **{label}** is not on any screen"


def test_screen_texts_and_first_day_guide_live_here_and_give_no_advice():
    screens = json.loads((HELP / "screens.json").read_text(encoding="utf-8"))["screens"]
    for key in ("signin", "search", "p", "new", "form", "account", "sync", "help"):
        assert screens[key]["ne"] and screens[key]["en"], key
    guide = json.loads((HELP / "first-day.json").read_text(encoding="utf-8"))
    assert len(guide["steps"]) == 7
    texts = [t for s in screens.values() for t in s.values()] + [x for s in guide["steps"] for x in s.values()]
    for text in texts:
        assert not ADVICE.search(text), text
    used = {s.strip() for p in pages() for s in parse(p)[0]["screens"].split(",")}
    assert used <= screens.keys(), used - screens.keys()


def test_the_app_keeps_no_help_text_of_its_own_and_caches_every_help_file():
    code = (ROOT / "register/static/screen-help.js").read_text(encoding="utf-8")
    assert "SCREEN_HELP" not in code and "FIRST_DAY" not in code
    worker = (ROOT / "register/static/sw.js").read_text(encoding="utf-8")
    for name in ["index.json", "screens.json", "first-day.json", *(p.name for p in pages())]:
        assert f'"/help/{name}"' in worker, name
