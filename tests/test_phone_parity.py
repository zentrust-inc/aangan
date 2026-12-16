"""The phone or notebook copy (clinic.abhilekh.org, answered by register/static/sw.js) and the clinic PC give the
same answers to the same requests, for the same made-up clinic. The copy runs in Node (tests/phone_copy.js)."""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from fixtures import make_jpg, seed_clinic
from register import db as dbm, documents, entries, mirror, server
from test_mirror import FakeDrive

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not installed")
HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(os.path.dirname(HERE), "register", "static")

# made-up patients only
EXTRA = [
    {"form": "first_visit", "date": "2024-02-02", "entered_by": "Test Nurse", "values": {
        "name": "Gita Karki", "national_id": "1234567890", "health_id": "HID-55-77", "mobile": "9841 123 456",
        "sex": "Female", "address_text": "Balaju", "chief_complaint": "headache and fever", "allergen": "penicillin",
        "assessment": "viral fever", "plan": "rest, fluids", "email": "gita@example.org"}},
    {"form": "first_visit", "date": "2024-03-03", "entered_by": "Test Nurse", "values": {
        "name": "राम बहादुर थापा", "mobile": "9812000099", "sex": "Male", "address_text": "गोंगबु",
        "chief_complaint": "खोकी", "family_history": "father diabetes"}},
    {"form": "first_visit", "date": "2024-04-04", "entered_by": "Test Nurse", "values": {
        "name": "Ram Bahadur Thapa", "mobile": "9812000098", "national_id": "9876543210", "sex": "Male",
        "address_text": "Gongabu", "hpi": "cough for two weeks"}},
]
QUERIES = ["sita", "Sita Devi", "gita", "karki", "1234567890", "123 456 7890", "123-456-7890", "9841123456",
           "9841 123 456", "123456", "9812", "राम", "ram bahadur", "thapa", "balaju", "gongabu", "गोंगबु", "headache",
           "fever", "खोकी", "cough", "diabetes", "metformin", "penicillin", "hba1c", "sugar", "glucose", "weight",
           "HID", "gita@example", "viral", "nurse", "zzz", ""]
TABS = ["", "patient", "diagnosis", "medication", "symptoms", "lab", "notes"]


@pytest.fixture(scope="module")
def both(tmp_path_factory):
    tmp = str(tmp_path_factory.mktemp("parity"))
    dbp = os.path.join(tmp, "Register", "register.db")
    os.makedirs(os.path.dirname(dbp))
    info = seed_clinic(dbp)
    docs_dir = os.path.join(os.path.dirname(dbp), "documents")
    con = dbm.connect(dbp)
    jpg = open(make_jpg(os.path.join(tmp, "p.jpg")), "rb").read()
    documents.add(con, docs_dir, {"patient_key": info["sita"]["key"], "doc_type": "Lab report",
                                  "date_written": "2022-03-09", "entered_by": "Test Nurse",
                                  "pages": [{"name": "p.jpg", "data": base64.b64encode(jpg).decode()}]})
    for spec in EXTRA:
        assert not entries.save(con, spec).get("errors")
    con.commit()
    con.close()
    drive = FakeDrive()
    res = mirror.sync(dbp, drive, server.patient,
                      lambda c, pid, d: server.mirror_files(c, pid, d, docs_dir), mirror.Status(),
                      search_fn=server.search_rows, api_fn=server.read_api_all)
    assert not res.get("error"), res
    key = mirror.load_key(os.path.dirname(dbp))
    index = os.path.join(tmp, "index.aan")
    with open(index, "wb") as f:
        f.write(next(v[1] for v in drive.files.values() if v[0] == "index.aan"))
    con = dbm.connect(dbp)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), docs_dir=docs_dir,
                                                                      db_path=dbp))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"

    def pc(item):
        path = item if isinstance(item, str) else item["path"]
        data = None if isinstance(item, str) else json.dumps(item["body"]).encode()
        req = urllib.request.Request(base + path, data=data,
                                     headers={"Content-Type": "application/json", "Origin": base} if data else {})
        try:
            r = urllib.request.urlopen(req)
            body, status = r.read(), r.status
        except urllib.error.HTTPError as e:
            body, status = e.read(), e.code
        return {"status": status, "body": json.loads(body)}

    def phone(items, actor="none"):
        done = subprocess.run([NODE, os.path.join(HERE, "phone_copy.js"), STATIC, index, key.hex(), actor,
                               json.dumps(items)], capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)

    yield {"pc": pc, "phone": phone, "con": con}
    httpd.shutdown()
    con.close()


