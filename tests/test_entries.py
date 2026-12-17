import datetime as dt
import json
import os
import sys
import threading
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import seed_clinic  # noqa: E402
from register import bs, db, entries, search, server  # noqa: E402
from register import dictionary as dic  # noqa: E402


@pytest.fixture()
def clinic(tmp_path):
    dbp = str(tmp_path / "register.db")
    info = seed_clinic(dbp)
    info.update(db=db.connect(dbp), dbp=dbp)
    return info


NEW = {"form": "first_visit", "date": "2026-12-03", "entered_by": "Dr Test",
       "values": {"name": "Maya Gurung", "mobile": "9800000001", "tole": "Chabahil", "district": "Kathmandu",
                  "referred_by": "Ram Thapa", "weight": "72.5", "sbp": "128", "dbp": "82",
                  "glucose": {"value": "6.1", "unit": "mmol/L"}, "chief_complaint": "Thirsty all the time",
                  "other_info": "lost her husband last spring"},
       "rows": {"medicines": [{"medicine": "metformin", "dose_morning": "1 after breakfast"},
                              {"medicine": "amlodipine", "dose_evening": "1"}],
                "conditions": [{"condition": "High blood pressure", "condition_since": "45"}]}}


def names(con, q, cat=None):
    return [r["name"] for r in search.search(con, q, cat=cat)]


def test_new_patient_searchable_everywhere(clinic):
    con = clinic["db"]
    res = entries.save(con, json.loads(json.dumps(NEW)))
    assert not res.get("errors"), res
    p = con.execute("SELECT * FROM patients WHERE key=?", (res["patient_key"],)).fetchone()
    assert p["name"] == "Maya Gurung" and p["n_visits"] == 1
    assert names(con, "maya") == ["Maya Gurung"]
    assert names(con, "chabahil") == ["Maya Gurung"]
    assert names(con, "ram thapa")[0] == "Maya Gurung"
    assert names(con, "biguanide", cat="medication") == ["Maya Gurung"]     # found by the medicine's class too
    assert names(con, "thirsty", cat="symptoms") == ["Maya Gurung"]
    assert names(con, "husband") == ["Maya Gurung"]
    assert names(con, "maya", cat="medication") == []                        # a tab needs a hit of its kind
    glucose = con.execute("SELECT value_num FROM observations WHERE patient_id=? AND code='glucose'", (p["id"],)).fetchone()
    assert round(glucose[0]) == 110                                          # 6.1 mmol/L stored as mg/dL
    cid = con.execute("SELECT clinic_id FROM registry WHERE key=?", (res["patient_key"],)).fetchone()[0]
    assert names(con, cid) == ["Maya Gurung"]


def test_typo_guard_and_required(clinic):
    con = clinic["db"]
    bad = json.loads(json.dumps(NEW))
    bad["values"]["weight"] = "725"
    assert "typing mistake" in entries.save(con, bad)["errors"][0]
    bad = json.loads(json.dumps(NEW))
    bad["entered_by"] = ""
    assert entries.save(con, bad)["errors"]
    bad = json.loads(json.dumps(NEW))
    bad["values"]["smoking"] = "Very"
    assert entries.save(con, bad)["errors"]


def test_edit_keeps_history(clinic):
    con = clinic["db"]
    res = entries.save(con, json.loads(json.dumps(NEW)))
    edit = json.loads(json.dumps(NEW))
    edit["values"]["weight"] = "70"
    edit["entered_by"] = "Dr Other"
    r2 = entries.save(con, edit, encounter_id=res["encounter_id"])
    assert not r2.get("errors")
    changes = entries.history_of_changes(con, res["patient_key"])
    assert any(c["concept"] == "weight" and c["value"] == "72.5" and c["new_value"] == "70.0" and c["voided_by"] == "Dr Other"
               for c in changes)
    w = con.execute("SELECT value_num FROM observations o JOIN patients p ON p.id=o.patient_id "
                    "WHERE p.name='Maya Gurung' AND code='weight'").fetchone()[0]
    assert w == 70
    # a follow-up for a patient registered earlier
    key = con.execute("SELECT key FROM patients WHERE name='Kamala Tuladar'").fetchone()[0]
    r3 = entries.save(con, {"form": "follow_up", "date": "2026-12-01", "entered_by": "Dr Test", "patient_key": key,
                            "values": {"weight": "60", "chief_complaint": "Poor sleeping"}})
    assert not r3.get("errors"), r3
    assert names(con, "sleeping", cat="symptoms") == ["Kamala Tuladar"]
    p = con.execute("SELECT n_visits, first_visit, last_visit FROM patients WHERE key=?", (key,)).fetchone()
    assert tuple(p) == (2, "2023-08-08", "2026-12-01")


