"""The clinic's record as Nepal's national FHIR format: NP Core (np.core#1.0.0, FHIR R4 4.0.1), always included.

Export only. Aangan's own record (encounters and entries) does not change and stays the master. This module reads it
and writes FHIR resources, so the same code gives:
  - one patient's record as a FHIR Bundle (doctor or owner), and
  - the whole register as FHIR NDJSON files in a zip (owner): the full-record export a clinic can take anywhere.

Aangan is an NP Core *Creator* (the IG's actor for an EMR that produces NP Core resources). The rules here:
  - Record and show, never advise: every value is exported as recorded. No reference ranges, no interpretation, no
    derived diagnoses, no codes guessed. A code goes out only where the clinic recorded it (LOINC from the dictionary,
    ICD-11 and ICD-10 the owner set, ATC from the DDA medicine list). ICD-10 is never mapped to ICD-11.
  - A resource claims an NP Core profile (meta.profile) only when it meets that profile. When it can't (for example a
    health problem with no ICD-11 code, which NP Core requires), the resource is still exported, without the claim,
    and the reason is counted in the conformance report. Nothing is left out to make the numbers look better.
  - Bikram Sambat: Aangan stores Gregorian dates. The NP Core BS-date extension is never derived after the fact (the
    IG says so), so it is not used.
Directive 2081 §47 asks for interoperability with the national standard; §22(3) for facility and staff codes.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import sqlite3
import uuid
import zipfile

from . import clinic
from . import dictionary as dic
from .version import VERSION

IG = "np.core#1.0.0"
CORE = "http://fhir.digitalhealth.gov.np/core"
SD = CORE + "/StructureDefinition/"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
NP_ID_TYPE = CORE + "/CodeSystem/np-core-identifier-type"
DAR = "http://hl7.org/fhir/StructureDefinition/data-absent-reason"
LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
ATC = "http://www.whocc.no/atc"
ICD10 = "http://hl7.org/fhir/sid/icd-10"
# As NP Core's own Condition example writes it: this system, with the short MMS code (e.g. BA00) as the code.
ICD11 = "http://id.who.int/icd/release/11/mms"
OBS_CATEGORY = "http://terminology.hl7.org/CodeSystem/observation-category"
# Aangan's own clinic number. Not a national identifier, so it lives under Aangan's namespace, not a ministry one.
CLINIC_NUMBER = "https://clinic.abhilekh.org/fhir/NamingSystem/clinic-number"

# Identifier systems, exactly as NP Core 1.0.0 fixes them (Identifiers page and NamingSystems).
NATIONAL_ID = "http://donidcr.gov.np"
HEALTH_ID = CORE + "/NamingSystem/nepal-health-id"
NHFR = "http://nhfr.digitalhealth.gov.np"
OTHER_IDS = {  # Aangan's "Other ID shown" answers that NP Core has a system for
    "Health insurance card": ("health-insurance-id", "Nepal Health Insurance ID", "http://hib.gov.np"),
    "Citizenship certificate": ("citizenship-number", "Nepal Citizenship Certificate Number", "http://moha.gov.np"),
}
COUNCILS = {  # the prefix a clinic writes before the number ("NMC 12345") -> NP Core slice system and v2 type
    "NMC": ("http://nmc.org.np", "MD", "Medical License number"),
    "NNC": ("http://nnc.org.np", "RN", "Registered Nurse Number"),
    "NAMC": ("http://namc.org.np", "MD", "Medical License number"),
    "NHPC": ("http://nhpc.org.np", "LN", "License number"),
    "NPC": ("http://nepalpharmacycouncil.org.np", "LN", "License number"),
}
UCUM_OF = {"kg": "kg", "g": "g", "cm": "cm", "mmHg": "mm[Hg]", "/min": "/min", "%": "%", "°C": "Cel",
           "mg/dL": "mg/dL", "mmol/L": "mmol/L", "g/dL": "g/dL", "mEq/L": "meq/L", "U/L": "U/L", "IU/L": "[IU]/L",
           "µIU/mL": "u[IU]/mL", "ng/mL": "ng/mL", "pg/mL": "pg/mL", "mL/min/1.73m²": "mL/min/{1.73_m2}"}
# Vital signs with their own NP Core profile: Aangan concept -> (profile, the LOINC the profile fixes, the UCUM it allows)
VITAL_PROFILES = {
    "weight": ("np-core-body-weight-observation", "29463-7", {"kg", "g", "[lb_av]"}),
    "height": ("np-core-body-height-observation", "8302-2", {"cm", "[in_i]"}),
    "temperature": ("np-core-body-temperature-observation", "8310-5", {"Cel", "[degF]"}),
    "pulse": ("np-core-heart-rate-observation", "8867-4", {"/min"}),
    "spo2": ("np-core-oxygen-saturation-observation", "2708-6", {"%"}),
}

PATIENT_FIELDS = {"name", "sex", "dob", "mobile", "phone_other", "email", "province", "district", "municipality",
                  "ward", "tole", "address_text", "national_id", "health_id", "id_document_type",
                  "id_document_number", "abhilekh_id"}
CONDITION_SET, MEDICINE_SET, ALLERGY_SET = "conditions", "medicines", "allergies"

# Reasons a resource is exported without an NP Core profile claim (shown in the report, in plain words).
WHY = {
    "condition_icd11": "NP Core requires an ICD-11 code on every health problem. These problems had none: the owner "
                       "can add one beside each choice in Forms (Answer codes). No code is guessed or mapped.",
    "encounter_facility": "NP Core asks each visit to carry an identifier under the clinic's NHFR code. "
                          "Set facility_code in config.ini.",
    "practitioner_council": "NP Core asks each practitioner for a council registration number written as "
                            "NMC, NNC, NAMC, NHPC or NPC and the number. Set it in Accounts.",
    "facility_types": "NP Core's Health facility profile also needs the facility's authority, authority level, "
                      "ownership and type from the NHFR. Aangan does not hold these yet.",
}


def _id(text) -> str:
    """A FHIR id: letters, digits, '-' and '.', at most 64."""
    return re.sub(r"[^A-Za-z0-9.-]", "-", str(text))[:64]


def _dar(code="unknown") -> dict:
    return {"extension": [{"url": DAR, "valueCode": code}]}


def _ref(kind: str, rid: str) -> dict:
    return {"reference": f"{kind}/{rid}"}


def _cc(text=None, *codings) -> dict:
    out = {}
    codings = [c for c in codings if c]
    if codings:
        out["coding"] = codings
    if text:
        out["text"] = str(text)
    return out


def _quantity(value: float, unit: str) -> dict:
    q = {"value": value}
    if unit:
        q["unit"] = unit
        if unit in UCUM_OF:
            q["system"], q["code"] = UCUM, UCUM_OF[unit]
    return q


def _date(value) -> str | None:
    """A FHIR date/dateTime from what Aangan stored: YYYY, YYYY-MM or YYYY-MM-DD (always Gregorian)."""
    text = str(value or "").strip()
    return text if re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", text) else None


def _checked(value) -> list[str]:
    try:
        items = json.loads(value)
        return [str(x) for x in items] if isinstance(items, list) else [str(value)]
    except (TypeError, ValueError):
        return [str(value)]


class Export:
    """Builds the resources for one clinic. Collects the conformance report as it goes."""

    def __init__(self, con: sqlite3.Connection):
        self.con = con
        self.cs = dic.concepts()
        self.facility = clinic.FACILITY_CODE
        self.counts: dict[str, int] = {}
        self.profiled: dict[str, int] = {}
        self.unclaimed: dict[str, int] = {}
        self.signers = self._practitioners()

    # ------------------------------------------------------------------ bookkeeping
    def _done(self, res: dict, profile: str | None = None, why: str | None = None) -> dict:
        kind = res["resourceType"]
        self.counts[kind] = self.counts.get(kind, 0) + 1
        if profile:
            res.setdefault("meta", {})["profile"] = [SD + profile]
            self.profiled[kind] = self.profiled.get(kind, 0) + 1
        elif why:
            self.unclaimed[why] = self.unclaimed.get(why, 0) + 1
        return res

    def report(self) -> dict:
        return {"format": "aangan.fhir-report.v1", "implementation_guide": IG, "fhir_version": "4.0.1",
                "aangan_version": VERSION, "made_at": dt.datetime.now().isoformat(timespec="seconds"),
                "resources": dict(sorted(self.counts.items())),
                "claiming_np_core_profile": dict(sorted(self.profiled.items())),
                "without_profile_claim": [{"count": n, "why": WHY[k], "reason": k}
                                          for k, n in sorted(self.unclaimed.items())]}

    # ------------------------------------------------------------------ the clinic and its people
    def organization(self) -> dict:
        org = {"resourceType": "Organization", "id": "clinic", "active": True,
               "name": clinic.NAME or "Clinic"}
        if self.facility:
            org["identifier"] = [{"use": "official", "type": _cc(None, {"system": V2_0203, "code": "FI",
                                                                       "display": "Facility ID"}),
                                  "system": NHFR, "value": self.facility}]
            # A registered facility SHALL use the Health facility profile, which needs data Aangan doesn't hold.
            return self._done(org, why="facility_types")
        return self._done(org, "np-core-organization")

    def _practitioners(self) -> dict[str, dict]:
        """Each account that may sign notes, by the exact name its signed notes keep."""
        out = {}
        cols = {r[1] for r in self.con.execute("PRAGMA table_info(clinic_users)")}
        if not cols:
            return out
        council = "council_no" if "council_no" in cols else "'' AS council_no"
        for u in self.con.execute(f"SELECT id, display_name, role, {council} FROM clinic_users "
                                  "WHERE role IN ('doctor','owner') ORDER BY id"):
            number = (u["council_no"] or "").strip()
            sig = f"{u['display_name']} ({number})" if number else u["display_name"]
            out[sig] = {"id": f"u{u['id']}", "name": u["display_name"], "council_no": number}
        return out

    def practitioner(self, p: dict) -> dict:
        res = {"resourceType": "Practitioner", "id": p["id"], "active": True, "name": [{"text": p["name"]}]}
        m = re.fullmatch(r"(NMC|NNC|NAMC|NHPC|NPC)[\s.:#-]*([A-Za-z0-9./-]+)", p["council_no"], re.I)
        if m:
            system, code, display = COUNCILS[m[1].upper()]
            res["identifier"] = [{"use": "official", "type": _cc(None, {"system": V2_0203, "code": code,
                                                                       "display": display}),
                                  "system": system, "value": m[2]}]
            return self._done(res, "np-core-practitioner")
        if p["council_no"]:  # kept as written, but not claimed: NP Core can't tell which council issued it
            res["identifier"] = [{"use": "official", "value": p["council_no"]}]
        return self._done(res, why="practitioner_council")

    # ------------------------------------------------------------------ one patient
    def patient_resources(self, key: str) -> list[dict]:
        reg = self.con.execute("SELECT clinic_id FROM registry WHERE key=?", (key,)).fetchone()
        if not reg:
            return []
        pid = _id(reg["clinic_id"])
        encs = self.con.execute("SELECT * FROM encounters WHERE patient_key=? ORDER BY date, id", (key,)).fetchall()
        ents: dict[int, list] = {e["id"]: [] for e in encs}
        if encs:
            marks = ",".join("?" * len(encs))
            for r in self.con.execute(f"SELECT * FROM entries WHERE voided=0 AND encounter_id IN ({marks}) "
                                      "ORDER BY id", [e["id"] for e in encs]):
                ents[r["encounter_id"]].append(r)
        latest = {}
        for e in encs:
            if not e["voided"]:
                for r in ents[e["id"]]:
                    if r["row"] == 0:
                        latest[r["concept"]] = r["value"]
        out = [self._patient(pid, reg["clinic_id"], latest)]
        for e in encs:
            if e["form"] != "details":  # corrected details are in the Patient above, not a visit
                out += self._encounter(pid, e, ents[e["id"]])
        return out

    def _patient(self, pid: str, clinic_id: str, v: dict) -> dict:
        res = {"resourceType": "Patient", "id": pid, "active": True}
        ids = [{"use": "usual", "type": _cc(None, {"system": V2_0203, "code": "MR", "display": "Medical record number"}),
                "system": CLINIC_NUMBER, "value": clinic_id,
                "assigner": {"display": clinic.NAME or "the clinic"}}]
        if v.get("national_id"):
            ids.append({"use": "official", "type": _cc(None, {"system": V2_0203, "code": "NI",
                                                              "display": "National unique individual identifier"}),
                        "system": NATIONAL_ID, "value": v["national_id"]})
        health = {"use": "official", "type": _cc(None, {"system": NP_ID_TYPE, "code": "health-id",
                                                        "display": "Nepal Health ID"}), "system": HEALTH_ID}
        if v.get("health_id"):
            health["value"] = v["health_id"]
        else:  # NP Core: Health ID is 1..1; with none recorded, a Data Absent Reason says so (Conformance page)
            health["_value"] = _dar()
        ids.append(health)
        other, number = v.get("id_document_type"), v.get("id_document_number")
        if number:
            if other in OTHER_IDS:
                code, display, system = OTHER_IDS[other]
                ids.append({"use": "official", "type": _cc(None, {"system": NP_ID_TYPE, "code": code,
                                                                  "display": display}),
                            "system": system, "value": number})
            else:  # voter ID, driving licence, senior citizen card: NP Core has no system for them yet
                ids.append({"use": "official", "type": _cc(other or "ID shown"), "value": number})
        res["identifier"] = ids
        name = " ".join(str(v.get("name") or "").split())
        if name:
            res["name"] = [{"use": "official", "text": name, "given": [name]}]
        else:
            res["name"] = [_dar() | {"use": "official"}]
        sex = {"Male": "male", "Female": "female", "Other": "other"}.get(v.get("sex") or "")
        if sex:
            res["gender"] = sex
        if _date(v.get("dob")):
            res["birthDate"] = _date(v["dob"])
        telecom = [{"system": "phone", "value": v[k], "use": "mobile" if k == "mobile" else "home"}
                   for k in ("mobile", "phone_other") if v.get(k)]
        if v.get("email"):
            telecom.append({"system": "email", "value": v["email"]})
        if telecom:
            res["telecom"] = telecom
        ward = str(v.get("ward") or "").removesuffix(".0")
        line = [x for x in (v.get("tole"), f"Ward {ward}" if ward else None) if x]
        addr = {k: val for k, val in (("line", line), ("city", v.get("municipality")), ("district", v.get("district")),
                                       ("state", v.get("province"))) if val}
        if addr or v.get("address_text"):
            text = v.get("address_text") or ", ".join(x for x in (*line, v.get("municipality"), v.get("district"),
                                                                    v.get("province")) if x)
            res["address"] = [{"use": "home", "text": text, **addr, "country": "NP"}]
        return self._done(res, "np-core-patient")

    def _encounter(self, pid: str, e, rows) -> list[dict]:
        eid = f"v{e['id']}"
        voided = bool(e["voided"])
        label = (dic.form_info(e["form"]) or {}).get("label_en") if hasattr(dic, "form_info") else None
        res = {"resourceType": "Encounter", "id": eid, "status": "entered-in-error" if voided else "finished",
               "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "AMB",
                         "display": "ambulatory"},
               "type": [_cc(label or e["form"])], "subject": _ref("Patient", pid),
               "period": {"start": e["date"]}, "serviceProvider": _ref("Organization", "clinic")}
        participants = []
        signer = self.signers.get(e["signed_by"] or "") if "signed_by" in e.keys() else None
        if signer:
            participants.append({"type": [_cc("signed the note")], "individual": _ref("Practitioner", signer["id"])})
        elif "signed_by" in e.keys() and e["signed_by"]:
            participants.append({"type": [_cc("signed the note")], "individual": {"display": e["signed_by"]}})
        if e["entered_by"]:
            participants.append({"type": [_cc("entered by")], "individual": {"display": e["entered_by"]}})
        if participants:
            res["participant"] = participants
        if self.facility:
            res["identifier"] = [{"use": "official", "system": f"{NHFR}/{self.facility}", "value": eid}]
            self._done(res, "np-core-encounter")
        else:
            res["identifier"] = [{"use": "usual", "system": CLINIC_NUMBER.replace("clinic-number", "visit"),
                                  "value": eid}]
            self._done(res, why="encounter_facility")
        out = [res]
        schema = json.loads(e["form_schema"]) if "form_schema" in e.keys() and e["form_schema"] else {}
        asked = {q["id"]: q for s in schema.get("sections", []) for q in s["concepts"]}
        groups: dict[tuple[str, int], dict] = {}
        singles = []
        for r in rows:
            c = self.cs.get(r["concept"])
            if not c or c["id"] in PATIENT_FIELDS:
                continue
            if c["set"] in (CONDITION_SET, MEDICINE_SET, ALLERGY_SET):
                groups.setdefault((c["set"], r["row"]), {})[c["id"]] = r
            else:
                singles.append((c, r))
        ctx = {"pid": pid, "eid": eid, "date": e["date"], "voided": voided, "asked": asked}
        for (kind, row), g in sorted(groups.items()):
            if kind == CONDITION_SET and "condition" in g:
                out.append(self._condition(ctx, row, g))
            elif kind == MEDICINE_SET and "medicine" in g:
                out.append(self._medicine(ctx, row, g))
            elif kind == ALLERGY_SET and "allergen" in g:
                out.append(self._allergy(ctx, row, g))
            else:  # a row without its main answer: keep every answer, as plain observations
                singles += [(self.cs[cid], r) for cid, r in g.items()]
        out += self._observations(ctx, singles)
        return out

    # ------------------------------------------------------------------ what was recorded at a visit
    def _code_of(self, ctx, cid) -> dict:
        return ctx["asked"].get(cid) or self.cs.get(cid) or {}

    def _note(self, g: dict, skip: set) -> list[dict]:
        lines = [f"{self.cs[cid]['name_en']}: {r['value']}" for cid, r in g.items()
                 if cid not in skip and r["value"] not in (None, "")]
        return [{"text": "\n".join(lines)}] if lines else []

    def _condition(self, ctx, row, g) -> dict:
        r = g["condition"]
        q = self._code_of(ctx, "condition")
        icd = (q.get("icd10") or {}).get(r["value"], "")
        icd11 = (q.get("icd11") or {}).get(r["value"], "")
        res = {"resourceType": "Condition", "id": f"{ctx['eid']}-condition-{row}",
               "category": [_cc(None, {"system": "http://terminology.hl7.org/CodeSystem/condition-category",
                                       "code": "encounter-diagnosis", "display": "Encounter Diagnosis"})],
               "code": _cc(r["value"], {"system": ICD11, "code": icd11} if icd11 else None,
                           {"system": ICD10, "code": icd} if icd else None),
               "subject": _ref("Patient", ctx["pid"]), "encounter": _ref("Encounter", ctx["eid"]),
               "recordedDate": ctx["date"]}
        if ctx["voided"]:
            res["verificationStatus"] = _cc(None, {"system": "http://terminology.hl7.org/CodeSystem/condition-ver-status",
                                                   "code": "entered-in-error"})
        elif (g.get("condition_certainty") or {"value": ""})["value"] == "Confirmed":
            res["verificationStatus"] = _cc(None, {"system": "http://terminology.hl7.org/CodeSystem/condition-ver-status",
                                                   "code": "confirmed"})
        if g.get("condition_since"):
            res["onsetString"] = g["condition_since"]["value"]
        note = self._note(g, {"condition", "condition_since", "condition_certainty"})
        if note:
            res["note"] = note
        if icd11:  # NP Core binds Condition.code to ICD-11 (required): only an ICD-11 code earns the claim
            return self._done(res, "np-core-condition")
        return self._done(res, why="condition_icd11")

    def _medicine(self, ctx, row, g) -> dict:
        val = lambda cid: (g.get(cid) or {"value": None})["value"]  # noqa: E731
        name = val("medicine")
        info = dic.drug_info(name, val("medicine_generic") or "")
        atcs = [a for a in str(info.get("atc") or "").split("|") if a]
        res = {"resourceType": "MedicationStatement", "id": f"{ctx['eid']}-medicine-{row}",
               "status": "entered-in-error" if ctx["voided"] else ("stopped" if val("medicine_stop") else "unknown"),
               "medicationCodeableConcept": _cc(name, *({"system": ATC, "code": a} for a in atcs)),
               "subject": _ref("Patient", ctx["pid"]), "context": _ref("Encounter", ctx["eid"]),
               "dateAsserted": ctx["date"]}
        start, stop = _date(val("medicine_start")), _date(val("medicine_stop"))
        if start or stop:
            res["effectivePeriod"] = {k: d for k, d in (("start", start), ("end", stop)) if d}
        if val("medicine_stop_reason"):
            res["statusReason"] = [_cc(val("medicine_stop_reason"))]
        if val("medicine_for"):
            res["reasonCode"] = [_cc(val("medicine_for"))]
        if val("medicine_source") == "Told by the patient":
            res["informationSource"] = _ref("Patient", ctx["pid"])
        dose = " ".join(x for x in (val("dose_pattern"), val("dose_unit"), val("dose_note")) if x)
        if dose:
            res["dosage"] = [{"text": dose}]
        note = self._note(g, {"medicine", "medicine_start", "medicine_stop", "medicine_stop_reason", "medicine_for",
                              "medicine_source", "dose_pattern", "dose_unit", "dose_note"})
        if note:
            res["note"] = note
        return self._done(res, "np-core-medicationstatement")

    def _allergy(self, ctx, row, g) -> dict:
        r = g["allergen"]
        res = {"resourceType": "AllergyIntolerance", "id": f"{ctx['eid']}-allergy-{row}",
               "code": _cc(r["value"]), "patient": _ref("Patient", ctx["pid"]), "encounter": _ref("Encounter", ctx["eid"]),
               "recordedDate": ctx["date"]}
        system = "http://terminology.hl7.org/CodeSystem/allergyintolerance-"
        if ctx["voided"]:
            res["verificationStatus"] = _cc(None, {"system": system + "verification", "code": "entered-in-error"})
        else:  # recorded at the visit and not ended: FHIR needs a clinical status (ait-1)
            res["clinicalStatus"] = _cc(None, {"system": system + "clinical", "code": "active"})
        note = self._note(g, {"allergen"})
        if note:
            res["note"] = note
        return self._done(res, "np-core-allergyintolerance")

    def _observations(self, ctx, singles) -> list[dict]:
        out = []
        status = "entered-in-error" if ctx["voided"] else "final"
        by_id = {c["id"]: (c, r) for c, r in singles if r["row"] == 0}
        bp = [by_id.pop(k, None) for k in ("sbp", "dbp")]
        if any(bp):
            comps = []
            for item, loinc, name in zip(bp, ("8480-6", "8462-4"), ("Systolic blood pressure", "Diastolic blood pressure")):
                comp = {"code": _cc(None, {"system": LOINC, "code": loinc, "display": name})}
                if item and item[1]["value_num"] is not None:
                    comp["valueQuantity"] = _quantity(item[1]["value_num"], "mmHg")
                else:
                    comp["dataAbsentReason"] = _cc(None, {"system": "http://terminology.hl7.org/CodeSystem/data-absent-reason",
                                                          "code": "unknown"})
                comps.append(comp)
            res = self._obs_base(ctx, "bp", 0, "vital-signs", status,
                                 _cc("Blood pressure", {"system": LOINC, "code": "85354-9",
                                                        "display": "Blood pressure panel with all children optional"}))
            res["component"] = comps
            out.append(self._done(res, "np-core-blood-pressure-observation"))
        singles = [(c, r) for c, r in singles if not (r["row"] == 0 and c["id"] in ("sbp", "dbp"))]
        for c, r in singles:
            q = self._code_of(ctx, c["id"])
            loinc = q.get("loinc") or c.get("loinc") or ""
            category = {"Vital": "vital-signs", "Lab": "laboratory"}.get(c["class"], "survey")
            codings = [{"system": LOINC, "code": loinc}] if loinc else []
            vital = VITAL_PROFILES.get(c["id"])
            if vital and vital[1] != loinc:  # e.g. SpO2 by pulse oximetry: add the code the profile fixes
                codings.insert(0, {"system": LOINC, "code": vital[1]})
            res = self._obs_base(ctx, c["id"], r["row"], category, status, _cc(c["name_en"], *codings))
            profile = "np-core-observation"
            if c["datatype"] in ("Numeric", "Calculated") and r["value_num"] is not None:
                res["valueQuantity"] = _quantity(r["value_num"], c.get("units") or "")
                if vital and res["valueQuantity"].get("code") in vital[2]:
                    profile = vital[0]
            elif c["datatype"] == "Boolean":
                res["valueBoolean"] = r["value"] in ("1", "1.0", "true")
            elif c["datatype"] == "Date" and _date(r["value"]):
                res["valueDateTime"] = _date(r["value"])
            elif c["datatype"] == "Multi" or str(r["value"] or "").startswith("["):
                res["valueString"] = "; ".join(_checked(r["value"]))
            elif c["datatype"] == "Coded":
                c11, c10 = ((q.get(k) or {}).get(r["value"]) for k in ("icd11", "icd10"))
                res["valueCodeableConcept"] = _cc(r["value"], {"system": ICD11, "code": c11} if c11 else None,
                                                  {"system": ICD10, "code": c10} if c10 else None)
            else:
                res["valueString"] = str(r["value"])
            out.append(self._done(res, profile))
        return out

    def _obs_base(self, ctx, cid, row, category, status, code) -> dict:
        return {"resourceType": "Observation", "id": _id(f"{ctx['eid']}-{cid}-{row}"), "status": status,
                "category": [_cc(None, {"system": OBS_CATEGORY, "code": category})], "code": code,
                "subject": _ref("Patient", ctx["pid"]), "encounter": _ref("Encounter", ctx["eid"]),
                "effectiveDateTime": ctx["date"]}

    def shared(self) -> list[dict]:
        """The clinic and its signing accounts: once per file."""
        return [self.organization(), *(self.practitioner(p) for p in self.signers.values())]


# ---------------------------------------------------------------- the two files

def _namespace() -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, "https://clinic.abhilekh.org/fhir/" + (clinic.FACILITY_CODE or clinic.PREFIX))


def bundle(con: sqlite3.Connection, patient_key: str) -> tuple[dict, dict]:
    """One patient's record as an NP Core Bundle (type collection), and its conformance report."""
    ex = Export(con)
    resources = ex.shared() + ex.patient_resources(patient_key)
    ns = _namespace()
    urls = {f"{r['resourceType']}/{r['id']}": f"urn:uuid:{uuid.uuid5(ns, r['resourceType'] + '/' + r['id'])}"
            for r in resources}

    def relink(node):
        if isinstance(node, dict):
            return {k: (urls.get(v, v) if k == "reference" else relink(v)) for k, v in node.items()}
        if isinstance(node, list):
            return [relink(x) for x in node]
        return node

    b = {"resourceType": "Bundle", "id": _id(f"aangan-{patient_key}"), "type": "collection",
         "timestamp": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
         "entry": [{"fullUrl": urls[f"{r['resourceType']}/{r['id']}"], "resource": relink(r)} for r in resources]}
    return b, ex.report()


