"""Write the emergency service register (HMIS 8.3, आकस्मिक सेवा रजिष्टर; Department of Health Services, revised FY
2078/79, printed FY 2082/83 in the revised HMIS tools 2082/83; copy in Kakani-3 › Abhilekh) as a library form:

    forms/library/emergency_service_register.aangan.form.v1.json

One visit is one line of the register. Columns 1, 2, 4, 6 and 7-15 (serial and registration number, name, national
ID, age and sex, address) are the patient's own register details and are not asked again; column 3's date is the
visit's date. Every other column is a question, in the register's order, with the register's own code lists. The
form comes marked as the emergency service register (R8e), so its visits count under Emergency Services and section
18a of the HMIS monthly sheet. Column 23 (ICD code) is the clinic's shared health-problem question, whose answers the
owner codes with ICD-11 once for every form; nothing is pre-coded. Run from the repo root:
python tools/make_emergency_register.py"""
import json
import sys
from copy import deepcopy

sys.path.insert(0, ".")
from register import builder, db, formdefs  # noqa: E402

YES_NO = ["Yes", "No"]
YES_NO_NE = {"Yes": "हो", "No": "होइन"}


def q(qid, en, ne, datatype="Text", long=False, answers=None, answers_ne=None, required=False, units=""):
    """A question in the same shape as tools/make_referral_forms.py writes (R8b)."""
    out = {"class": "Question", "ring": "", "datatype": datatype, "units": units, "name_en": en, "name_ne": ne,
           "synonyms": [], "answers": answers or [], "absolute_low": None, "absolute_high": None, "set": "",
           "note": "", "snomed": "", "loinc": "", "dimension": "", "replaced_by": "", "id": qid, "long": long,
           "retired": False, "answers_old": [], "none_choice": "", "required": required, "show_if": None}
    if answers_ne:
        out["answers_ne"] = answers_ne
    return out


def section(set_id, en, ne, qs):
    for x in qs:
        x["set"] = set_id
    return {"set": set_id, "en": en, "ne": ne, "repeating": False, "fixed": False, "single": False, "show_if": None,
            "concepts": qs}

PATH = "forms/library/emergency_service_register.aangan.form.v1.json"


def when(field, value):
    return {"join": "ALL", "conditions": [{"field": field, "op": "is", "value": value}]}


def shared_health_problem():
    """The clinic's own health-problem question (concept `condition`), as the usual first-visit form carries it."""
    first = json.load(open("forms/library/first_visit.aangan.form.v1.json", encoding="utf-8"))["form"]
    return deepcopy(next(c for s in first["sections"] for c in s["concepts"] if c["id"] == "condition"))


def coded(qid, en, ne, pairs, **kw):
    """A choice question whose answers are the register's own code list, written as printed: name (code)."""
    return q(qid, en, ne, "Coded", answers=[a for a, _ in pairs], answers_ne=dict(pairs), **kw)


diagnosis = section("s_er_icd", "ICD code (column 23): the main diagnosis", "ICD कोड (महल २३): मुख्य निदान",
                    [shared_health_problem()])
diagnosis["repeating"] = True

