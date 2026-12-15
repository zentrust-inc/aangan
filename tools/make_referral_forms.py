"""Write the referral slip and the feedback referral slip of the Patient Referral National Directive 2081
(बिरामी प्रेषण राष्ट्रिय निर्देशिका २०८१, Department of Health Services, Curative Service Division), Annex 2 (प्रेषण
पुर्जा) and Annex 3 (फिर्ता प्रेषण पुर्जा), field by field, in their order, as library forms:

    forms/library/referral_slip.aangan.form.v1.json
    forms/library/feedback_referral_slip.aangan.form.v1.json

The patient's name, age, sex, contact number and address print from the register, as the slips ask. The signature
and stamp boxes are printed as lines to sign on paper. Run from the repo root: python tools/make_referral_forms.py"""
import json
import sys

sys.path.insert(0, ".")
from register import builder, db, formdefs  # noqa: E402

def q(qid, en, ne, datatype="Text", long=False, answers=None, answers_ne=None, required=False, units=""):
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


YES_NO = ["Yes", "No"]
YES_NO_NE = {"Yes": "हो", "No": "होइन"}

# Annex 2: the referral slip, sent with the patient
referral = {
    "name": "referral_slip", "label_en": "Referral slip (Referral Directive 2081, Annex 2)",
    "label_ne": "प्रेषण पुर्जा (प्रेषण निर्देशिका २०८१, अनुसूची २)", "kind": "visit", "retired": False,
    "metadata": {"author": "Aangan project", "licence": "CC BY 4.0",
                 "description": "The referral slip of the Patient Referral National Directive 2081 (Department of "
                                "Health Services), Annex 2, field by field in its order. The patient's name, age, sex, "
                                "phone and address print from the register; signatures print as lines."},
    "sections": [
        section("s_rf_slip", "Referral", "प्रेषण", [
            q("q_rf_urgency", "Referral", "प्रेषणको किसिम", "Coded", answers=["Routine", "Urgent", "Emergency"],
              answers_ne={"Routine": "नियमित", "Urgent": "तोकिएको समयमा उपचार गर्नुपर्ने", "Emergency": "आकस्मिक"},
              required=True),
            q("q_rf_institution_address", "Address of this health institution", "यस स्वास्थ्य संस्थाको ठेगाना"),
            q("q_rf_number", "Referral No.", "प्रेषण नम्बर"),
            q("q_rf_department", "Department", "विभाग"),
            q("q_rf_focal_name", "Focal person: name", "सम्पर्क व्यक्ति: नाम"),
            q("q_rf_focal_contact", "Focal person: contact no.", "सम्पर्क व्यक्ति: सम्पर्क नम्बर")]),
        section("s_rf_status", "Status of patient at time of referral", "प्रेषण गर्दा बिरामीको अवस्था", [
            q("q_rf_stable", "Stable or unstable", "स्थिर वा अस्थिर", "Coded", answers=["Stable", "Unstable"],
              answers_ne={"Stable": "स्थिर", "Unstable": "अस्थिर"}),
            q("q_rf_bp", "BP", "रक्तचाप"),
            q("q_rf_weight", "Wt.", "तौल", "Numeric", units="kg"),
            q("q_rf_spo2", "Oxygen saturation", "अक्सिजन स्याचुरेसन", "Numeric", units="%"),
            q("q_rf_gcs", "Neurological status: GCS", "स्नायु अवस्था: GCS"),
            q("q_rf_avpu", "Neurological status", "स्नायु अवस्था", "Coded",
              answers=["Alert", "Responds to verbal stimuli", "Responds to pain", "Unresponsive"],
              answers_ne={"Alert": "सचेत", "Responds to verbal stimuli": "बोलाउँदा प्रतिक्रिया दिने",
                          "Responds to pain": "दुखाइमा प्रतिक्रिया दिने", "Unresponsive": "प्रतिक्रिया नदिने"})]),
        section("s_rf_clinical", "Clinical details", "क्लिनिकल विवरण", [
            q("q_rf_complaints", "Chief complaints", "मुख्य समस्या", long=True),
            q("q_rf_findings", "Relevant clinical findings", "सम्बन्धित क्लिनिकल जाँचका नतिजा", long=True),
            q("q_rf_diagnosis", "Provisional diagnosis", "प्रारम्भिक निदान", long=True, required=True),
            q("q_rf_lab", "Relevant lab findings", "सम्बन्धित प्रयोगशाला नतिजा", long=True),
            q("q_rf_radiology", "Radiological findings", "रेडियोलोजी नतिजा", long=True),
            q("q_rf_treatment", "Treatment received (medicines, procedures, operation etc.)",
              "पाएको उपचार (औषधि, प्रक्रिया, शल्यक्रिया आदि)", long=True),
            q("q_rf_instructions", "Special instructions", "विशेष निर्देशन", long=True),
            q("q_rf_reasons", "Reasons for referral", "प्रेषणका कारण", long=True, required=True),
            q("q_rf_service", "Service to be received: specialist / department", "पाउनुपर्ने सेवा: विशेषज्ञ / विभाग")]),
        section("s_rf_referrer", "Referrer", "प्रेषण गर्ने", [
            q("q_rf_referrer", "Referrer: name", "प्रेषण गर्नेको नाम", required=True),
            q("q_rf_referrer_post", "Referrer: post", "प्रेषण गर्नेको पद"),
            q("q_rf_referrer_council", "Referrer: council regd. no.", "प्रेषण गर्नेको परिषद् दर्ता नम्बर")]),
        section("s_rf_to", "Referred health facility", "प्रेषण गरिएको स्वास्थ्य संस्था", [
            q("q_rf_to_name", "Name", "नाम", required=True),
            q("q_rf_to_address", "Address", "ठेगाना"),
            q("q_rf_to_focal", "Focal person name", "सम्पर्क व्यक्तिको नाम"),
            q("q_rf_to_contact", "Contact number", "सम्पर्क नम्बर")]),
        section("s_rf_escort", "Going with the patient", "बिरामीसँग जाने", [
            q("q_rf_attendant", "Person attending the client: name", "बिरामीसँगको व्यक्ति: नाम"),
            q("q_rf_attendant_relation", "Person attending the client: relation", "बिरामीसँगको व्यक्ति: नाता"),
            q("q_rf_counselling", "Counselling", "परामर्श", "Coded", answers=YES_NO, answers_ne=YES_NO_NE),
            q("q_rf_consent", "Informed consent attached", "सुसूचित मन्जुरी संलग्न", "Coded", answers=YES_NO, answers_ne=YES_NO_NE),
            q("q_rf_transport", "Type of transportation", "यातायातको किसिम", "Coded", answers=["Ambulance", "Others"],
              answers_ne={"Ambulance": "एम्बुलेन्स", "Others": "अन्य"}),
            q("q_rf_transport_category", "Transportation: category", "यातायात: वर्ग"),
            q("q_rf_driver", "Name of driver", "चालकको नाम"),
            q("q_rf_driver_contact", "Driver: contact no.", "चालकको सम्पर्क नम्बर"),
            q("q_rf_escort_name", "Accompanied health professional: name", "साथमा जाने स्वास्थ्यकर्मी: नाम"),
            q("q_rf_escort_contact", "Accompanied health professional: contact no.", "साथमा जाने स्वास्थ्यकर्मी: सम्पर्क नम्बर"),
            q("q_rf_referred_on", "Referred date", "प्रेषण मिति", "Date", required=True),
            q("q_rf_referred_at", "Referred time", "प्रेषण समय")]),
    ],
}