def register_zip(con: sqlite3.Connection) -> tuple[bytes, dict]:
    """The whole register as FHIR NDJSON, one file per resource type (the FHIR Bulk Data layout), in a zip with the
    conformance report and a short README. References are relative (Patient/C-00005), as Bulk Data files use."""
    ex = Export(con)
    files: dict[str, io.StringIO] = {}

    def put(r):
        files.setdefault(r["resourceType"], io.StringIO()).write(json.dumps(r, ensure_ascii=False) + "\n")

    for r in ex.shared():
        put(r)
    for row in con.execute("SELECT key FROM registry ORDER BY clinic_id").fetchall():
        for r in ex.patient_resources(row["key"]):
            put(r)
    report = ex.report()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for kind, text in sorted(files.items()):
            z.writestr(f"{kind}.ndjson", text.getvalue())
        z.writestr("report.json", json.dumps(report, ensure_ascii=False, indent=2))
        z.writestr("README.txt", README.format(ig=IG, version=VERSION))
    return buf.getvalue(), report


README = """Aangan register, exported as NP Core FHIR ({ig}, FHIR R4 4.0.1). Aangan {version}.

One file per resource type, one resource per line (FHIR Bulk Data NDJSON). References are relative, e.g. Patient/C-00005.
report.json says how many resources claim an NP Core profile, and why the others don't.

This is the clinic's own record, exported as recorded. Aangan adds no clinical interpretation or medical advice.
It holds patient information: keep it as safely as the register itself.
"""
