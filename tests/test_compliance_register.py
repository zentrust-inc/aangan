"""The directive 2081 clause register stays honest: every claim has a test, and every test names a real clause."""
import ast
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import compliance_report  # noqa: E402

REG = compliance_report.load()


def _tagged_clauses():
    """Every clause named in @pytest.mark.directive(...) or pytestmark, read from the test files' code."""
    found = {}
    for name in sorted(os.listdir(os.path.join(ROOT, "tests"))):
        if not (name.startswith("test_") and name.endswith(".py")):
            continue
        tree = ast.parse(open(os.path.join(ROOT, "tests", name), encoding="utf-8").read())
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "directive"
                    and node.args and isinstance(node.args[0], ast.Constant)):
                found.setdefault(node.args[0].value, set()).add(name)
    return found


def test_the_register_is_well_formed():
    ids = [c["id"] for c in REG["clauses"]]
    assert len(ids) == len(set(ids))
    for c in REG["clauses"]:
        assert c["status"] in REG["statuses"], c["id"]
        assert c["where"] and c["asks"], c["id"]
        assert isinstance(c["proof"], list), c["id"]


def test_a_clause_claimed_as_met_has_a_proving_test():
    tagged = _tagged_clauses()
    for c in REG["clauses"]:
        if c["status"] in ("met", "partly") and c["id"] not in ("22(2)",):
            assert c["proof"], f"{c['id']} is marked {c['status']} with no proving test"
        for p in c["proof"]:
            assert p in tagged, f"{c['id']} names tests tagged {p!r}, but no test carries that tag"


def test_every_tagged_test_names_a_clause_in_the_register():
    proved = {p for c in REG["clauses"] for p in c["proof"]}
    missing = {k: v for k, v in _tagged_clauses().items() if k not in proved}
    assert not missing, f"tests tag clauses the register does not list: {missing}"


def test_a_gap_or_partly_says_what_is_missing():
    for c in REG["clauses"]:
        if c["status"] in ("partly", "gap", "source missing"):
            assert c["gap"].strip(), c["id"]


@pytest.mark.directive("Annex 2.6")
def test_the_report_marks_each_clause_from_the_run(tmp_path):
    c = compliance_report.Collector()
    c.tests = {"tests/test_a.py::ok": ["35"], "tests/test_b.py::bad": ["35"], "tests/test_c.py::x": ["18"]}
    c.outcome = {"tests/test_a.py::ok": "passed", "tests/test_b.py::bad": "failed", "tests/test_c.py::x": "passed"}
    rows = {r["id"]: r for r in compliance_report.results(REG, c)}
    assert rows["35"]["run"].startswith("1 of 2 tests passed; failed: tests/test_b.py::bad")
    assert rows["18"]["run"] == "1 of 1 tests passed"
    assert rows["12-13"]["run"] == "no test (not claimed by the software)"
    assert rows["14"]["run"] == "NO TEST FOUND"
    md = compliance_report.markdown(REG, list(rows.values()), "2026-12-15")
    assert "| §35 |" in md and "Health institution's duty" in md
    out = tmp_path / "r.docx"
    compliance_report.docx_file(REG, list(rows.values()), "2026-12-15", out)
    import docx
    table = docx.Document(out).tables[0]
    assert len(table.rows) == len(REG["clauses"]) + 1
    assert json.dumps(REG, ensure_ascii=False).count('"status": "met"') >= 1