def test_lab_values_are_searched_under_lab_test(clinic):
    con = clinic["db"]
    assert names(con, "hba1c", cat="lab") and set(names(con, "creatinine", cat="lab")) == {"Sita Maharjan", "Kamala Tuladar"}
    line = con.execute("SELECT display FROM search WHERE field='lab test' AND display LIKE 'HbA1c%' AND patient_id="
                       "(SELECT id FROM patients WHERE name='Sita Maharjan')").fetchone()[0]
    assert "7.2" in line and "2022-03-09" in line                           # the latest value, with its date
    assert names(con, "tsh", cat="lab") == ["Bikram Shresta"]


def test_void_visit(clinic):
    con = clinic["db"]
    res = entries.save(con, json.loads(json.dumps(NEW)))
    entries.void_encounter(con, res["encounter_id"], "Dr Test", "entered for the wrong person")
    assert entries.encounters_for(con, res["patient_key"]) == []
    assert con.execute("SELECT COUNT(*) FROM entries").fetchone()[0] > 0  # nothing deleted


def test_bs_dates():
    assert bs.to_bs(dt.date(2024, 4, 13)) == (2081, 1, 1)
    assert bs.to_ad(2081, 1, 1) == dt.date(2024, 4, 13)
    for d in (dt.date(1990, 1, 1), dt.date(2026, 12, 3), dt.date(2035, 7, 16)):
        assert bs.to_ad(*bs.to_bs(d)) == d


def test_backup(clinic, tmp_path):
    made = server.backup(clinic["dbp"], [str(tmp_path / "b1")])
    assert len(made) == 1 and os.path.getsize(made[0]) > 0
    assert server.backup(clinic["dbp"], [str(tmp_path / "b1")]) == []  # once a day


def test_drug_lookup_common_list_first():
    dic.load_drug_index(None)
    hits = dic.find_drugs("metf")
    assert hits and hits[0]["generic"] == "metformin" and hits[0]["system"] == "common list"
    assert dic.find_drugs("amlo")[0]["class"] == "calcium channel blocker"


def test_common_medicine_list_is_generic():
    import csv
    path = os.path.join(os.path.dirname(__file__), "..", "register", "dictionary", "medicines.csv")
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    assert list(rows[0]) == ["as written", "generic", "class", "intent", "atc"]   # no counts from any clinic's notes
    assert all(r["as written"] == r["generic"] for r in rows)                      # generic names only, no brands


def test_post_requires_local_origin(clinic):
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(clinic["db"], threading.Lock()))
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    body = json.dumps(NEW).encode()

    def post(origin):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/encounter", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Origin": origin})
        try:
            return urllib.request.urlopen(req).status
        except urllib.error.HTTPError as e:
            return e.code

    assert post("http://evil.example") == 403
    assert post(f"http://127.0.0.1:{port}") == 200
    srv.shutdown()