# Annex 3: the feedback referral slip, sent back by the facility that received the patient
feedback = {
    "name": "feedback_referral_slip", "label_en": "Feedback referral slip (Referral Directive 2081, Annex 3)",
    "label_ne": "फिर्ता प्रेषण पुर्जा (प्रेषण निर्देशिका २०८१, अनुसूची ३)", "kind": "visit", "retired": False,
    "metadata": {"author": "Aangan project", "licence": "CC BY 4.0",
                 "description": "The feedback referral slip of the Patient Referral National Directive 2081 "
                                "(Department of Health Services), Annex 3, field by field in its order. The client's "
                                "details print from the register; signatures and seal print as lines."},
    "sections": [
        section("s_rb_slip", "This health facility", "यो स्वास्थ्य संस्था", [
            q("q_rb_address", "Address", "ठेगाना"),
            q("q_rb_contact", "Contact no.", "सम्पर्क नम्बर")]),
        section("s_rb_received", "Referral received", "प्राप्त प्रेषण", [
            q("q_rb_referred_on", "Date referred", "प्रेषण मिति", "Date"),
            q("q_rb_referrer_hf", "Referred from referrer HF", "प्रेषण गर्ने स्वास्थ्य संस्था"),
            q("q_rb_received_on", "Received in this facility", "यस संस्थामा प्राप्त मिति", "Date", required=True),
            q("q_rb_received_at", "Received time", "प्राप्त समय")]),
        section("s_rb_services", "Provided services", "दिइएका सेवा", [
            q("q_rb_medicines", "Medicines", "औषधि", long=True),
            q("q_rb_procedures", "Procedures / operations", "प्रक्रिया / शल्यक्रिया", long=True),
            q("q_rb_investigations", "Investigations / diagnostics", "जाँच / निदान परीक्षण", long=True),
            q("q_rb_diagnosis", "Final diagnosis", "अन्तिम निदान", long=True, required=True),
            q("q_rb_continuation", "Continuation and additional treatment / services / special instructions if any to be provided",
              "निरन्तरता र थप उपचार / सेवा / विशेष निर्देशन, भए", long=True)]),
        section("s_rb_back_to", "Organization referred back", "फिर्ता प्रेषण गरिएको संस्था", [
            q("q_rb_to_name", "Name", "नाम", required=True),
            q("q_rb_to_address", "Address", "ठेगाना"),
            q("q_rb_to_contact", "Contact person", "सम्पर्क व्यक्ति")]),
        section("s_rb_by", "Person referring back", "फिर्ता प्रेषण गर्ने", [
            q("q_rb_by_name", "Name", "नाम", required=True),
            q("q_rb_by_post", "Post / specialty", "पद / विशेषज्ञता"),
            q("q_rb_by_contact", "Contact no.", "सम्पर्क नम्बर"),
            q("q_rb_by_date", "Date", "मिति", "Date", required=True),
            q("q_rb_by_time", "Time", "समय")]),
        section("s_rb_attendant", "Client attending person", "बिरामीसँगको व्यक्ति", [
            q("q_rb_attendant", "Name", "नाम"),
            q("q_rb_attendant_relation", "Relation", "नाता"),
            q("q_rb_satisfaction", "Level of satisfaction", "सन्तुष्टिको स्तर")]),
    ],
}

con = db.connect(":memory:")
formdefs.load(con)
for form in (referral, feedback):
    assert len(form["metadata"]["description"]) <= 300  # the builder keeps 300 characters
    package = {"format": "aangan.form.v1", "form": form}
    imported = builder.import_form(con, package, "Aangan project")  # the builder's own checks, as a clinic would import it
    assert imported["definition"]["sections"], imported
    path = f"forms/library/{form['name']}.aangan.form.v1.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(package, ensure_ascii=False, indent=2) + "\n")
    print("ok", path, sum(len(s["concepts"]) for s in form["sections"]), "questions")
