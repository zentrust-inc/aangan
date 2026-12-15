"""NP Core FHIR export (np.core#1.0.0, FHIR R4), always included. Made-up people only, stamped SAMPLE.

Each test names the directive 2081 clause it proves. The NP Core rules checked here were read from the ministry's IG
(fhir.digitalhealth.gov.np/core, v1.0.0, 14 Dec 2026): identifier systems, the Health ID slice (1..1, Data Absent
Reason when unknown), np-enc-1 (a visit identifier under the facility's NHFR code), np-prac-1 (a council number),
np-pat-1 (a name part) and Condition.code bound to ICD-11 (required)."""
import io
import json
import os
import sys
import threading
import zipfile
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from fixtures import WHO  # noqa: E402
from register import accounts, clinic, db, entries, fhir, formdefs, server  # noqa: E402

SD = "http://fhir.digitalhealth.gov.np/core/StructureDefinition/"

pytestmark = [pytest.mark.directive("37"), pytest.mark.directive("47")]


@pytest.fixture
def con(tmp_path):
    c = db.connect(str(tmp_path / "register.db"))
    formdefs.load(c)
    old = clinic.FACILITY_CODE, clinic.NAME
    clinic.FACILITY_CODE, clinic.NAME = "SAMPLE-0001", "SAMPLE Clinic"
    try:
        yield c
    finally:
        clinic.FACILITY_CODE, clinic.NAME = old
        c.close()
        formdefs.load(db.connect(":memory:"))  # forms published in a test must not leak into the next one


def _clinic(con):
    """One made-up patient with IDs, vitals, a health problem, a medicine, an allergy, a signed and a voided visit."""
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE Owner", "pin": "483027"})
    doctor = accounts.create(con, owner, {"username": "doc", "display_name": "SAMPLE Doctor", "pin": "160285",
                                          "role": "doctor", "council_no": "NMC 12345"})
    first = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": WHO, "values": {
        "name": "SAMPLE Asha Gurung", "sex": "Female", "dob": "1980-04-13", "mobile": "9800000000",
        "national_id": "1234567890", "health_id": "SAMPLE-HID-7731",
        "id_document_type": "Citizenship certificate", "id_document_number": "SAMPLE-27-01",
        "district": "Kathmandu", "weight": 61.5, "sbp": 128, "dbp": 82, "spo2": 98, "payer": "Health insurance"},
        "rows": {"conditions": [{"condition": "Type 2 diabetes", "condition_since": "10 yr"}],
                 "medicines": [{"medicine": "Metformin 500 mg", "dose_pattern": "1-0-1", "medicine_start": "2016"}],
                 "allergies": [{"allergen": "SAMPLE dust", "allergy_reaction": "sneezing"}]}})
    assert not first.get("errors"), first
    entries.sign(con, first["encounter_id"], {**doctor, "role": "doctor"})
    gone = entries.save(con, {"form": "follow_up", "date": "2026-12-05", "entered_by": WHO,
                              "patient_key": first["patient_key"], "values": {"weight": 99}})
    entries.void_encounter(con, gone["encounter_id"], WHO, "SAMPLE wrong patient")
    con.commit()
    return first


def _by_type(b):
    out = {}
    for e in b["entry"]:
        out.setdefault(e["resource"]["resourceType"], []).append(e["resource"])
    return out


def _profile(res):
    return (res.get("meta") or {}).get("profile", [""])[0].removeprefix(SD)


@pytest.mark.directive("47")
def test_the_bundle_is_valid_fhir_r4_structure(con):
    pytest.importorskip("fhir.resources")
    from fhir.resources.R4B.bundle import Bundle
    first = _clinic(con)
    b, _ = fhir.bundle(con, first["patient_key"])
    Bundle.parse_obj(b)  # raises on any structural error
    urls = {e["fullUrl"] for e in b["entry"]}
    refs = [v for e in b["entry"] for v in _refs(e["resource"])]
    assert refs and all(r in urls for r in refs)  # every reference resolves inside the bundle


