"""Write forms/library/discharge_summary.aangan.form.v1.json: the discharge summary of the Public Health Service
Regulations 2077, Schedule 6 (Rule 8), field by field, in its order. Run from the repo root: python tools/make_discharge_summary.py"""
import json, sys
sys.path.insert(0, ".")
from register import builder, db, formdefs

def q(qid, en, ne, datatype="Text", long=False, answers=None, answers_ne=None, required=False):
    out = {"class": "Question", "ring": "", "datatype": datatype, "units": "", "name_en": en, "name_ne": ne,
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

OUTCOMES = ["Cured", "Improved", "Referred out", "Discharge on request", "Absconded", "Left against medical advice", "Died"]
OUTCOMES_NE = {"Cured": "निको भएको", "Improved": "सुधार भएको", "Referred out": "अन्यत्र पठाइएको",
               "Discharge on request": "अनुरोधमा डिस्चार्ज", "Absconded": "बिना जानकारी गएको",
               "Left against medical advice": "चिकित्सकको सल्लाह विपरीत गएको", "Died": "मृत्यु भएको"}
form = {
    "name": "discharge_summary", "label_en": "Discharge summary (Schedule 6)", "label_ne": "डिस्चार्ज सारांश (अनुसूची ६)",
    "kind": "visit", "retired": False,
    "metadata": {"author": "Aangan project", "licence": "CC BY 4.0",
                 "description": "The discharge summary for an admitted patient, field by field as in the Public Health "
                                "Service Regulations 2077, Schedule 6 (Rule 8). The patient's name, age, sex, address "
                                "and phone print from the register."},
    "sections": [
        section("s_ds_stay", "Admission", "भर्ना", [
            q("q_ds_ward", "Hospital ward", "अस्पतालको वार्ड"),
            q("q_ds_unit", "Unit", "इकाइ"),
            q("q_ds_ip_no", "IP number / hospital registration number", "भर्ना (IP) नम्बर / अस्पताल दर्ता नम्बर"),
            q("q_ds_consultant", "Treating consultant's name", "उपचार गर्ने विशेषज्ञको नाम"),
            q("q_ds_admitted_on", "Date of admission", "भर्ना मिति", "Date", required=True),
            q("q_ds_admitted_at", "Time of admission", "भर्ना समय"),
            q("q_ds_discharged_on", "Date of discharge", "डिस्चार्ज मिति", "Date", required=True),
            q("q_ds_discharged_at", "Time of discharge", "डिस्चार्ज समय")]),
        section("s_ds_diagnosis", "Diagnosis", "निदान", [
            q("q_ds_provisional", "Provisional diagnosis at the time of admission", "भर्ना गर्दाको प्रारम्भिक निदान", long=True),
            q("q_ds_final", "Final diagnosis at the time of discharge", "डिस्चार्ज गर्दाको अन्तिम निदान", long=True, required=True),
            q("q_ds_final_icd10", "ICD-10 code(s) for the final diagnosis", "अन्तिम निदानको ICD-10 कोड"),
            q("q_ds_final_icd11", "ICD-11 code(s) for the final diagnosis", "अन्तिम निदानको ICD-11 कोड")]),
        section("s_ds_course", "Illness and treatment", "रोग र उपचार", [
            q("q_ds_presenting", "Summary of presenting illness", "देखिएको रोगको सारांश", long=True),
            q("q_ds_history", "Significant past medical and surgical history", "महत्त्वपूर्ण विगतको औषधि तथा शल्यक्रिया इतिहास", long=True),
            q("q_ds_findings", "Significant clinical findings", "महत्त्वपूर्ण क्लिनिकल जाँचका नतिजा", long=True),
            q("q_ds_investigations", "Summary of key investigations with major results", "मुख्य जाँच र तिनका प्रमुख नतिजाको सारांश", long=True),
            q("q_ds_treatment", "Summary of treatment", "उपचारको सारांश", long=True),
            q("q_ds_consultations", "Speciality consultations, if any", "विशेषज्ञ परामर्श, भए", long=True),
            q("q_ds_transfusion", "Blood transfusion, if any", "रगत चढाएको, भए", long=True),
            q("q_ds_reactions", "Adverse reactions of medicines and transfusion", "औषधि र रगतको प्रतिकूल प्रतिक्रिया", long=True)]),
        section("s_ds_outcome", "At discharge", "डिस्चार्ज हुँदा", [
            q("q_ds_outcome", "Condition / outcome at discharge", "डिस्चार्ज हुँदाको अवस्था / परिणाम", "Coded",
              answers=OUTCOMES, answers_ne=OUTCOMES_NE, required=True),
            q("q_ds_further", "Further treatment and advice", "थप उपचार र सल्लाह", long=True),
            q("q_ds_follow_up", "Follow up", "फलो-अप")]),
        section("s_ds_signoff", "Prepared by", "तयार गर्ने", [
            q("q_ds_prepared_by", "Discharge summary prepared by (doctor's name)", "डिस्चार्ज सारांश तयार गर्ने चिकित्सकको नाम", required=True),
            q("q_ds_prepared_nmc", "Preparing doctor's NMC number", "तयार गर्ने चिकित्सकको NMC नम्बर", required=True),
            q("q_ds_consultant_nmc", "Consultant's NMC number", "विशेषज्ञको NMC नम्बर")]),
    ],
}
con = db.connect(":memory:")
formdefs.load(con)
package = {"format": "aangan.form.v1", "form": form}
imported = builder.import_form(con, package, "Aangan project")  # the builder's own checks, as a clinic would import it
assert imported["definition"]["sections"], imported
open("forms/library/discharge_summary.aangan.form.v1.json", "w", encoding="utf-8").write(
    json.dumps(package, ensure_ascii=False, indent=2) + "\n")
print("ok", sum(len(s["concepts"]) for s in form["sections"]), "questions")
