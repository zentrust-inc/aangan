"""Make the directive 2081 self-evaluation from Aangan's own tests.

    python tools/compliance_report.py            # runs the tagged tests, writes compliance/report.md
    python tools/compliance_report.py --docx out.docx

The clause register is compliance/directive_2081.json. This tool runs exactly the tests tagged
@pytest.mark.directive("<clause>") and marks each clause from that run: every proving test passed, or which failed.
A clause's status (met, partly, plugin, clinic, gap) is the register's; the tests only say whether what is claimed
still holds today. Nothing here is advice or a legal opinion: it is a record of what the software does.
"""
import argparse
import datetime
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTER = os.path.join(ROOT, "compliance", "directive_2081.json")
LABEL = {"met": "Met", "partly": "Partly met", "plugin": "By plugin", "clinic": "Health institution's duty",
         "gap": "Open gap", "source missing": "Source missing"}


def load():
    with open(REGISTER, encoding="utf-8") as f:
        return json.load(f)


class Collector:
    """Pytest plugin: which tests carry which clause, and how each one ended."""

    def __init__(self):
        self.tests = {}      # nodeid -> [clause, ...]
        self.outcome = {}    # nodeid -> passed / failed / skipped

    def pytest_collection_modifyitems(self, items):
        for item in items:
            clauses = [m.args[0] for m in item.iter_markers("directive") if m.args]
            if clauses:
                self.tests[item.nodeid] = sorted(set(clauses))

    def pytest_runtest_logreport(self, report):
        if report.nodeid not in self.tests:
            return
        if report.failed:
            self.outcome[report.nodeid] = "failed"
        elif report.when == "call" or report.skipped:
            self.outcome.setdefault(report.nodeid, "skipped" if report.skipped else "passed")


def run(extra=()):
    c = Collector()
    pytest.main(["-q", "-p", "no:cacheprovider", "-m", "directive", os.path.join(ROOT, "tests"), *extra], plugins=[c])
    return c


def results(register, c):
    by_clause = {}
    for nodeid, clauses in c.tests.items():
        for cl in clauses:
            by_clause.setdefault(cl, []).append((nodeid, c.outcome.get(nodeid, "not run")))
    rows = []
    for clause in register["clauses"]:
        tests = [t for p in clause["proof"] for t in by_clause.get(p, [])]
        tests = sorted(set(tests))
        if not clause["proof"]:
            run_state = "no test (not claimed by the software)"
        elif not tests:
            run_state = "NO TEST FOUND"
        else:
            bad = [t for t, o in tests if o == "failed"]
            skipped = [t for t, o in tests if o in ("skipped", "not run")]
            passed = len(tests) - len(bad) - len(skipped)
            run_state = f"{passed} of {len(tests)} tests passed" + (f"; failed: {', '.join(b for b in bad)}" if bad else "") \
                + (f"; {len(skipped)} skipped on this machine" if skipped else "")
        rows.append({**clause, "tests": tests, "run": run_state})
    return rows


def markdown(register, rows, when):
    out = ["# Aangan: self-evaluation against the Integrated EMR Directive 2081", "",
           f"Generated {when} by `tools/compliance_report.py` from Aangan's own automated tests.", "",
           f"Directive: {register['directive']}.", "", f"Copy read: {register['read_from']}", "",
           "Status words:", ""]
    out += [f"- **{LABEL[k]}**: {v}" for k, v in register["statuses"].items()]
    out += ["", "| Clause | Asks | Status | How Aangan meets it | Tests in this run | Still open |", "|---|---|---|---|---|---|"]
    esc = lambda s: s.replace("|", "/").replace("\n", " ")  # noqa: E731
    for r in rows:
        out.append(f"| {esc(r['where'])} | {esc(r['asks'])} | {LABEL[r['status']]} | {esc(r['aangan'])} | "
                   f"{esc(r['run'])} | {esc(r['gap'])} |")
    out += ["", "## Proving tests", ""]
    for r in rows:
        if r["tests"]:
            out.append(f"**{r['where']}**")
            out += [f"- {'✓' if o == 'passed' else o}: `{t}`" for t, o in r["tests"]]
            out.append("")
    out += ["Aangan records and shows; it adds no clinical interpretation or advice. This file is a record of what the "
            "software does, not a legal opinion."]
    return "\n".join(out) + "\n"


def docx_file(register, rows, when, path):
    import docx
    from docx.shared import Pt
    d = docx.Document()
    d.styles["Normal"].font.size = Pt(10)
    d.add_heading("Aangan: self-evaluation against the Integrated EMR Directive 2081", 1)
    d.add_paragraph(f"Generated {when} from Aangan's own automated tests (tools/compliance_report.py).")
    d.add_paragraph(f"Directive: {register['directive']}.")
    d.add_paragraph(f"Copy read: {register['read_from']}")
    for k, v in register["statuses"].items():
        p = d.add_paragraph(style="List Bullet")
        p.add_run(LABEL[k] + ": ").bold = True
        p.add_run(v)
    t = d.add_table(rows=1, cols=6)
    t.style = "Table Grid"
    for cell, h in zip(t.rows[0].cells, ("Clause", "Asks", "Status", "How Aangan meets it", "Tests in this run", "Still open")):
        cell.text = ""
        cell.paragraphs[0].add_run(h).bold = True
    for r in rows:
        cells = t.add_row().cells
        for cell, v in zip(cells, (r["where"], r["asks"], LABEL[r["status"]], r["aangan"], r["run"], r["gap"])):
            cell.text = v
    d.add_paragraph()
    d.add_paragraph("Aangan records and shows; it adds no clinical interpretation or advice. This file is a record of "
                    "what the software does, not a legal opinion.")
    d.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "compliance", "report.md"))
    ap.add_argument("--docx")
    a = ap.parse_args(argv)
    register = load()
    c = run()
    rows = results(register, c)
    when = datetime.date.today().isoformat()
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(markdown(register, rows, when))
    if a.docx:
        docx_file(register, rows, when, a.docx)
    failed = [r for r in rows if "failed" in r["run"] or r["run"] == "NO TEST FOUND"]
    print(f"{len(rows)} clauses; {len(c.tests)} tagged tests; written {a.out}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