def test_page_script_parses(tmp_path):
    """The page's JavaScript must at least parse (catches typos in the screens)."""
    import re, shutil, subprocess
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("node not installed")
    html = open(os.path.join(os.path.dirname(__file__), "..", "register", "static", "index.html"), encoding="utf-8").read()
    js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    f = tmp_path / "page.mjs"
    f.write_text(js, encoding="utf-8")
    r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_places_and_toles():
    assert len(dic.places()) == 753
    tree = dic.places_tree()
    assert len(tree) == 7 and sum(len(p["d"]) for p in tree) == 77
    ktm = next(d for p in tree for d in p["d"] if d["d"] == "Kathmandu")
    assert any(m[0] == "Kathmandu Metropolitan City" and m[2] == 32 for m in ktm["m"])
    assert dic.place_ne("district", "Kathmandu") == "काठमाडौँ"
    toles = dict(dic.tole_suggestions(["Kalimati", "Bhaktapur", "Koteshwor-32, ktm", "Kalimati, Kathmandu"], ["Chabahil"]))
    assert toles == {"Kalimati": 2, "Koteshwor": 1, "Chabahil": 1}


def test_medicines_now_and_over_time(clinic):
    con = clinic["db"]
    first = json.loads(json.dumps(NEW))
    first["rows"]["medicines"] = [{"medicine": "Amlodipine", "dose_pattern": "1-0-1", "food_timing": "After food"},
                                  {"medicine": "GLYCOMET 500 mg", "medicine_generic": "metformin hydrochloride",
                                   "dose_pattern": "1-0-0", "dose_unit": "tablet"}]
    pid = entries.save(con, first)["patient_id"]
    key = con.execute("SELECT key FROM patients WHERE id=?", (pid,)).fetchone()[0]
    t = entries.medicine_timeline(con, key)
    assert [m["medicine"] for m in t["now"]] == ["Amlodipine", "GLYCOMET 500 mg"]
    assert t["now"][0]["class"] == "calcium channel blocker" and t["now"][1]["class"] == "biguanide"
    # a follow-up with only vitals keeps the medicines going
    entries.save(con, {"form": "follow_up", "date": "2027-01-01", "entered_by": "Dr Test", "patient_key": key,
                       "values": {"weight": "71"}, "rows": {}})
    assert len(entries.medicine_timeline(con, key)["now"]) == 2
    entries.save(con, {"form": "follow_up", "date": "2027-02-01", "entered_by": "Dr Test", "patient_key": key, "values": {},
                       "rows": {"medicines": [
                           {"medicine": "Amlodipine", "dose_pattern": "1-0-1", "medicine_stop": "2027-02-01",
                            "medicine_stop_reason": "Not needed any more"},
                           {"medicine": "GLYCOMET 500 mg", "medicine_generic": "metformin hydrochloride",
                            "dose_pattern": "1-0-1", "dose_unit": "tablet"}]}})
    t = entries.medicine_timeline(con, key)
    assert [m["medicine"] for m in t["now"]] == ["GLYCOMET 500 mg"] and t["now"][0]["since"] == "2026-12-03"
    kinds = {h["name"]: [e["kind"] for e in h["events"]] for h in t["history"]}
    assert kinds == {"Amlodipine": ["started", "stopped"], "GLYCOMET 500 mg": ["started", "changed"]}
    assert names(con, "metformin", "medication")[0] == "Maya Gurung"


def test_documents_add_replace_remove(clinic, tmp_path):
    import base64
    from fixtures import make_jpg
    from register import documents
    con = clinic["db"]
    docs_dir = str(tmp_path / "documents")
    sita = con.execute("SELECT id, key FROM patients WHERE name='Sita Maharjan'").fetchone()
    jpg = open(make_jpg(str(tmp_path / "p.jpg")), "rb").read()
    page = {"name": "p.jpg", "data": base64.b64encode(jpg).decode()}
    base = {"patient_key": sita["key"], "doc_type": "Prescription / OPD note", "date_written": "2026-11-30",
            "note": "Bir Hospital OPD", "entered_by": "Dr Test", "pages": [page, page]}
    assert documents.add(con, docs_dir, {**base, "pages": [{"name": "x.exe", "data": base64.b64encode(b"MZ...").decode()}]})["errors"]
    d1 = documents.add(con, docs_dir, base)["document_id"]
    entries.materialize(con, sita["key"])
    assert names(con, "bir hospital", "notes")[0] == "Sita Maharjan"
    d2 = documents.add(con, docs_dir, {**base, "replaces": d1, "note": "Bir Hospital OPD, clearer photo"})["document_id"]
    docs = documents.for_patient(con, sita["key"])
    assert [d["id"] for d in docs if not d["replaced_by"]] == [d2] and len(docs[0]["pages"]) == 2
    assert sum(len(f) for _, _, f in os.walk(docs_dir)) == 1  # the same photo is stored once
    assert documents.void(con, d2, "Dr Test", "wrong patient")["patient_key"] == sita["key"]
    assert [d["id"] for d in documents.for_patient(con, sita["key"])] == [d1]


