import datetime as dt
import json
import os
import sys
import threading
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import build_clinic  # noqa: E402
from register import bs, db, entries, importer, search, server  # noqa: E402
from register import dictionary as dic  # noqa: E402


@pytest.fixture()
def clinic(tmp_path):
    info = build_clinic(str(tmp_path), xls=False)
    dbp = str(tmp_path / "register.db")
    importer.run(dbp, info["patients_dir"], info["labs_dir"], progress=lambda m: None)
    info.update(db=db.connect(dbp), dbp=dbp)
    return info


NEW = {"form": "first_visit", "date": "2026-12-03", "entered_by": "Dr Test",
       "values": {"name": "Maya Gurung", "mobile": "9800000001", "tole": "Chabahil", "district": "Kathmandu",
                  "referred_by": "Ram Thapa", "weight": "72.5", "sbp": "128", "dbp": "82",
                  "glucose": {"value": "6.1", "unit": "mmol/L"}, "thirst": "Moderate", "life_empty": "Mild",
                  "other_info": "lost her husband last spring"},
       "rows": {"medicines": [{"medicine": "glycomet gp", "dose_morning": "1 after breakfast"},
                              {"medicine": "zenmet", "dose_evening": "2"}],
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
    # brand -> generic via the dictionary: Maya's Glycomet GP typed in the app, Sita's Glycomet in her Excel History
    assert set(names(con, "metformin", cat="medication")) == {"Maya Gurung", "Sita Maharjan"}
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
    bad["values"]["thirst"] = "Very"
    assert entries.save(con, bad)["errors"]


def test_edit_keeps_history_and_survives_reimport(clinic):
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
    # a visit for an Excel patient too
    key = con.execute("SELECT key FROM patients WHERE name='Kamala Tuladar'").fetchone()[0]
    r3 = entries.save(con, {"form": "follow_up", "date": "2026-12-01", "entered_by": "Dr Test", "patient_key": key,
                            "values": {"weight": "60", "rate_stress": "7", "poor_sleep": "Strong"}})
    assert not r3.get("errors"), r3
    con.close()
    importer.run(clinic["dbp"], clinic["patients_dir"], clinic["labs_dir"], progress=lambda m: None)
    con = db.connect(clinic["dbp"])
    assert names(con, "maya") == ["Maya Gurung"]
    w = con.execute("SELECT value_num FROM observations o JOIN patients p ON p.id=o.patient_id "
                    "WHERE p.name='Maya Gurung' AND code='weight'").fetchone()[0]
    assert w == 70
    assert names(con, "sleeping", cat="symptoms") == ["Kamala Tuladar"]
    # clinic numbers do not change on re-import
    before = dict(con.execute("SELECT key, clinic_id FROM registry").fetchall())
    con.close()
    importer.run(clinic["dbp"], clinic["patients_dir"], clinic["labs_dir"], progress=lambda m: None)
    con = db.connect(clinic["dbp"])
    assert dict(con.execute("SELECT key, clinic_id FROM registry").fetchall()) == before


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


def test_drug_lookup_clinic_list_first():
    dic.load_drug_index(None)
    hits = dic.find_drugs("glycomet")
    assert hits and hits[0]["generic"].startswith("metformin")
    assert dic.find_drugs("zenmet")[0]["intent"] == "restore"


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
    first["rows"]["medicines"] = [{"medicine": "Zenmet", "dose_pattern": "1-0-1", "food_timing": "After food"},
                                  {"medicine": "GLYCOMET 500 mg", "medicine_generic": "metformin hydrochloride",
                                   "dose_pattern": "1-0-0", "dose_unit": "tablet"}]
    pid = entries.save(con, first)["patient_id"]
    key = con.execute("SELECT key FROM patients WHERE id=?", (pid,)).fetchone()[0]
    t = entries.medicine_timeline(con, key)
    assert [m["medicine"] for m in t["now"]] == ["Zenmet", "GLYCOMET 500 mg"]
    assert t["now"][0]["intent"] == "restore" and t["now"][1]["class"] == "biguanide"
    # a follow-up with only vitals keeps the medicines going
    entries.save(con, {"form": "follow_up", "date": "2027-01-01", "entered_by": "Dr Test", "patient_key": key,
                       "values": {"weight": "71"}, "rows": {}})
    assert len(entries.medicine_timeline(con, key)["now"]) == 2
    entries.save(con, {"form": "follow_up", "date": "2027-02-01", "entered_by": "Dr Test", "patient_key": key, "values": {},
                       "rows": {"medicines": [
                           {"medicine": "Zenmet", "dose_pattern": "1-0-1", "medicine_stop": "2027-02-01",
                            "medicine_stop_reason": "Not needed any more"},
                           {"medicine": "GLYCOMET 500 mg", "medicine_generic": "metformin hydrochloride",
                            "dose_pattern": "1-0-1", "dose_unit": "tablet"}]}})
    t = entries.medicine_timeline(con, key)
    assert [m["medicine"] for m in t["now"]] == ["GLYCOMET 500 mg"] and t["now"][0]["since"] == "2026-12-03"
    kinds = {h["name"]: [e["kind"] for e in h["events"]] for h in t["history"]}
    assert kinds == {"Zenmet": ["started", "stopped"], "GLYCOMET 500 mg": ["started", "changed"]}
    assert names(con, "metformin", "medication")[0] == "Maya Gurung"


def test_history_medicines_categorised(clinic):
    from register import history_meds
    hm = history_meds.parse("2 Mar 2021 Glycomet 500 mg 1-0-1 after meals, zenmet 2 bd\nThyronorm 50 mcg stopped\n"
                            "came for review", importer._first_date)
    by = {h["written"].lower(): h for h in hm}
    assert by["glycomet"]["generic"] == "metformin" and by["glycomet"]["class"] == "biguanide"
    assert by["glycomet"]["dose"] == "500 mg 1-0-1 after meals" and by["glycomet"]["date"] == "2021-03-02"
    assert by["zenmet"]["intent"] == "restore" and by["zenmet"]["dose"] == "bd"
    assert by["thyronorm"]["kind"] == "stopped" and by["thyronorm"]["date_basis"] == "earlier line"
    con = clinic["db"]
    sita = con.execute("SELECT id, key FROM patients WHERE name='Sita Maharjan'").fetchone()
    t = entries.medicine_timeline(con, sita["key"], sita["id"])
    assert t["now"] == [] and t["excel"][0]["generic"] == "metformin"
    ev = t["history"][0]["events"][0]
    assert ev["source"] == "excel" and ev["date"] == "2021-03-02" and "500 mg" in ev["dose"]
    bik = con.execute("SELECT id, key FROM patients WHERE name='Bikram Shresta'").fetchone()
    assert entries.medicine_timeline(con, bik["key"], bik["id"])["history"][0]["events"][0]["kind"] == "stopped"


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
    entries.materialize_all(con)
    assert names(con, "bir hospital", "notes")[0] == "Sita Maharjan"
    d2 = documents.add(con, docs_dir, {**base, "replaces": d1, "note": "Bir Hospital OPD, clearer photo"})["document_id"]
    docs = documents.for_patient(con, sita["key"])
    assert [d["id"] for d in docs if not d["replaced_by"]] == [d2] and len(docs[0]["pages"]) == 2
    assert sum(len(f) for _, _, f in os.walk(docs_dir)) == 1  # the same photo is stored once
    assert documents.void(con, d2, "Dr Test", "wrong patient")["patient_key"] == sita["key"]
    assert [d["id"] for d in documents.for_patient(con, sita["key"])] == [d1]
    con.commit()
    importer.run(clinic["dbp"], clinic["patients_dir"], clinic["labs_dir"], progress=lambda m: None)
    con2 = db.connect(clinic["dbp"])
    assert len(documents.for_patient(con2, sita["key"])) == 1  # papers survive re-reading the Excel folders


def test_favourites_learn_from_use(clinic):
    con = clinic["db"]
    assert entries.favourites(con)[0]["uses"] == 0  # before use: medicines most named in History
    for name in ("Asha Rai", "Binu Rai"):
        v = json.loads(json.dumps(NEW))
        v["values"]["name"], v["values"]["mobile"] = name, None
        v["rows"]["medicines"] = [{"medicine": "Zenmet", "dose_pattern": "1-0-1", "food_timing": "After food"}]
        assert entries.save(con, v).get("patient_id")
    f = entries.favourites(con)[0]
    assert (f["medicine"], f["dose_pattern"], f["food_timing"], f["uses"]) == ("Zenmet", "1-0-1", "After food", 2)


def test_lab_reader_layouts():
    from register import lab_reader as L
    a = "Test Name Result Status Unit Bio. Ref. Range\nUric Acid\nMethod:Uricase Peroxidase\n5.4 N mg/dl 3.5-7.2\nTSH 3rd GEN\n6.20 H µIU/ml 0.35-5.50"
    assert L.read(a) == {"uric_acid": {"value": 5.4, "unit": "mg/dL", "flag": "N", "range": "3.5-7.2"},
                         "tsh": {"value": 6.2, "unit": "µIU/mL", "flag": "H", "range": "0.35-5.50"}}
    # a value printed in a unit that does not fit the test belongs to another test: left unread
    assert L.read("Test Name Result\nCreatinine\n26 U/L <40") == {}
    # layout B: the value comes before the name; reading forward would give HDL the uric acid value
    b = "Test\nResult\nUnits\n43.5\nmg/dl\nMale:35 - 55\nHDL CHOLESTEROL\nCHOD - POD\n5.2\nmg/dl\nMale: 3.4 - 7.0\nURIC ACID\nUricase /"
    got = L.read(b)
    assert got["hdl"]["value"] == 43.5 and got["uric_acid"]["value"] == 5.2
    assert L.read("Test Name\nGlucose Fasting\n5.5 mmol/l 3.9 - 5.6")["glucose"]["value"] == 99.0
    assert L.sample_date("Registered : 01/Sep/2025\nSample Collected : 05/Sep/2025 10:20AM") == "2025-09-05"


def test_story_so_far(tmp_path):
    from fixtures import make_workbook
    pdir, ldir = tmp_path / "p", tmp_path / "l"
    pdir.mkdir(); ldir.mkdir()
    hist = ("History:\nPost Hysterectomy\nLantus 24 units - 10 yr\nSitamet SR (Metformin 1000 mg/ Sitagliptin 50 mg) - BD - 18 yr\n"
            "Repace -H 50 mg - OD HS - 8 yr\nThyronorm 50 mcg OD - 6 months\nHTN - 9 yr\n26 June\nGluride 2 mg BD\n"
            "23 Sep\nDiscontinued Repace\n3 Jan\nRosuvas 10 mg OD started")
    make_workbook(str(pdir / "Gita Rai 60.xlsx"), "colB", {"name": "Gita Rai", "mobile": "9800000077", "t2d": "20 yr"},
                  [{"date": dt.date(2019, 6, 26), "hba1c": 9.1}, {"date": dt.date(2020, 1, 3), "hba1c": 8.0}], hist)
    dbp = str(tmp_path / "r.db")
    importer.run(dbp, str(pdir), str(ldir), progress=lambda m: None)
    con = db.connect(dbp)
    pid = con.execute("SELECT id FROM patients").fetchone()[0]
    st = server.patient(con, pid)["story"]
    rows = {r["key"]: r for r in st["rows"]}
    assert list(rows) == ["diabetes", "bp", "thyroid", "lipid"]
    dm = rows["diabetes"]
    assert dm["since"]["year"] == 1999 and dm["since"]["about"]          # first visit 2019 - "20 yr"
    assert dm["first_med"]["name"] == "Sitamet SR" and dm["first_med"]["year"] == 2001  # the longest one: 18 yr
    assert any(c["kind"] == "first written" and c["medicine"] == "Gluride" and c["date"] == "2019-06-26" for c in dm["changes"])
    assert rows["bp"]["since"]["year"] == 2010 and rows["bp"]["first_med"]["year"] == 2011
    assert any(c["kind"] == "stopped" and c["date"] == "2019-09-23" for c in rows["bp"]["changes"])
    assert rows["thyroid"]["first_med"]["year"] == 2018
    assert any(c["kind"] == "started" and c["date"] == "2020-01-03" for c in rows["lipid"]["changes"])  # year carried on
    assert st["before"] == ["Post Hysterectomy"]
    # a correction typed in the box wins, and is not counted as a visit
    key = con.execute("SELECT key FROM patients").fetchone()[0]
    n_before = con.execute("SELECT n_visits FROM patients").fetchone()[0]
    res = entries.save(con, {"form": "story", "patient_key": key, "date": "2026-12-03", "entered_by": "Dr Test",
                             "rows": {"conditions": [{"condition": "Type 2 diabetes", "condition_since": "1997",
                                                      "condition_first_med": "Glycomet", "condition_first_med_start": "1998"}]}})
    assert not res.get("errors")
    d = server.patient(con, pid)
    dm = next(r for r in d["story"]["rows"] if r["key"] == "diabetes")
    assert dm["since"]["year"] == 1997 and not dm["since"]["about"] and dm["first_med"]["name"] == "Glycomet"
    assert con.execute("SELECT n_visits FROM patients").fetchone()[0] == n_before and not d["encounters"]


def test_fix_visit_years():
    from register.excel_reader import fix_years
    D = dt.date
    # "23-Sep" typed later took the wrong year: the columns are in visit order, so it was 2019
    assert fix_years([D(2019, 6, 26), D(2020, 9, 23), D(2020, 1, 30), D(2020, 7, 27)]) == \
        [D(2019, 6, 26), D(2019, 9, 23), D(2020, 1, 30), D(2020, 7, 27)]
    assert fix_years([D(2019, 1, 1), D(2022, 1, 1)]) == [D(2019, 1, 1), D(2022, 1, 1)]  # in order: untouched
    assert fix_years([D(2021, 12, 5), D(2021, 1, 10)]) == [D(2021, 12, 5), D(2022, 1, 10)]  # first column kept


def test_criteria_match_the_sheet():
    from register.criteria import one_visit
    v = one_visit(dict(age=57, height=158, weight=89.1, waist=110, insulin=22.3, glucose=220, tg=98, hdl=29,
                       creatinine=0.8, alt=46, ast=47, hba1c=9.1, ggt=9.6), "F")
    # the sheet's own numbers for these values
    assert (v["homa_ir"], v["tg_hdl"], v["tyg"], v["aip"], v["bai"], v["lap"], v["whtr"], v["alt_ast"], v["eag"]) == \
        (12.11, 3.38, 4.99, 0.17, 37.39, 57.54, 0.7, 0.98, 214.47)
    assert round(v["fli"]) == 74 and round(v["bmi"]) == 36
    assert 80 < v["egfr"] < 90 and "upcr" not in v


def test_photo_inside_workbook(tmp_path):
    import io
    from PIL import Image
    from openpyxl.drawing.image import Image as XLImage
    import openpyxl
    from fixtures import make_workbook, to_xls
    from register import embedded_photos
    pdir, ldir = tmp_path / "p", tmp_path / "l"
    pdir.mkdir(); ldir.mkdir()
    path = make_workbook(str(pdir / "Hari Lama 50.xlsx"), "colB", {"name": "Hari Lama", "mobile": "9800000099"},
                         [{"date": dt.date(2022, 1, 5), "hba1c": 7.0}])
    buf = io.BytesIO()
    Image.new("RGB", (300, 400), (180, 120, 90)).save(buf, "JPEG")
    wb = openpyxl.load_workbook(path)
    wb.active.add_image(XLImage(io.BytesIO(buf.getvalue())), "AK2")
    wb.save(path)
    assert embedded_photos.images(path)[0][1] in ("jpg", "png")
    xls = to_xls(path)
    if xls:  # the same picture read back from the old .xls format
        imgs = embedded_photos.images(xls)
        assert imgs and Image.open(io.BytesIO(imgs[0][0])).size == (300, 400)
        os.remove(path)
    dbp = str(tmp_path / "r.db")
    importer.run(dbp, str(pdir), str(ldir), progress=lambda m: None)
    con = db.connect(dbp)
    photo = con.execute("SELECT id, path FROM photos").fetchone()
    assert photo and "#" in photo["path"]


def test_merged_signs_and_yearly_check(clinic):
    cs = dic.concepts()
    signs = [c for c in cs.values() if c["set"] == "zen_checklist"]
    assert len([c for c in signs if not c["replaced_by"]]) == 61
    assert {c["id"]: c["replaced_by"] for c in signs if c["replaced_by"]} == {
        "dry_mouth": "thirst", "must_go_my_way": "only_own_view", "always_complains": "negative_view",
        "fears_criticism": "worry_others_think", "sour_burps": "heartburn"}
    dims = {"physical", "emotional", "intellectual", "social", "spiritual", "occupational", "financial"}
    yearly = [c for c in cs.values() if c["set"] == "yearly_check"]
    assert len(yearly) == 10 and all(c["answers"] == ["Yes", "Sometimes", "No"] for c in yearly)
    assert all(c["dimension"] in dims for c in signs + yearly)
    for f in ("first_visit", "follow_up"):
        assert "yearly_check" in [s["set"] for s in dic.form(f)["sections"]]
    # an old answer on a merged item is still saved and found; the yearly answers are searchable
    con = clinic["db"]
    new = json.loads(json.dumps(NEW))
    new["values"].update({"dry_mouth": "Mild", "yc_money": "Sometimes", "yc_chest_pain": "No"})
    res = entries.save(con, new)
    assert not res.get("errors"), res
    assert names(con, "dry mouth", cat="symptoms") == ["Maya Gurung"]
    assert names(con, "affording medicines") == ["Maya Gurung"]


def test_no_medications_line_stops_everything(tmp_path):
    from fixtures import make_workbook
    pdir, ldir = tmp_path / "p", tmp_path / "l"
    pdir.mkdir(); ldir.mkdir()
    hist = ("History:\nGlyfall ER 500mg -OD - 1 yr\nVegamin (Vit B12) 1500 mg - OD\nHypolyp 10 mg - OD HS - 6 m\n"
            "25 Feb 2020\nGlyfall ER 500mg -OD\n24 April 2020\nCalled for zenmet will come today\n1 June 2020\n"
            "No medications\n23 Sep 2020\nNon diabetic")
    make_workbook(str(pdir / "Mani Test 50.xlsx"), "colB", {"name": "Mani Test", "mobile": "9800000088", "t2d": "1 yr"},
                  [{"date": dt.date(2020, 2, 24), "hba1c": 8.6}, {"date": dt.date(2024, 7, 25), "hba1c": 7.0}], hist)
    dbp = str(tmp_path / "r.db")
    importer.run(dbp, str(pdir), str(ldir), progress=lambda m: None)
    con = db.connect(dbp)
    pid = con.execute("SELECT id FROM patients").fetchone()[0]
    d = server.patient(con, pid)
    m = d["medicines"]
    assert m["excel"] == [] and m["stopped_all"]["date"] == "2020-06-01"
    glyfall = next(h for h in m["history"] if h["name"] == "Glyfall")
    assert glyfall["events"][-1]["kind"] == "stopped" and glyfall["events"][-1]["date"] == "2020-06-01"
    dm = next(r for r in d["story"]["rows"] if r["key"] == "diabetes")
    assert dm["now"] == [] and "No medications" in dm["now_basis"]
    assert any(c["kind"] == "stopped" and c["medicine"] == "Glyfall" for c in dm["changes"])
    # a name on neither list is still shown, marked as not found
    hyp = next(h for h in m["history"] if h["name"] == "Hypolyp")
    assert hyp["intent"] == "name not found"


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


def test_four_pillars_replace_the_signs(clinic):
    # the clinic form asks the Four Pillars now (decided 5 Dec 2026); the 61 signs stay in the dictionary for old visits
    from register import pillars
    for f in ("first_visit", "follow_up"):
        sets = [s["set"] for s in dic.form(f)["sections"]]
        assert "four_pillars" in sets and "zen_checklist" not in sets
    B = pillars.bank()
    assert len(B["questions"]) == 12 and B["questions"][0]["core"]["ne"]
    fp = [c for c in dic.concepts().values() if c["set"] == "four_pillars"]
    assert len(fp) == 12 * 3 + 4
    con = clinic["db"]
    new = json.loads(json.dumps(NEW))
    new["values"].update({"fp_A1": "3", "fp_A1_follow": "I had more time to think | Something else", "fp_A1_other": "festival week",
                          "fp_C2": "Not applicable", "fp_note_aahar": "SAMPLE: food is a family matter"})
    res = entries.save(con, new)
    assert not res.get("errors"), res
    assert names(con, "festival week") == ["Maya Gurung"]                     # their own words are searchable
    # the list follows the score: one for 1-2 and 4-5, up to three for 3; lone choices stand alone; no list without a number
    bad = [({"fp_A1": "2", "fp_A1_follow": "What was already available | What I could afford"}, "choose one"),
           ({"fp_A1": "4", "fp_A1_follow": "I had more time to think"}, "not on the list"),
           ({"fp_A1": "3", "fp_A1_follow": "I’m not sure | I had more time to think"}, "stands alone"),
           ({"fp_A1_follow": "What I could afford"}, "choose 1 to 5 first"),
           ({"fp_C2": "Not applicable", "fp_C2_follow": "Time, money, or effort"}, "choose 1 to 5 first"),
           ({"fp_A1": "2", "fp_A1_follow": "What I could afford", "fp_A1_other": "x"}, "Something else")]
    for vals, msg in bad:
        n = json.loads(json.dumps(NEW)); n["values"].update(vals)
        r = entries.save(con, n)
        assert r.get("errors") and msg in r["errors"][0], (vals, r)


def test_editing_an_old_visit_keeps_its_signs(clinic):
    con = clinic["db"]
    res = entries.save(con, json.loads(json.dumps(NEW)))                      # NEW has two of the old signs
    eid = res["encounter_id"]
    edit = json.loads(json.dumps(NEW)); edit["values"]["weight"] = "71"
    for k in ("thirst", "life_empty"):
        edit["values"].pop(k)                                                 # the form no longer shows them
    assert not entries.save(con, edit, encounter_id=eid).get("errors")
    kept = {r["concept"] for r in con.execute("SELECT concept FROM entries WHERE encounter_id=? AND voided=0", (eid,))}
    assert {"thirst", "life_empty"} <= kept