form = {
    "name": "emergency_service_register", "kind": "visit", "retired": False, "service": "emergency",
    "label_en": "Emergency service register (HMIS 8.3)", "label_ne": "आकस्मिक सेवा रजिष्टर (HMIS 8.3)",
    "metadata": {"author": "Aangan project", "licence": "CC BY 4.0",
                 "description": "One line of the emergency service register HMIS 8.3 (DoHS, printed 2082/83), column by "
                                "column with its own code lists. Name, national ID, age, sex and address come from the "
                                "register. Marked as the emergency register for the HMIS sheet."},
    "sections": [
        section("s_er_arrival", "Arrival (columns 3, 5, 16-18)", "आगमन (महल ३, ५, १६-१८)", [
            q("q_er_time", "Time of registration (AM/PM)", "दर्ता समय (AM/PM)"),
            coded("q_er_caste", "Caste/Ethnicity code", "जात/जातिको कोड", [
                ("Dalit (1)", "दलित (१)"), ("Janajati (2)", "जनजाति (२)"), ("Madhesi (3)", "मधेसी (३)"),
                ("Muslim (4)", "मुस्लिम (४)"), ("Brahman/Chhetri (5)", "ब्राह्मण/क्षेत्री (५)"), ("Other (6)", "अन्य (६)")]),
            q("q_er_guardian", "Guardian: name", "अभिभावक: नाम"),
            q("q_er_guardian_contact", "Guardian: contact number", "अभिभावक: सम्पर्क नम्बर"),
            coded("q_er_source", "Source of admission", "भर्नाको स्रोत",
                  [("Self", "आफैँ"), ("Referred in", "प्रेषण भई आएको")]),
            q("q_er_referred_from", "Referred in: name of health facility", "प्रेषण गर्ने स्वास्थ्य संस्थाको नाम")]),
        section("s_er_care", "In the emergency room (columns 19-22, 24-26)", "आकस्मिक कक्षमा (महल १९-२२, २४-२६)", [
            q("q_er_symptoms", "Signs and symptoms (main complaints on admission)", "लक्षण तथा चिन्ह (आउँदाका मुख्य समस्या)", long=True),
            coded("q_er_brought_dead", "Brought dead", "मृत अवस्थामा ल्याइएको", list(YES_NO_NE.items())),
            q("q_er_investigations", "Investigations", "जाँच", long=True),
            q("q_er_diagnosis", "Diagnosis", "निदान", long=True),
            q("q_er_treatment", "Treatment / medicines prescribed", "उपचार / दिइएको औषधि", long=True),
            coded("q_er_observation", "Observation", "अवलोकनमा राखिएको", list(YES_NO_NE.items()))]),
        diagnosis,
        section("s_er_discharge", "Discharge (columns 27-31)", "डिस्चार्ज (महल २७-३१)", [
            q("q_er_discharge_date", "Date of discharge", "डिस्चार्ज मिति", "Date"),
            q("q_er_discharge_time", "Time of discharge (AM/PM)", "डिस्चार्ज समय (AM/PM)"),
            coded("q_er_outcome", "Outcome code", "नतिजाको कोड", [
                ("Recovered (1)", "निको भएको (१)"), ("Stable (2)", "स्थिर (२)"), ("Referred (3)", "प्रेषण (३)"),
                ("DOR/LAMA/DAMA (4)", "DOR/LAMA/DAMA (४)"), ("Absconded (5)", "भागेको (५)"),
                ("Admitted (6)", "अन्तरङ्ग विभागमा भर्ना (६)"), ("Death (7)", "मृत्यु (७)")]),
            q("q_er_cause_immediate", "If died: immediate cause", "मृत्यु भएमा: तत्कालीन कारण"),
            q("q_er_cause_underlying", "If died: underlying cause", "मृत्यु भएमा: अन्तर्निहित कारण")]),
        section("s_er_exemption", "Cost exemption and other (columns 32-38)", "शुल्क छुट र अन्य (महल ३२-३८)", [
            coded("q_er_exemption", "Cost exemption", "शुल्क छुट", [("Full (1)", "पूर्ण (१)"), ("Partial (2)", "आंशिक (२)")]),
            q("q_er_exempted", "Total cost exempted", "छुट भएको जम्मा रकम", "Numeric", units="NRs"),
            coded("q_er_exemption_code", "Cost exemption code", "छुटको कोड", [
                ("Destitute (1)", "अति गरिब (१)"), ("Poor (2)", "गरिब (२)"), ("Disabled (3)", "अपाङ्ग (३)"),
                ("Senior citizen >60 years (4)", "ज्येष्ठ नागरिक >६० वर्ष (४)"), ("FCHV (5)", "म.स्वा.स्व.से. (५)"),
                ("Others (6)", "अन्य (६)")]),
            coded("q_er_gender_violence", "Gender violence", "लैङ्गिक हिंसा", list(YES_NO_NE.items())),
            coded("q_er_police_case", "Police case", "प्रहरी केस", list(YES_NO_NE.items()))]),
    ],
}
# shown only where the register's own instructions ask for them
questions = {c["id"]: c for s in form["sections"] for c in s["concepts"]}
questions["q_er_referred_from"]["show_if"] = when("q_er_source", "Referred in")
questions["q_er_cause_immediate"]["show_if"] = when("q_er_outcome", "Death (7)")
questions["q_er_cause_underlying"]["show_if"] = when("q_er_outcome", "Death (7)")
questions["q_er_exempted"]["show_if"] = {"join": "ANY", "conditions": [
    {"field": "q_er_exemption", "op": "is", "value": "Full (1)"}, {"field": "q_er_exemption", "op": "is", "value": "Partial (2)"}]}
questions["q_er_exemption_code"]["show_if"] = questions["q_er_exempted"]["show_if"]

if __name__ == "__main__":
    con = db.connect(":memory:")
    formdefs.load(con)
    assert len(form["metadata"]["description"]) <= 300  # the builder keeps 300 characters
    package = {"format": "aangan.form.v1", "form": form}
    imported = builder.import_form(con, package, "Aangan project")  # the builder's own checks, as a clinic would import it
    assert imported["definition"]["service"] == "emergency" and imported["definition"]["sections"], imported
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(json.dumps(package, ensure_ascii=False, indent=2) + "\n")
    print("ok", PATH, sum(len(s["concepts"]) for s in form["sections"]), "questions")