def test_favourites_learn_from_use(clinic):
    con = clinic["db"]
    assert entries.favourites(con) == []  # nothing until a prescription has been written twice
    for name in ("Asha Rai", "Binu Rai"):
        v = json.loads(json.dumps(NEW))
        v["values"]["name"], v["values"]["mobile"] = name, None
        v["rows"]["medicines"] = [{"medicine": "Amlodipine", "dose_pattern": "1-0-1", "food_timing": "After food"}]
        assert entries.save(con, v).get("patient_id")
    f = entries.favourites(con)[0]
    assert (f["medicine"], f["dose_pattern"], f["food_timing"], f["uses"]) == ("Amlodipine", "1-0-1", "After food", 2)


def test_story_so_far(clinic):
    """Made from what was typed: the Conditions part of the first visit, the medicines, and corrections."""
    con = clinic["db"]
    v = json.loads(json.dumps(NEW))
    v["rows"]["conditions"] = [{"condition": "Type 2 diabetes", "condition_since": "20 yr",
                                "condition_first_med": "Metformin", "condition_first_med_start": "2008"}]
    v["rows"]["medicines"] = [{"medicine": "metformin", "dose_pattern": "1-0-1"}, {"medicine": "atorvastatin", "dose_pattern": "0-0-1"}]
    res = entries.save(con, v)
    pid = res["patient_id"]
    st = server.patient(con, pid)["story"]
    rows = {r["key"]: r for r in st["rows"]}
    assert list(rows) == ["diabetes", "lipid"]
    dm = rows["diabetes"]
    assert dm["since"]["year"] == 2006 and dm["since"]["about"]              # visit 2026 - "20 yr"
    assert dm["first_med"]["name"] == "Metformin" and dm["first_med"]["year"] == 2008 and not dm["first_med"]["about"]
    assert [m["medicine"] for m in dm["now"]] == ["metformin"] and dm["now_basis"] == "latest visit in Aangan"
    assert [m["medicine"] for m in rows["lipid"]["now"]] == ["atorvastatin"]
    # a correction typed in the box wins, and is not counted as a visit
    n_before = con.execute("SELECT n_visits FROM patients WHERE id=?", (pid,)).fetchone()[0]
    r2 = entries.save(con, {"form": "story", "patient_key": res["patient_key"], "date": "2026-12-03", "entered_by": "Dr Test",
                            "rows": {"conditions": [{"condition": "Type 2 diabetes", "condition_since": "1997"}]}})
    assert not r2.get("errors")
    d = server.patient(con, pid)
    dm = next(r for r in d["story"]["rows"] if r["key"] == "diabetes")
    assert dm["since"]["year"] == 1997 and not dm["since"]["about"]
    assert con.execute("SELECT n_visits FROM patients WHERE id=?", (pid,)).fetchone()[0] == n_before
    assert len(d["encounters"]) == 1


