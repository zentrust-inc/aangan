"""Check the words Aangan supplies, including print and report copy.

Patient records, clinic-authored forms, and verbatim third-party data are not Aangan's words.
"""
import ast
import csv
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess

from fixtures import seed_clinic
from register import db, reports

ROOT = Path(__file__).resolve().parents[1]
ADVICE = re.compile(
    r"(?<![\w\u0900-\u0963])(?:normal|high|low|abnormal|risk|should|recommends?|recommended|control|averages?|"
    r"सामान्य|असामान्य|उच्च|न्यून|कम|जोखिम|सिफारिस|गर्नुपर्छ|नियन्त्रण|औसत)(?![\w\u0900-\u0963])",
    re.IGNORECASE,
)
JS_TOKEN = re.compile(
    r'//[^\n]*|/\*[\s\S]*?\*/|"(?:(?:\\.)|[^"\\\n])*"|'
    r"'(?:(?:\\.)|[^'\\\n])*'|`(?:(?:\\[\s\S])|[^`\\])*`"
)
# Fixed literals used by protocols, natural-language indexing and recorded clinical vocabulary.
# A new sentence containing one of these words must still pass the test.
LITERALS = {
    ("register/criteria.py", "Estimated average glucose (mg/dL)"),  # the name of the measurement
    ("register/server.py", "Cache-Control"),
    ("register/snap.py", "Cache-Control"),
    ("register/static/sw.js", "Cache-Control"),
    ("register/story.py", "high blood pressure"),
    ("register/story.py", "high cholesterol / triglycerides"),
}
SKIP_JS = {"register/static/remote/jsQR.js"}
# Existing questions and answer labels that record the words chosen by the clinic.
# These exact labels do not classify or interpret a patient's measurements.
RECORDED_LABELS = {
    "बन्द / कम गर्नुको कारण", "Iatrogenic risk", "सामान्य जाँच", "High blood pressure",
    "High cholesterol / triglycerides", "Gout / high uric acid", "शरीरभरि वा सामान्य लक्षण",
}
LABEL_FILES = {"register/dictionary/concepts.csv", "register/dictionary/medicines.csv"}


def packaged_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from packaged_strings(item)



def js_text(code):
    for match in JS_TOKEN.finditer(code):
        token = match.group()
        if token.startswith(("//", "/*")):
            continue
        text = token[1:-1]
        if token.startswith("`"):
            text = re.sub(r"\$\{[^{}]+\}", lambda m: " ".join(js_text(m.group()[2:-1])), text)
        yield text


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.section = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.section = tag
        self.text.extend(value for name, value in attrs
                         if value and name in {"alt", "aria-label", "placeholder", "title"})

    def handle_endtag(self, tag):
        if tag == self.section:
            self.section = None

    def handle_data(self, data):
        if self.section == "script":
            self.text.extend(js_text(data))
        elif self.section != "style" and data.strip():
            self.text.append(data)


def py_text(source):
    module = ast.parse(source)
    documentation = {id(node.body[0].value) for node in ast.walk(module)
                     if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                     and node.body and ast.get_docstring(node, clean=False) is not None}
    for node in ast.walk(module):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str) or id(node) in documentation:
            continue
        if node.value.lstrip().startswith("<!doctype html>"):
            parser = Page()
            parser.feed(node.value)
            yield from parser.text
        else:
            yield node.value


def authored_copy(path):
    source = (ROOT / path).read_text(encoding="utf-8")
    if path.endswith(".py"):
        return py_text(source)
    if path.endswith(".js"):
        return js_text(source)
    parser = Page()
    parser.feed(source)
    return parser.text


def test_bundled_form_and_medicine_labels_do_not_add_advice():
    seen = set()
    for path in LABEL_FILES:
        with (ROOT / path).open(encoding="utf-8-sig", newline="") as source:
            for row in csv.reader(source):
                for column in row:
                    for label in column.split("|"):
                        if ADVICE.search(label):
                            seen.add(label)
    for path in (ROOT / "forms/library").glob("*.json"):
        labels = packaged_strings(json.loads(path.read_text(encoding="utf-8")))
        seen.update(label for label in labels if ADVICE.search(label))
    # Medicine list's existing classification of intended use.
    assert seen - RECORDED_LABELS - {"relieve / control"} == set()


def test_aangans_own_copy_does_not_give_advice():
    tracked = subprocess.check_output(["git", "ls-files", "-z", "register"], cwd=ROOT).decode().split("\0")
    hits = []
    for path in tracked:
        if Path(path).suffix not in {".html", ".js", ".py"} or path in SKIP_JS:
            continue
        for text in authored_copy(path):
            if ADVICE.search(text) and (path, text.strip()) not in LITERALS:
                hits.append((path, text.strip()))
    assert hits == []


def test_report_and_csv_do_not_interpret_the_sample_answers(tmp_path):
    path = tmp_path / "register.db"
    seed_clinic(path)
    con = db.connect(path)
    try:
        result = reports.run(con, reports.parse({"to": "2025-01-01", "measure": "weight",
                                                 "where": [{"q": "weight", "op": "ge", "v": 35}]}),
                             limit=None, include_codes=True)
        assert result["matched"]
        assert not ADVICE.search(" ".join(result["conditions"]))
        assert not ADVICE.search(reports.csv_bytes(result).decode("utf-8-sig"))
    finally:
        con.close()
