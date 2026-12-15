"""The live demo (register/demo.py): the made-up clinic, answered by the clinic PC's own request handler."""
import hashlib
import json

from register import demo


def test_demo_clinic_opens_and_answers(tmp_path):
    s = demo.open_demo(str(tmp_path))
    found = json.loads(s.handle("GET", "/api/search?q=sita")["body"])
    assert [r["name"] for r in found] == ["Sita Maharjan"]
    page = json.loads(s.handle("GET", f"/api/patient/{found[0]['id']}")["body"])
    assert [m["medicine"] for m in page["medicines"]["now"]] == ["Metformin 500 mg tablet", "Amlodipine 5 mg tablet"]
    pg = page["documents"][0]["pages"][0]["id"]
    r = s.handle("GET", f"/page/{pg}")
    assert r["status"] == 200 and r["type"] == "application/pdf" and b"SAMPLE" in r["body"]


def test_demo_saves_and_keeps(tmp_path):
    s = demo.open_demo(str(tmp_path))
    key = json.loads(s.handle("GET", "/api/patient/1")["body"])["patient"]["key"]
    r = s.handle("POST", "/api/encounter", json.dumps({"form": "vitals_only", "patient_key": key, "entered_by": "Demo Doctor",
                                                      "values": {"weight": 62}}))
    assert r["status"] == 200, r
    again = demo.open_demo(str(tmp_path))            # the browser keeps the folder; the clinic is not made twice
    assert len(json.loads(again.handle("GET", "/api/search?q=sita")["body"])) == 1
    assert len(json.loads(again.handle("GET", "/api/patient/1")["body"])["encounters"]) == 7


def test_demo_owner_pin_opens_forms(tmp_path):
    s = demo.open_demo(str(tmp_path))
    assert s.handle("POST", "/api/admin/login", json.dumps({"pin": "000000"}))["status"] == 400
    tok = json.loads(s.handle("POST", "/api/admin/login", json.dumps({"pin": demo.OWNER_PIN}))["body"])["token"]
    r = s.handle("GET", "/api/admin/forms", headers={"X-Admin-Token": tok})
    assert r["status"] == 200 and json.loads(r["body"])


def test_every_demo_person_is_made_up_and_stamped():
    for p in demo.PATIENTS:
        assert p["first"][1]["mobile"].startswith("98000000") if p["first"][1].get("mobile") else True
        for _d, vals, *_ in [p["first"]] + p["visits"]:
            if "assessment" in vals:
                assert vals["assessment"].startswith("SAMPLE")


def test_python_pbkdf2_matches_openssl():
    assert demo._pbkdf2_hmac("sha256", b"123456", b"salt", 50).hex() == hashlib.pbkdf2_hmac("sha256", b"123456", b"salt", 50).hex()


def test_demo_owner_sees_the_usual_forms_to_add(tmp_path):
    s = demo.open_demo(str(tmp_path))
    tok = json.loads(s.handle("POST", "/api/admin/login", json.dumps({"pin": demo.OWNER_PIN}))["body"])["token"]
    r = s.handle("GET", "/api/admin/builder", headers={"X-Admin-Token": tok})
    assert r["status"] == 200, r
    labels = [t["label_en"] for t in json.loads(r["body"])["templates"]]
    assert labels == ["Diabetes symptoms checklist", "Discharge summary (Schedule 6)",
                      "Emergency service register (HMIS 8.3)", "Family history",
                      "Feedback referral slip (Referral Directive 2081, Annex 3)", "Follow-up visit",
                      "Habits checklist", "New patient", "Referral slip (Referral Directive 2081, Annex 2)",
                      "Symptoms by body region", "Vitals only"]


def test_demo_reports_count_the_made_up_clinic(tmp_path):
    s = demo.open_demo(str(tmp_path))
    from urllib.parse import quote
    r = s.handle("GET", "/api/reports/run?r=" + quote(json.dumps({"where": [{"q": "hba1c", "op": "any"}], "measure": "hba1c"})))
    assert r["status"] == 200, r
    d = json.loads(r["body"])
    assert d["counts"]["patients"] >= 1 and d["matched"] >= 1 and d["patients"][0]["readings"]