def test_drug_list_strengths_checked():
    rows = [dict(brand=b, generic="glimepiride", strength=s, form="tablet", system="allopathic", maker=mk,
                 _k=b.lower(), _g="glimepiride", strength_note="", atc="")
            for b, s, mk in [("Amaryl", "1 mg", "a"), ("Gp", "1 mg", "b"), ("Zoryl", "1 mg", "c"), ("Glimp", "1 mg", "d"),
                             ("Gluride", "10 mg", "q"), ("Glufake", "40 mg", "z")]]
    rows.append(dict(brand="Glycomet-GP", generic="metformin + glimepiride", strength="0.5 mg", form="tablet",
                     system="allopathic", maker="u", _k="glycometgp", _g="x", strength_note="", atc=""))
    dic.check_strengths(rows)
    by = {r["brand"]: r for r in rows}
    assert by["Gluride"]["strength"] == "1 mg" and "10 mg" in by["Gluride"]["strength_note"]   # decimal point lost
    assert by["Glufake"]["strength"] == "" and "largest" in by["Glufake"]["strength_note"]      # above 8 mg
    assert by["Amaryl"]["strength"] == "1 mg" and by["Glycomet-GP"]["strength"] == ""          # combination: no single number


def test_medicine_history_with_dates(clinic):
    """First visit: medicines taken for decades, year-only dates, taken twice, still taking."""
    con = clinic["db"]
    p = json.loads(json.dumps(NEW))
    p["rows"]["medicines"] = [
        {"medicine": "glycomet", "medicine_start": "1998", "medicine_stop": "2004", "medicine_stop_reason": "Side effect",
         "medicine_source": "Told by the patient"},
        {"medicine": "glycomet", "medicine_start": "2010-03-01", "medicine_stop": "2015", "medicine_source": "Seen on a prescription or report"},
        {"medicine": "thyronorm", "medicine_start": "2005", "medicine_source": "Told by the patient"}]
    res = entries.save(con, p)
    assert not res.get("errors"), res
    pid = con.execute("SELECT id FROM patients WHERE key=?", (res["patient_key"],)).fetchone()[0]
    m = entries.medicine_timeline(con, res["patient_key"])
    assert [x["medicine"].lower() for x in m["now"]] == ["thyronorm"]
    ev = next(h for h in m["history"] if h["name"].lower() == "glycomet")["events"]
    assert [(e["date"], e["kind"]) for e in ev] == [("1998", "started"), ("2004", "stopped"), ("2010-03-01", "started"), ("2015", "stopped")]
    assert "Seen on a prescription" in ev[2]["note"]


def test_editing_an_old_visit_keeps_answers_the_form_no_longer_asks(clinic):
    con = clinic["db"]
    res = entries.save(con, json.loads(json.dumps(NEW)))                      # NEW answers "Other information", not on the form
    eid = res["encounter_id"]
    edit = json.loads(json.dumps(NEW)); edit["values"]["weight"] = "71"
    edit["values"].pop("other_info")                                          # the form does not show it
    assert not entries.save(con, edit, encounter_id=eid).get("errors")
    kept = {r["concept"] for r in con.execute("SELECT concept FROM entries WHERE encounter_id=? AND voided=0", (eid,))}
    assert "other_info" in kept


def test_the_whole_nepal_medicine_list_ships_with_aangan():
    """Every install finds registered brands, with no drug_index setting and no Drive folder."""
    n = dic.load_drug_index(None)
    assert n > 20000
    hits = [h for h in dic.find_drugs("glycomet") if h["system"] == "allopathic"]
    assert hits and all(h["generic"].startswith("metformin") for h in hits if h["brand"].upper() == "GLYCOMET")
    assert {"500 mg", "850 mg"} <= {h["strength"] for h in hits if h["brand"].upper() == "GLYCOMET"}
    assert dic.load_drug_index("no/such/file.zip") == n  # a missing setting falls back to the shipped list
    assert any(d["valid"] for d in dic._DRUGS)  # DDA writes "yes" for a current registration


def test_demo_medicine_box_finds_registered_brands(tmp_path):
    import json
    from register import demo
    dic._DRUGS = None
    s = demo.open_demo(str(tmp_path))
    found = json.loads(s.handle("GET", "/api/drugs?q=glycomet")["body"])
    assert any(h["brand"].upper() == "GLYCOMET" for h in found)