def _refs(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "reference":
                yield v
            else:
                yield from _refs(v)
    elif isinstance(node, list):
        for x in node:
            yield from _refs(x)


@pytest.mark.directive("18")
def test_patient_carries_the_national_identifiers_np_core_names(con):
    first = _clinic(con)
    p = _by_type(fhir.bundle(con, first["patient_key"])[0])["Patient"][0]
    assert _profile(p) == "np-core-patient"
    ids = {i.get("system"): i for i in p["identifier"]}
    assert ids["http://donidcr.gov.np"]["value"] == "1234567890"
    assert ids["http://donidcr.gov.np"]["type"]["coding"][0]["code"] == "NI"
    assert ids["http://fhir.digitalhealth.gov.np/core/NamingSystem/nepal-health-id"]["value"] == "SAMPLE-HID-7731"
    assert ids["http://moha.gov.np"]["value"] == "SAMPLE-27-01"
    assert p["name"][0]["text"] == "SAMPLE Asha Gurung" and p["name"][0]["given"]  # np-pat-1
    assert p["gender"] == "female" and p["birthDate"] == "1980-04-13"
    assert "_birthDate" not in p  # the BS-date extension is never derived after the fact


@pytest.mark.directive("18")
def test_no_health_id_is_said_with_a_data_absent_reason(con):
    res = entries.save(con, {"form": "first_visit", "date": "2026-12-01", "entered_by": WHO,
                             "values": {"name": "SAMPLE No IDs"}})
    con.commit()
    p = _by_type(fhir.bundle(con, res["patient_key"])[0])["Patient"][0]
    health = [i for i in p["identifier"] if i.get("system", "").endswith("nepal-health-id")]
    assert len(health) == 1 and "value" not in health[0]
    assert health[0]["_value"]["extension"][0]["valueCode"] == "unknown"


@pytest.mark.directive("22(3)")
def test_visit_identifier_sits_under_the_facility_code_and_names_the_signer(con):
    first = _clinic(con)
    t = _by_type(fhir.bundle(con, first["patient_key"])[0])
    visit = next(e for e in t["Encounter"] if e["id"] == f"v{first['encounter_id']}")
    assert _profile(visit) == "np-core-encounter"
    assert visit["identifier"][0]["system"] == "http://nhfr.digitalhealth.gov.np/SAMPLE-0001"  # np-enc-1
    doc = next(p for p in t["Practitioner"] if p["name"][0]["text"] == "SAMPLE Doctor")
    assert _profile(doc) == "np-core-practitioner"
    assert doc["identifier"][0] == {"use": "official", "type": {"coding": [
        {"system": "http://terminology.hl7.org/CodeSystem/v2-0203", "code": "MD", "display": "Medical License number"}]},
        "system": "http://nmc.org.np", "value": "12345"}  # np-prac-1
    signed = [x for x in visit["participant"] if x["type"][0]["text"] == "signed the note"]
    assert signed and signed[0]["individual"]["reference"] in {e["fullUrl"] for e in fhir.bundle(
        con, first["patient_key"])[0]["entry"] if e["resource"]["id"] == doc["id"]}
    org = t["Organization"][0]
    assert org["identifier"][0]["system"] == "http://nhfr.digitalhealth.gov.np"


@pytest.mark.directive("22(3)")
def test_without_a_facility_code_visits_are_exported_but_claim_no_profile(con):
    clinic.FACILITY_CODE = ""
    first = _clinic(con)
    b, report = fhir.bundle(con, first["patient_key"])
    visits = _by_type(b)["Encounter"]
    assert visits and not any(_profile(v) for v in visits)
    assert any(x["reason"] == "encounter_facility" for x in report["without_profile_claim"])


@pytest.mark.directive("47")
def test_vitals_use_the_np_core_vital_profiles_and_add_nothing(con):
    first = _clinic(con)
    obs = _by_type(fhir.bundle(con, first["patient_key"])[0])["Observation"]
    by = {_profile(o): o for o in obs}
    w = by["np-core-body-weight-observation"]
    assert w["code"]["coding"][0]["code"] == "29463-7" and w["valueQuantity"]["code"] == "kg"
    bp = by["np-core-blood-pressure-observation"]
    assert [c["valueQuantity"]["value"] for c in bp["component"]] == [128, 82]
    assert bp["component"][0]["valueQuantity"]["code"] == "mm[Hg]"
    sp = by["np-core-oxygen-saturation-observation"]
    assert [c["code"] for c in sp["code"]["coding"]] == ["2708-6", "59408-5"]
    text = json.dumps(obs)
    for word in ("referenceRange", "interpretation"):  # rule 1: record and show, never advise
        assert word not in text


@pytest.mark.directive("47")
def test_health_problem_goes_out_as_written_without_a_guessed_icd11_code(con):
    first = _clinic(con)
    b, report = fhir.bundle(con, first["patient_key"])
    cond = _by_type(b)["Condition"][0]
    assert cond["code"] == {"text": "Type 2 diabetes"} and "meta" not in cond
    assert cond["onsetString"] == "10 yr"
    assert any(x["reason"] == "condition_icd11" and "ICD-11" in x["why"] for x in report["without_profile_claim"])


@pytest.mark.directive("22(3)")
def test_medicine_and_allergy_are_exported_as_recorded(con):
    first = _clinic(con)
    t = _by_type(fhir.bundle(con, first["patient_key"])[0])
    med = t["MedicationStatement"][0]
    assert _profile(med) == "np-core-medicationstatement"
    assert med["medicationCodeableConcept"]["text"] == "Metformin 500 mg"
    assert med["dosage"][0]["text"].startswith("1-0-1") and med["effectivePeriod"] == {"start": "2016"}
    assert med["status"] == "unknown"  # Aangan didn't record whether it is still taken
    allergy = t["AllergyIntolerance"][0]
    assert _profile(allergy) == "np-core-allergyintolerance" and allergy["code"]["text"] == "SAMPLE dust"
    assert "What happened: sneezing" in allergy["note"][0]["text"]


@pytest.mark.directive("35")
def test_a_voided_visit_is_kept_and_marked_entered_in_error(con):
    first = _clinic(con)
    t = _by_type(fhir.bundle(con, first["patient_key"])[0])
    gone = [e for e in t["Encounter"] if e["status"] == "entered-in-error"]
    assert len(gone) == 1
    assert [o["status"] for o in t["Observation"] if o["encounter"]["reference"] and o["id"].startswith(gone[0]["id"] + "-")] \
        == ["entered-in-error"]


@pytest.mark.directive("47")
def test_the_whole_register_is_one_zip_of_ndjson_with_its_report(con):
    _clinic(con)
    entries.save(con, {"form": "first_visit", "date": "2026-12-02", "entered_by": WHO,
                       "values": {"name": "SAMPLE Second"}})
    con.commit()
    data, report = fhir.register_zip(con)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = set(z.namelist())
    assert {"Patient.ndjson", "Encounter.ndjson", "Observation.ndjson", "report.json", "README.txt"} <= names
    patients = [json.loads(line) for line in z.read("Patient.ndjson").decode().splitlines()]
    assert len(patients) == 2 == report["resources"]["Patient"]
    assert json.loads(z.read("report.json"))["implementation_guide"] == "np.core#1.0.0"
    every = [json.loads(line) for n in names if n.endswith(".ndjson") for line in z.read(n).decode().splitlines()]
    ids = {f"{r['resourceType']}/{r['id']}" for r in every}
    assert all(ref in ids for r in every for ref in _refs(r))  # relative references, all resolvable


@pytest.mark.directive("47")
def test_the_export_is_for_doctors_and_the_owner_and_the_register_for_the_owner_only(con):
    first = _clinic(con)
    owner = con.execute("SELECT id FROM clinic_users WHERE username='owner'").fetchone()[0]
    accounts.create(con, {"id": owner, "display_name": "SAMPLE Owner", "role": "owner"},
                    {"username": "staff", "display_name": "SAMPLE Staff", "pin": "105739", "role": "staff"})
    con.commit()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"

    def sign_in(user, pin):
        _actor, token = accounts.login(con, {"username": user, "pin": pin})
        con.commit()
        return f"{accounts.COOKIE}={token}"

    def get(path, cookie):
        try:
            with urlopen(Request(url + path, headers={"Cookie": cookie})) as r:
                return r.status, r.read()
        except HTTPError as exc:
            return exc.code, exc.read()

    try:
        pid = con.execute("SELECT id FROM patients WHERE key=?", (first["patient_key"],)).fetchone()[0]
        staff, doc, boss = sign_in("staff", "105739"), sign_in("doc", "160285"), sign_in("owner", "483027")
        assert get(f"/api/fhir/patient/{pid}", staff)[0] == 403
        assert get("/api/fhir/register", staff)[0] == 403
        assert get("/api/fhir/register", doc)[0] == 403
        status, body = get(f"/api/fhir/patient/{pid}", doc)
        assert status == 200 and json.loads(body)["resourceType"] == "Bundle"
        status, body = get("/api/fhir/register", boss)
        assert status == 200 and zipfile.ZipFile(io.BytesIO(body)).namelist()
        audit = [r[0] for r in con.execute("SELECT action FROM clinic_audit WHERE action LIKE 'fhir.%'")]
        assert audit == ["fhir.patient.downloaded", "fhir.register.downloaded"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def _code_type2(con, icd11=None, icd10=None):
    """The owner sets answer codes for "Type 2 diabetes" on the New patient form and publishes it."""
    from copy import deepcopy

    from register import builder
    owner = {"id": None, "display_name": "SAMPLE Owner", "role": "owner"}
    form = deepcopy(builder.workspace(con, "first_visit")["definition"])
    q = next(q for s in form["sections"] for q in s["concepts"] if q["id"] == "condition")
    if icd11:
        q["icd11"] = {"Type 2 diabetes": icd11}
    if icd10:
        q["icd10"] = {"Type 2 diabetes": icd10}
    draft = builder.save_draft(con, form, 0, owner)
    return builder.publish(con, "first_visit", draft["revision"], owner)["version"]


@pytest.mark.directive("22(3)")
def test_an_owner_entered_icd11_code_makes_the_health_problem_np_core(con):
    version = _code_type2(con, icd11="xa9z", icd10="x99.9")  # test values for the format, not real codes
    res = entries.save(con, {"form": "first_visit", "date": "2026-12-14", "entered_by": WHO, "form_version": version,
                             "values": {"name": "SAMPLE Coded"},
                             "rows": {"conditions": [{"condition": "Type 2 diabetes"}, {"condition": "Asthma"}]}})
    assert not res.get("errors"), res
    con.commit()
    b, report = fhir.bundle(con, res["patient_key"])
    conds = {c["code"]["text"]: c for c in _by_type(b)["Condition"]}
    coded = conds["Type 2 diabetes"]
    assert _profile(coded) == "np-core-condition"
    assert coded["code"]["coding"] == [{"system": "http://id.who.int/icd/release/11/mms", "code": "XA9Z"},
                                       {"system": "http://hl7.org/fhir/sid/icd-10", "code": "X99.9"}]
    assert "meta" not in conds["Asthma"]  # no ICD-11 entered: exported as written, no claim, nothing mapped
    assert report["claiming_np_core_profile"]["Condition"] == 1
    assert [x["count"] for x in report["without_profile_claim"] if x["reason"] == "condition_icd11"] == [1]


@pytest.mark.directive("22(3)")
def test_an_icd10_code_alone_is_never_turned_into_icd11(con):
    version = _code_type2(con, icd10="x99.9")
    res = entries.save(con, {"form": "first_visit", "date": "2026-12-14", "entered_by": WHO, "form_version": version,
                             "values": {"name": "SAMPLE Ten only"}, "rows": {"conditions": [{"condition": "Type 2 diabetes"}]}})
    con.commit()
    cond = _by_type(fhir.bundle(con, res["patient_key"])[0])["Condition"][0]
    assert cond["code"]["coding"] == [{"system": "http://hl7.org/fhir/sid/icd-10", "code": "X99.9"}]
    assert "meta" not in cond