def test_search_finds_the_same_on_the_phone_as_on_the_pc(both):
    paths = [f"/api/search?q={urllib.request.quote(q)}" + (f"&cat={t}" if t else "") for q in QUERIES for t in TABS]
    on_phone = both["phone"](paths)
    differ = [p for p in paths if both["pc"](p) != on_phone[p]]
    assert not differ, differ[:5]


def test_a_number_read_off_a_card_in_groups_is_found_on_both(both):
    for q in ("123 456 7890", "123-456-7890"):
        path = f"/api/search?q={urllib.request.quote(q)}"
        assert [r["name"] for r in both["pc"](path)["body"]] == ["Gita Karki"]
        assert [r["name"] for r in both["phone"]([path])[path]["body"]] == ["Gita Karki"]


def test_a_mobile_written_with_spaces_is_found_by_its_digits_on_both(both):
    path = "/api/search?q=9841123456"
    assert [r["name"] for r in both["pc"](path)["body"]] == ["Gita Karki"]
    assert [r["name"] for r in both["phone"]([path])[path]["body"]] == ["Gita Karki"]


def test_a_copy_from_an_older_pc_still_searches_lab_tests(tmp_path):
    """An older clinic PC sent no lab-test lines: the copy makes them from the lab values, as before."""
    script = tmp_path / "old.js"
    script.write_text("""
const fs = require("fs"), vm = require("vm"), ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), ctx);
const ix = {patients: {"1": {patient: {name: "Asha"}, labs: [{name: "HbA1c", code: "hba1c", unit: "%",
  values: {"2024-01-01": 7.2}}]}}, search: {"1": [["name", "Asha", 10, "asha", "as"]]}};
ix.lines = ctx.AS.build(ix);
process.stdout.write(JSON.stringify(ctx.AS.search(ix, "hba1c", "lab").map((r) => r.match_field)));
""")
    out = subprocess.run([NODE, str(script), os.path.join(STATIC, "remote", "search.js")], capture_output=True,
                         text=True, encoding="utf-8", timeout=60)
    assert json.loads(out.stdout) == ["Lab test"], out.stderr


def test_the_phone_answers_the_status_and_national_id_check_as_the_pc(both):
    paths = ["/api/status", "/api/national-id?n=1234567890", "/api/national-id?n=%E0%A5%A7%E0%A5%A8%E0%A5%A9%20456-7890",
             "/api/national-id?n=9876543210", "/api/national-id?n=12345", "/api/national-id?n="]
    on_phone = both["phone"](paths)
    pc_status, phone_status = both["pc"](paths[0])["body"], on_phone[paths[0]]["body"]
    assert {k: v for k, v in pc_status.items() if k != "mirror_synced_at"} == \
        {k: v for k, v in phone_status.items() if k != "synced_copy"}
    for path in paths[1:]:
        assert both["pc"](path) == on_phone[path], path
    assert [p["name"] for p in on_phone[paths[2]]["body"]["same"]] == ["Gita Karki"]  # Nepali digits, spaces, dashes
    key = both["con"].execute("SELECT key FROM patients WHERE name='Gita Karki'").fetchone()[0]
    own = f"/api/national-id?n=1234567890&key={key}"  # the patient's own number is not "another patient"
    assert both["pc"](own) == both["phone"]([own])[own] == {"status": 200, "body": {"same": []}}


def test_the_phone_asks_the_screens_python_for_medicine_names(both):
    on_phone = both["phone"](["/api/drugs?q=para", "/api/drugs?q=p"])
    assert on_phone["/api/drugs?q=para"]["body"] == [{"asked": "para"}]
    assert on_phone["/api/drugs?q=p"]["body"] == []


DEMO_BUILD = os.path.join(os.path.dirname(HERE), "register", "static", "demo", "build", "register.json")