def _excel_patient(con):
    """A patient as the earlier register's Excel import left them: the details in the patients row, two visits of
    lab values from the workbook (source_id is the workbook), and search rows only the import made."""
    key = "sample excel patient|0000001"
    pid = con.execute(
        "INSERT INTO patients(key, name, phones, sex, first_visit, last_visit, n_visits) VALUES (?,?,?,?,?,?,?)",
        (key, "Sample Excel Patient", "9800000099", "F", "2020-02-24", "2024-07-25", 2)).lastrowid
    con.executemany("INSERT INTO observations VALUES (?,?,?,?,?,?,?)",
                    [(pid, "2020-02-24", "hba1c", 7.1, None, "%", 5), (pid, "2024-07-25", "hba1c", 6.4, None, "%", 5)])
    con.executemany("INSERT INTO search(patient_id, field, display, weight, raw, skel) VALUES (?,?,?,?,?,?)",
                    [(pid, "name", "Sample Excel Patient", 10, "sample excel patient", "sampl exel patint"),
                     (pid, "history", "SAMPLE walks every morning", 3, "sample walks every morning", "sampl walks every morning")])
    con.commit()
    return key, pid


def test_a_visit_added_for_an_excel_patient_counts_and_keeps_the_excel_history(clinic):
    con = clinic["db"]
    key, pid = _excel_patient(con)
    res = entries.save(con, {"form": "vitals_only", "date": "2026-12-17", "entered_by": "Dr Test", "patient_key": key,
                             "values": {"height": "150", "weight": "61"}})
    assert not res.get("errors"), res
    assert res["patient_id"] == pid
    p = con.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    assert (p["n_visits"], p["first_visit"], p["last_visit"]) == (3, "2020-02-24", "2026-12-17")
    assert p["name"] == "Sample Excel Patient" and p["phones"] == "9800000099"  # the import's details stay
    obs = {(o["date"], o["code"]) for o in con.execute("SELECT date, code FROM observations WHERE patient_id=?", (pid,))}
    assert {("2020-02-24", "hba1c"), ("2024-07-25", "hba1c"), ("2026-12-17", "weight"), ("2026-12-17", "height")} <= obs
    page = server.patient(con, pid)
    assert page["dates"] == ["2020-02-24", "2024-07-25", "2026-12-17"]
    assert [e["date"] for e in page["encounters"]] == ["2026-12-17"]
    assert names(con, "Sample Excel") == ["Sample Excel Patient"]
    assert names(con, "walks morning") == ["Sample Excel Patient"]  # the History note line is still searched
    # a second visit, then removing it, keeps the Excel visits as they were
    later = entries.save(con, {"form": "vitals_only", "date": "2026-12-18", "entered_by": "Dr Test", "patient_key": key,
                               "values": {"weight": "60"}})
    entries.void_encounter(con, later["encounter_id"], "Dr Test", "typed on the wrong patient")
    p = con.execute("SELECT n_visits, last_visit FROM patients WHERE id=?", (pid,)).fetchone()
    assert (p["n_visits"], p["last_visit"]) == (3, "2026-12-17")
    assert con.execute("SELECT COUNT(*) FROM observations WHERE patient_id=? AND source_id=5", (pid,)).fetchone()[0] == 2


def test_starting_aangan_brings_old_visit_counts_up_to_date(clinic):
    con = clinic["db"]
    key, pid = _excel_patient(con)
    entries.save(con, {"form": "vitals_only", "date": "2026-12-17", "entered_by": "Dr Test", "patient_key": key,
                       "values": {"weight": "61"}})
    con.execute("UPDATE patients SET n_visits=2, last_visit='2024-07-25' WHERE id=?", (pid,))  # as 1.2.2 left it
    con.commit()
    assert entries.refresh_imported(con) == 1
    p = con.execute("SELECT n_visits, last_visit FROM patients WHERE id=?", (pid,)).fetchone()
    assert (p["n_visits"], p["last_visit"]) == (3, "2026-12-17")
    assert entries.refresh_imported(con) == 0  # nothing more to change the next time
    assert names(con, "Sample Excel") == ["Sample Excel Patient"]