def phone_python(messages, tmp_path, build=None):
    """The phone's Python worker (register/static/remote/report-worker.js), run in Node on the demo build."""
    path = tmp_path / "messages.json"
    path.write_text(json.dumps(messages), encoding="utf-8")
    done = subprocess.run([NODE, os.path.join(HERE, "phone_python.mjs"), os.path.dirname(HERE), str(path)] +
                          ([build] if build else []), capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


needs_demo_build = pytest.mark.skipif(not os.path.exists(DEMO_BUILD), reason="no demo build (npm install && npm run build)")


@needs_demo_build
def test_the_phones_python_suggests_the_same_medicines_as_the_pc(tmp_path):
    from register import dictionary as dic

    dic.load_drug_index(None)
    queries = ["para", "metf", "amlo", "ibu", "ome", "insulin", "ator 10", "x"]
    assert phone_python([{"type": "drugs", "q": q} for q in queries], tmp_path) == [dic.find_drugs(q) for q in queries]


# visits the clinic PC refuses, made up
BAD_VISITS = [
    {"form": "first_visit", "date": "2024-05-05", "entered_by": "Nurse", "values": {"name": "Test A", "weight": "abc"}},
    {"form": "first_visit", "date": "2024-05-05", "entered_by": "Nurse", "values": {"name": "Test B", "national_id": "12345"}},
    {"form": "first_visit", "date": "2024-13-45", "entered_by": "Nurse", "values": {"name": "Test C"}},
    {"form": "first_visit", "date": "2024-05-05", "entered_by": "Nurse", "values": {"name": "Test D", "weight": 9999}},
    {"form": "nope", "date": "2024-05-05", "entered_by": "Nurse", "values": {"name": "Test E"}},
]
GOOD_VISIT = {"form": "first_visit", "date": "2024-05-05", "entered_by": "Nurse",
              "values": {"name": "Test F", "weight": 61, "national_id": "५५५ ५५५-५५५५"}}


def copy_check(both, body):
    """What the phone's Python is asked, from what the copy holds: entries.check_visit's arguments."""
    form = both["pc"](f"/api/form/{body['form']}")
    return [body, form["body"] if form["status"] == 200 else None, both["pc"]("/api/concepts")["body"], None, False]


def test_the_phone_check_of_a_visit_gives_the_pcs_errors(both):
    from register import entries

    for body in BAD_VISITS:
        answer = both["pc"]({"path": "/api/encounter", "body": body})
        assert answer["status"] == 400 and answer["body"]["errors"]
        assert entries.check_visit(*copy_check(both, body)) == answer["body"]["errors"], body
    assert entries.check_visit(*copy_check(both, GOOD_VISIT)) == []
    # a visit being changed is checked against the form it was saved with
    pid = both["con"].execute("SELECT id FROM patients WHERE name='Sita Maharjan'").fetchone()[0]
    enc = next(e for e in both["pc"](f"/api/patient/{pid}")["body"]["encounters"] if e["form"] == "lab_report")
    reason = {"correction": {"kind": "entry_mistake", "reason": "typed in the wrong box"}}
    for body in ({"date": enc["date"], "entered_by": "Nurse", "values": {"hba1c": 6.9}},  # no reason given
                 {"date": enc["date"], "entered_by": "Nurse", "values": {"hba1c": "seven"}, **reason}):
        answer = both["pc"]({"path": f"/api/encounter/{enc['id']}", "body": body})
        assert answer["status"] == 400 and answer["body"]["errors"]
        args = copy_check(both, {**body, "form": enc["form"]})
        assert entries.check_visit(body, args[1], args[2], enc["form_schema"], True) == answer["body"]["errors"]
    good = {"date": enc["date"], "entered_by": "Nurse", "values": {"hba1c": 6.9}, **reason}
    assert entries.check_visit(good, args[1], args[2], enc["form_schema"], True) == []


def test_the_phone_asks_the_screens_python_to_check_a_visit_before_keeping_it(both):
    item = {"key": "visit", "path": "/api/encounter", "body": BAD_VISITS[0]}
    answer = both["phone"]([item])["visit"]
    assert answer == {"status": 400, "body": {"errors": ["checked first_visit with the form first_visit and true items"]}}


@needs_demo_build
def test_the_phones_python_checks_a_visit_as_the_pc(both, tmp_path):
    from register import entries

    bodies = BAD_VISITS + [GOOD_VISIT]
    expected = [entries.check_visit(*copy_check(both, body)) for body in bodies]
    assert phone_python([{"type": "check", "args": copy_check(both, body)} for body in bodies], tmp_path) == expected


def test_a_phone_without_python_still_answers_at_once_so_saving_goes_on(tmp_path):
    """No Python on the phone yet (not downloaded, or no internet the first time): every request still gets an answer
    straight away. A visit is then kept without the phone's check, and the clinic PC checks it at Sync."""
    messages = [{"type": "check", "args": [{"form": "lab_report", "date": "2026-12-16"}, None, {}, None, False]},
                {"type": "drugs", "q": "para"}, {"type": "report", "args": []}]
    answers = phone_python(messages, tmp_path, build=str(tmp_path / "no-build-here"))
    assert answers == [None, [], {"error": "The report could not be made from this copy."}]
