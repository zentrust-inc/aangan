"""Builds register/dictionary/concepts.csv and forms.csv (draft v0.5).

Edit this file or the CSVs; the CSVs are what the app reads.
Columns follow OpenMRS concept fields, minus normal/critical ranges (no
"abnormal" flags anywhere). absolute_low/high only catch typing mistakes.
"""
import csv, os

OUT = os.path.join(os.path.dirname(__file__), "..", "register", "dictionary")
C = []  # id, class, ring, datatype, units, name_en, name_ne, synonyms, answers, abs_low, abs_high, set, note,
#        dimension (one of the eight, for signs and the yearly check), replaced_by (merged into another item)
DIMENSIONS = ["physical", "emotional", "intellectual", "social", "spiritual", "occupational", "financial"]  # environmental skipped (person, 2026-12-03): it touches everyone and cannot be avoided


def add(cid, cls, ring, dtype, en, ne="", units="", syn="", answers="", lo="", hi="", group="", note="", dim="",
        replaced_by=""):
    assert not dim or dim in DIMENSIONS, dim
    C.append(dict(id=cid, class_=cls, ring=ring, datatype=dtype, units=units, name_en=en, name_ne=ne,
                  synonyms=syn, answers=answers, absolute_low=lo, absolute_high=hi, set=group, note=note,
                  dimension=dim, replaced_by=replaced_by))


# ---------------- identity (no ring: who the person is, not a measure) ---------
for cid, en, ne, dt, syn in [
    ("name", "Full name", "नाम / थर", "Text", ""),
    ("first_name", "First name", "नाम", "Text", ""),
    ("middle_name", "Middle name", "बीचको नाम", "Text", ""),
    ("last_name", "Last name", "थर", "Text", "surname"),
    ("prefix", "Prefix", "सम्बोधन", "Coded", ""),
    ("sex", "Sex", "लिङ्ग", "Coded", "gender"),
    ("dob", "Date of birth", "जन्म मिति", "Date", "DOB"),
    ("age_stated", "Age (as told)", "उमेर", "Numeric", "age"),
    ("mobile", "Mobile number", "मोबाइल नम्बर", "Text", "phone, contact"),
    ("phone_other", "Other phone", "अर्को फोन", "Text", "home phone, work phone"),
    ("email", "E-mail", "इमेल", "Text", ""),
    ("abhilekh_id", "Abhilekh ID", "अभिलेख आईडी", "Text", "patient portal"),
    ("clinic_id", "Clinic number", "क्लिनिक नम्बर", "Text", "MRN, patient number"),
]:
    add(cid, "Demographic", "", dt, en, ne, syn=syn,
        answers={"prefix": "Mr.|Ms.|Mrs.|Dr.", "sex": "Male|Female|Other"}.get(cid, ""), group="identity")

# address: Nepal hierarchy -> land/ecology ring (where the person lives)
# Province -> District -> Municipality -> Ward come from places.csv (local-states-nepal, MIT); tole is free text
for cid, en, ne, dt in [("province", "Province", "प्रदेश", "Text"), ("district", "District", "जिल्ला", "Text"),
                        ("municipality", "Municipality / rural municipality", "नगरपालिका / गाउँपालिका", "Text"),
                        ("ward", "Ward", "वडा नं.", "Numeric"), ("tole", "Tole / village", "टोल / गाउँ", "Text"),
                        ("address_text", "Address (as written)", "ठेगाना", "Text")]:
    add(cid, "Demographic", "land", dt, en, ne, group="address", **({"lo": 1, "hi": 40} if cid == "ward" else {}))

# relationships ring
add("referred_by", "Social", "relationships", "Text", "Referred by", "रेफर गर्ने व्यक्ति", syn="reference, referral")
add("accompanied_by", "Social", "relationships", "Text", "Came with", "साथमा आएको व्यक्ति", syn="accompanied by, companion")
add("household", "Social", "relationships", "Text", "Who lives at home", "घरमा को-को छन्?", syn="family members, household")
add("children", "Social", "relationships", "Text", "Sons and daughters", "छोरा छोरी", syn="children, kids")
add("marital_status", "Social", "relationships", "Coded", "Marital status", "वैवाहिक स्थिति",
    answers="Single|Married|Widowed|Separated|Divorced")
add("emergency_contact", "Social", "relationships", "Text", "Emergency contact", "आपतकालीन सम्पर्क")
# community / work ring
add("profession", "Social", "community", "Text", "Profession", "पेशा", syn="occupation, job, work")
add("employment", "Social", "community", "Coded", "Employment", "रोजगारी", answers="Employed|Business|Homemaker|Student|Retired|Not working")

# ---------------- marker ring: vitals and labs ----------------
VIT = [
    ("height", "Height", "उचाई", "cm", "", 50, 230),
    ("weight", "Weight", "तौल", "kg", "", 15, 300),
    ("waist", "Waist", "पेटको गोलाई", "cm", "waist circumference", 40, 200),
    ("sbp", "Systolic BP", "माथिल्लो रक्तचाप", "mmHg", "BP, blood pressure", 60, 260),
    ("dbp", "Diastolic BP", "तल्लो रक्तचाप", "mmHg", "BP, blood pressure", 30, 160),
    ("pulse", "Pulse", "नाडी", "/min", "heart rate", 30, 200),
    ("spo2", "Oxygen saturation", "अक्सिजन", "%", "SpO2", 50, 100),
    ("temperature", "Temperature", "ज्वरो / तापक्रम", "°C", "", 33, 43),
    ("resp_rate", "Breathing rate", "श्वास दर", "/min", "respiratory rate", 6, 60),
]
for cid, en, ne, u, syn, lo, hi in VIT:
    add(cid, "Vital", "body" if cid in ("height", "weight", "waist") else "marker", "Numeric", en, ne, u, syn, lo=lo, hi=hi, group="vitals")

LAB = [
    ("glucose", "Glucose (fasting)", "बिहान खाली पेटको सुगर", "mg/dL", "sugar, FBS, blood sugar", 20, 800),
    ("glucose_pp", "Glucose (after meal)", "खाना पछिको सुगर", "mg/dL", "PP sugar, PPBS", 20, 900),
    ("hba1c", "HbA1c", "तीन महिनाको सुगर", "%", "A1c, glycated haemoglobin", 3, 20),
    ("insulin", "Insulin (fasting)", "इन्सुलिन", "µIU/mL", "", 0.1, 500),
    ("tg", "Triglycerides", "ट्राइग्लिसराइड", "mg/dL", "TG", 10, 5000),
    ("hdl", "HDL", "एचडीएल", "mg/dL", "good cholesterol", 5, 150),
    ("ldl", "LDL", "एलडीएल", "mg/dL", "", 5, 400),
    ("total_cholesterol", "Total cholesterol", "कोलेस्ट्रोल", "mg/dL", "cholesterol", 50, 600),
    ("creatinine", "Creatinine", "क्रियाटिनिन", "mg/dL", "kidney", 0.1, 20),
    ("uric_acid", "Uric acid", "युरिक एसिड", "mg/dL", "gout", 0.5, 20),
    ("alt", "ALT (SGPT)", "एसजीपीटी", "U/L", "SGPT, liver", 1, 3000),
    ("ast", "AST (SGOT)", "एसजीओटी", "U/L", "SGOT, liver", 1, 3000),
    ("ggt", "GGT", "जीजीटी", "U/L", "liver", 1, 3000),
    ("hscrp", "hsCRP", "सीआरपी", "mg/L", "CRP, inflammation", 0, 300),
    ("urine_protein", "Urine protein", "पिसाबमा प्रोटिन", "mg/dL", "", 0, 2000),
    ("urine_creatinine", "Spot urine creatinine", "पिसाबको क्रियाटिनिन", "mg/dL", "", 1, 1000),
    ("urine_albumin", "Urine albumin", "पिसाबमा एल्बुमिन", "mg/L", "microalbumin, ACR", 0, 5000),
    ("tsh", "TSH", "थाइराइड (TSH)", "mIU/L", "thyroid", 0.001, 200),
    ("ft3", "FT3", "थाइराइड (FT3)", "pg/mL", "thyroid", 0.5, 30),
    ("ft4", "FT4", "थाइराइड (FT4)", "ng/dL", "thyroid", 0.1, 10),
    ("haemoglobin", "Haemoglobin", "हेमोग्लोबिन", "g/dL", "Hb, blood count", 2, 25),
    ("vitamin_d", "Vitamin D", "भिटामिन डी", "ng/mL", "", 1, 200),
    ("vitamin_b12", "Vitamin B12", "भिटामिन बी१२", "pg/mL", "", 50, 3000),
]
PANEL = {"glucose": "glycaemic", "glucose_pp": "glycaemic", "hba1c": "glycaemic", "insulin": "glycaemic",
         "tg": "lipid", "hdl": "lipid", "ldl": "lipid", "total_cholesterol": "lipid",
         "creatinine": "kidney", "uric_acid": "kidney", "alt": "liver", "ast": "liver", "ggt": "liver",
         "hscrp": "inflammation", "urine_protein": "urine", "urine_creatinine": "urine", "urine_albumin": "urine",
         "tsh": "thyroid", "ft3": "thyroid", "ft4": "thyroid", "haemoglobin": "blood count",
         "vitamin_d": "vitamins", "vitamin_b12": "vitamins"}
# multiply a value in SI units by this factor to get the unit stored here
SI = {"glucose": ("mmol/L", 18.0), "glucose_pp": ("mmol/L", 18.0), "tg": ("mmol/L", 88.57),
      "hdl": ("mmol/L", 38.67), "ldl": ("mmol/L", 38.67), "total_cholesterol": ("mmol/L", 38.67),
      "creatinine": ("µmol/L", 1 / 88.4), "uric_acid": ("µmol/L", 1 / 59.48), "hba1c": ("mmol/mol", None)}
for cid, en, ne, u, syn, lo, hi in LAB:
    note = ""
    if cid in SI:
        su, f = SI[cid]
        note = f"also accepts {su}" + (f" (× {f:.4g})" if f else " (IFCC: % = mmol/mol × 0.0915 + 2.15)")
    add(cid, "Lab", "marker", "Numeric", en, ne, u, syn, lo=lo, hi=hi, group=f"panel: {PANEL[cid]}", note=note)

# computed (Rule datatype): shown as structure, never typed
for cid, en, note in [
    ("bmi", "BMI", "weight / height²"), ("homa_ir", "HOMA-IR", "glucose × insulin / 405"),
    ("tg_hdl", "TG/HDL ratio", "tg / hdl"), ("tyg", "TyG index", "ln(tg × glucose / 2)"),
    ("whtr", "Waist-to-height ratio", "waist / height"), ("egfr", "eGFR", "CKD-EPI 2021, no race term"),
    ("upcr", "Urine protein/creatinine", "urine_protein / urine_creatinine"), ("acr", "Albumin/creatinine", "urine_albumin / urine_creatinine"),
]:
    add(cid, "Computed", "marker", "Rule", en, note=note, group="computed")

# ---------------- Zen Wellbeing checklist (first visit and every follow-up) -----
# (id, ring, English, Nepali exactly as on the form)
CHECK = [
    # column 1
    ("thirst", "body", "Very thirsty or dry mouth", "धेरै तिर्खा लाग्ने वा मुख सुक्ने"),
    ("dry_mouth", "body", "Dry mouth", "मुख सुक्ने"),
    ("sweating", "body", "Sweating a lot", "धेरै पसिना आउने"),
    ("sleepy_after_lunch", "body", "Sleepy after lunch", "दिउँसो खाना खाएपछि निद्रा लाग्ने"),
    ("fatigue", "body", "Very tired", "अत्यधिक थकाइ लाग्ने"),
    ("hard_to_wake", "body", "Hard to get up in the morning", "बिहान उठ्न गाह्रो हुने"),
    ("poor_sleep", "body", "Not sleeping well", "निद्रा राम्रो नलाग्ने"),
    ("quick_anger", "mind", "Angry quickly over small things", "सानातिना कुरामा पनि चाँडै रिस उठने"),
    ("anger_unexpressed", "mind", "Can't express anger, however strong", "जतिसुकै रिस उठे पनि ब्यक्त गर्न नसक्ने"),
    ("follows_others", "relationships", "Goes along with others rather than asking", "प्रश्न गर्नु भन्दा अरूको लहलहमा लाग्ने"),
    ("only_own_view", "mind", "Only my way feels right", "आफ्नैं निर्णय मात्र सही लाग्ने, सबै कुरा आफूले भनेजस्तै हुनु पर्ने"),
    ("negative_view", "mind", "Sees and talks about everything negatively", "जुनसुकै कुरालाई पनि नकारात्मक ढंगले हेर्ने र गुनासो गर्ने"),
    ("must_be_happy", "mind", "Must always be happy or positive", "सधैं खुसी हुनैपर्ने वा सकारात्मक हुनै पर्ने"),
    ("worry_future", "mind", "Worries a lot about the future", "भविष्यका बारेमा धेरै चिन्ता लिने"),
    ("regret_past", "mind", "Regrets the past", "बितेका कुरालाई सम्झेर पश्चाताप गर्ने"),
    ("seeks_praise", "relationships", "Seeks praise, can't take criticism", "निरन्तर प्रशंसा खोज्ने, आलोचना सुन्न नसक्ने"),
    ("appear_good", "community", "Tries to look good in society", "समाजमा आफुलाई असल देखाउन खोज्ने"),
    ("cant_say_no", "relationships", "Can't say \"no\"", "कसैलाई “नाइँ” भन्न नसक्ने"),
    ("cant_open_up", "relationships", "Can't speak their mind openly", "आफ्नो मनको कुरा खुलेर ब्यक्त गर्न नसक्ने"),
    ("hidden_pain_smile", "mind", "Hides inner pain behind a smile", "मनको पिडा लुकाएर मुसुक्क हास्ने"),
    ("fear_insecurity", "mind", "Troubled by fear and insecurity", "डर तथा असुरक्षाको भावनाले सताउने"),
    ("memory_decline", "organ", "Memory getting weaker", "सम्झिने क्षमतामा कमि आउने"),
    # column 2
    ("eats_when_full", "body", "Keeps wanting to eat even when full", "खानाले पेट भरेपनि के खाउँ, के खाउँ हुने"),
    ("eating_eases_stress", "mind", "Eating reduces stress", "खाना खाए पछि तनाव कम हुने"),
    ("must_go_my_way", "relationships", "Everything must go my way", "सबै कुरा आफूले भनेजस्तै हुनु पर्ने"),
    ("compares_self", "relationships", "Compares self with others", "आफुलाई अरुसँग तुलना गर्ने"),
    ("worry_others_think", "relationships", "Worries what others think or say", "अरूले के सोच्छन् वा के भन्छन् भनेर चिन्ता लिने"),
    ("endures_silently", "relationships", "Silently bears whatever others say", "जसले जे भने पनि चुपचाप सहेर बस्ने"),
    ("fears_leaving_comfort", "mind", "Afraid to leave the comfort zone", "आरामको क्षेत्रबाट बाहिर निस्कन डराउने"),
    ("prefers_alone", "relationships", "Likes being alone for long periods", "लामो समय एक्लै बस्न मन पराउने"),
    ("says_understood", "relationships", "Says \"understood\" without understanding, can't ask", "नबुझे पनि बुझे भन्ने वा प्रश्न सोध्न नसक्ने"),
    ("always_complains", "mind", "Always complains about everything", "जहिले पनि जे कुराको पनि गुनासो गर्ने"),
    ("hesitates_help", "relationships", "Hesitant or shy to take help", "अरुसँग सहयोग लिन हिच्किचाउने/लाज मान्ने"),
    ("life_empty", "meaning", "Life feels empty or incomplete", "जिन्दगी देखि बिरक्त वा अधुरो लाग्ने"),
    ("self_blame", "mind", "Blames self even when right", "आफु सहि भएपनि आफैलाई दोषी ठान्ने"),
    ("blames_others", "relationships", "Hides own mistakes, blames others", "आफ्नो गल्ती लुकाएर अरुलाई दोषी देखाउने"),
    ("children_obey", "relationships", "Makes children follow only their word", "छोराछोरीलाई आफ्नो मात्र कुरा मान्न लगाउने"),
    ("no_responsibility", "community", "Takes no responsibility for anything", "कुनै पनि कुराको जिम्मेवारी नलिने"),
    ("fears_criticism", "relationships", "Afraid someone will say something", "कसैले मलाई केही भन्छ कि भनेर डराउने"),
    ("others_first", "relationships", "Puts others' wishes before own", "आफ्नो भन्दा अरुको चाहनालाई प्राथमिकता दिने"),
    ("often_ill", "body", "Often ill (fever, colds)", "बारम्बार बिरामी हुने (जोरो, रुघाखोकी)"),
    ("breathless_stairs", "organ", "Breathless climbing stairs", "भर्‍याङ चढ्दा सास फुल्ने"),
    ("slow_healing", "body", "Wounds heal slowly", "घाउ चोटपटक चाँडो निको नहुने"),
    # column 3
    ("ear_problem", "organ", "Ringing, poor hearing or ear pain", "कान बज्ने, कम सुन्ने वा दुख्ने"),
    ("low_libido", "body", "Less sexual desire or ability", "यौन इच्छा वा क्षमतामा कमि हुने"),
    ("gum_teeth", "organ", "Gum and teeth problems increasing", "गिँजा, दाँतका समस्याहरू बढ्ने"),
    ("losing_weight", "body", "Losing weight", "दुब्लाउँदै जाने"),
    ("joint_pain", "body", "Joint pain or swelling", "शरिरका जोर्नीहरु दुख्ने वा सुन्निने"),
    ("back_pain", "body", "Back or waist pain", "ढाड, कम्मर दुख्ने वा असजिलो हुने"),
    ("leg_cramps", "body", "Leg cramps", "खुट्टा बाउडिने वा फर्कने"),
    ("swelling", "organ", "Swelling under eyes or of legs", "आँखा मुनि वा खुट्टा सुन्निने"),
    ("vision_problem", "organ", "Eyesight getting worse", "आँखाको दृष्टिमा खराबी आउने"),
    ("headache", "body", "Frequent headaches", "बारम्बार टाउको दुख्ने"),
    ("dizziness", "body", "Frequent dizziness", "बारम्बार रिँगटा लाग्ने"),
    ("dry_skin", "organ", "Dry, itchy skin", "छाला सुख्खा हुने, चिलाउने"),
    ("hair_loss", "body", "Losing a lot of hair", "कपाल अधिक मात्रामा झर्ने"),
    ("cold_hands_feet", "body", "Hands and feet feel cold", "हात खुट्टा चिसो भएको महसूस हुने"),
    ("irregular_heartbeat", "organ", "Irregular heartbeat", "मुटुको धड्कन अनियमित हुने"),
    ("diarrhoea", "organ", "Diarrhoea now and then", "बेला बेलामा झाडा-पखाला लाग्ने"),
    ("constipation", "organ", "Constipation", "कब्जियत हुने"),
    ("bloating", "organ", "Bloated or burning stomach", "पेट धुस्स हुने वा पोल्ने"),
    ("heartburn", "organ", "Burning in chest or throat, sour water or burping", "छाती तथा घाँटी पोल्ने, अमिलो पानी र डकार आउने"),
    ("tingling", "organ", "Tingling, burning or numb hands and feet", "हातखुट्टा झम्झमाउने, पोल्ने वा निदाँउने"),
    ("sour_burps", "organ", "Sour water and burping", "अमिलो पानी र डकार आउने"),
    ("bad_breath", "organ", "Bad breath", "सास अथवा मुख गन्हाउने"),
    ("irregular_periods", "organ", "Irregular periods", "महिनावारी अनियमित हुने"),
]
# v0.5: five pairs merged (person, 2026-12-03). The second of each pair keeps its wording but is no longer on the
# form; its old answers stay as written and count with the merged item.
MERGED = {"dry_mouth": "thirst", "must_go_my_way": "only_own_view", "always_complains": "negative_view",
          "fears_criticism": "worry_others_think", "sour_burps": "heartburn"}
# one main dimension per sign (of the eight); anything not listed here is physical
DIM = {
    "emotional": "quick_anger anger_unexpressed must_be_happy worry_future regret_past hidden_pain_smile fear_insecurity "
                 "eating_eases_stress self_blame",
    "intellectual": "only_own_view must_go_my_way negative_view always_complains fears_leaving_comfort says_understood",
    "social": "follows_others seeks_praise appear_good cant_say_no cant_open_up compares_self worry_others_think "
              "fears_criticism endures_silently prefers_alone hesitates_help blames_others children_obey others_first",
    "spiritual": "life_empty",
    "occupational": "no_responsibility",
}
DIM_OF = {cid: d for d, ids in DIM.items() for cid in ids.split()}
for cid, ring, en, ne in CHECK:
    cls = "Symptom" if ring in ("body", "organ") else "Pattern"
    note = "ticked on paper; intensity added in the app (blank = not present)"
    if cid in MERGED:
        note = f"merged into {MERGED[cid]} in v0.5; old answers kept"
    add(cid, cls, ring, "Coded", en, ne, answers="Mild|Moderate|Strong", group="zen_checklist", note=note,
        dim=DIM_OF.get(cid, "physical"), replaced_by=MERGED.get(cid, ""))
assert len([c for c in C if c["set"] == "zen_checklist" and not c["replaced_by"]]) == 61

# ---------------- yearly check (v0.5): asked once a year with the standard lab panel ----------------
# Part A: any Yes or Sometimes and the doctor talks first, before the yearly sentence.
# Parts B and D: a starting point for the conversation; they do not change the sentence. Nepali is a draft.
YEARLY = [
    ("yc_hospital", "body", "physical", "A hospital stay in the past year", "पछिल्लो एक वर्षमा अस्पताल भर्ना हुनुपरेको", "Yes or Sometimes: talk first, before the yearly sentence"),
    ("yc_chest_pain", "organ", "physical", "Chest pain, pressure or tightness when walking or working, easing with rest",
     "हिँड्दा वा काम गर्दा छाती दुख्ने, थिचिने वा कस्सिने, आराम गर्दा कम हुने", "Yes or Sometimes: talk first, before the yearly sentence"),
    ("yc_low_sugar", "body", "physical", "Shaking, sweating or confusion that eased after eating something sweet",
     "गुलियो खाएपछि ठीक हुने काँप्ने, पसिना आउने वा अलमलिने भएको", "Yes or Sometimes: talk first, before the yearly sentence. Ask only if on insulin or a sulfonylurea"),
    ("yc_money", "community", "financial", "Worry about money, debt, or affording medicines",
     "पैसा, ऋण वा औषधि किन्ने खर्चको चिन्ता", ""),
    ("yc_work", "community", "occupational", "Work with no rest day, fear of losing work, or no role since retiring",
     "आराम बिनाको काम, काम गुम्ने डर, वा अवकाशपछि भूमिका नभएको", ""),
    ("yc_family_abroad", "relationships", "social", "Children or close family living abroad",
     "छोराछोरी वा नजिकका परिवार विदेशमा", ""),
    ("yc_caring", "relationships", "social", "Caring for a sick or elderly family member",
     "बिरामी वा वृद्ध परिवारको हेरचाह गर्नुपर्ने", ""),
    ("yc_home_conflict", "relationships", "emotional", "Conflict or tension at home", "घरमा झगडा वा तनाव", ""),
    ("yc_someone_to_talk", "relationships", "social", "There is someone I can talk to openly",
     "मनको कुरा खुलेर भन्न सकिने कोही छ", "A No is worth talking about"),
    ("yc_peace", "meaning", "spiritual", "Something gives me peace (prayer, nature, music, anything)",
     "मनलाई शान्ति दिने केही छ (पूजा, प्रकृति, सङ्गीत, जे पनि)", "A No is worth talking about"),
]
for cid, ring, dim, en, ne, note in YEARLY:
    add(cid, "Screening", ring, "Coded", en, ne, answers="Yes|Sometimes|No", group="yearly_check", note=note, dim=dim)

# ---------------- other questions on the form ----------------
add("diabetes_since", "History", "body", "Text", "Diabetes since", "तपाई कहिलेदेखि मधुमेहबाट पीडित हुनुहुन्छ?", syn="duration of diabetes, T2D duration")
add("sugar_checks", "History", "body", "Text", "Sugar checks per week and when", "तपाई हप्तामा कति पटक र कुन समयमा सुगर जाँच्नुहुन्छ?", syn="home glucose, SMBG")
add("nocturia", "Symptom", "organ", "Numeric", "Times up at night to urinate", "तपाई कति चोटि राति उठेर पिसाब फेर्नुहुन्छ?", "times/night", lo=0, hi=20)
add("family_diabetes", "History", "relationships", "Text", "Diabetes in the family", "परिवारको सदस्य मध्य कसैलाई मधुमेह छ?", syn="family history")
add("habits_cant_live_without", "Habit", "mind", "Text", "Habits they can't do without", "राम्रा वा नराम्रा बानी जसबिना आनन्दले बस्न नसक्ने", syn="addiction, habit")
add("other_info", "Note", "", "Text", "Anything else they want to tell us", "अन्य महत्त्वपूर्ण सूचना")
add("doctor_note", "Note", "", "Text", "Doctor's note", "डाक्टरको टिप्पणी", note="what was talked about and decided at this visit")
add("consent", "Admin", "", "Boolean", "Consent signed", "सहमति र हस्ताक्षर", note="photo of the signed paper attached to the visit")

# food diary (Aahar): each slot has time + what
for cid, en, ne in [("breakfast", "Breakfast", "बिहानको नास्ता"), ("snack_morning", "Morning snack", "खाजा"),
                    ("lunch", "Morning meal (bhat)", "बिहानको खाना"), ("snack_afternoon", "Afternoon snack", "खाजा"),
                    ("dinner", "Evening meal", "रातीको खाना"), ("snack_night", "Night snack", "खाजा")]:
    add(f"meal_{cid}", "Food", "body", "Text", en, ne, note="time + food and drinks", group="food_diary")

# other illnesses: condition + since when (repeating)
add("condition", "Diagnosis", "body", "Coded", "Other health problem", "अन्य स्वास्थ्य समस्याहरू", answers="Type 2 diabetes|Prediabetes|Type 1 diabetes|Gestational diabetes|High blood pressure|High cholesterol / triglycerides|Fatty liver|Hypothyroidism|Hyperthyroidism|Thyroid nodule|PCOS|Obesity|Gout / high uric acid|Chronic kidney disease|Kidney stone|Coronary heart disease|Heart attack (past)|Heart failure|Stroke (past)|Atrial fibrillation|Peripheral artery disease|Diabetic eye disease|Cataract|Glaucoma|Diabetic nerve damage|Foot ulcer (past)|Erectile difficulty|Asthma|COPD|Sleep apnoea|Tuberculosis (past)|Acid reflux / gastritis|Irritable bowel|Gallstones / gallbladder removed|Hepatitis B|Hepatitis C|Anaemia|Vitamin B12 deficiency|Vitamin D deficiency|Osteoarthritis|Rheumatoid arthritis|Osteoporosis|Frozen shoulder|Back / disc problem|Depression|Anxiety|Insomnia|Migraine|Enlarged prostate|Cancer (past or present)|Psoriasis / skin condition|Hysterectomy|Other",
    note="list grows from use; ICD-10 code can be added later", group="conditions")
add("condition_since", "Diagnosis", "body", "Text", "Known since (year, or how long: 10 yr)", "कहिले देखि (साल वा कति वर्ष)", group="conditions")
add("condition_first_med", "Diagnosis", "body", "Text", "First medicine for it", "यसको पहिलो औषधी", group="conditions",
    syn="first drug, started on")
add("condition_first_med_start", "Diagnosis", "body", "Text", "First medicine started (year, or how long: 10 yr)",
    "पहिलो औषधी कहिले सुरु (साल वा कति वर्ष)", group="conditions")

# medicines: one drug order per row, OpenMRS/Bahmni style (drug, dose, frequency, timing, route, duration, start/stop)
add("medicine", "Drug", "body", "Coded", "Medicine", "औषधी", note="answers = clinic list + DDA register (brand or generic)",
    group="medicines")
add("medicine_generic", "Drug", "body", "Text", "Generic", "जेनेरिक नाम", note="filled from the medicine list", group="medicines")
add("medicine_strength", "Drug", "body", "Text", "Strength", "शक्ति", note="filled from the medicine list", group="medicines")
add("medicine_form", "Drug", "body", "Text", "Form", "किसिम", note="filled from the medicine list", group="medicines")
add("dose_pattern", "Drug", "body", "Text", "Dose (morning-afternoon-evening-night-before sleep)",
    "मात्रा (बिहान-दिउँसो-साँझ-राति-सुत्नुअघि)", syn="1-0-1, variable dosing", group="medicines")
add("dose_unit", "Drug", "body", "Coded", "Unit", "एकाइ",
    answers="tablet|capsule|ml|units|drops|puff|sachet|teaspoon|g", group="medicines")
add("frequency", "Drug", "body", "Coded", "How often", "कति पटक",
    answers="Every day|Alternate days|Twice a week|Weekly|Monthly|When needed", group="medicines")
add("food_timing", "Drug", "body", "Coded", "With food", "खानासँग",
    answers="Before food|With food|After food|Empty stomach|Any time", group="medicines")
add("dose_note", "Drug", "body", "Text", "Exact time or note", "समय वा टिप्पणी", syn="30 min before breakfast", group="medicines")
add("route", "Drug", "body", "Coded", "How taken", "कसरी लिने",
    answers="By mouth|Under the tongue|Injection under the skin|Injection in the muscle|On the skin|Inhaled|Eye|Nose|Other",
    group="medicines")
add("medicine_for", "Drug", "body", "Text", "For which illness or symptom", "कुन रोग र लक्षण को लागि", group="medicines")
add("medicine_start", "Drug", "body", "Date", "Started", "सुरु मिति", group="medicines")
add("duration", "Drug", "body", "Text", "For how long", "कति समय", syn="ongoing, 3 months", group="medicines")
add("medicine_stop", "Drug", "body", "Date", "Stopped", "बन्द मिति", group="medicines")
add("medicine_source", "Drug", "body", "Coded", "How we know", "कसरी थाहा भयो",
    answers="Told by the patient|Seen on a prescription or report|Entered by the patient (Abhilekh)",
    note="for medicines taken before the first visit; photos of the paper go under Papers", group="medicines")
add("medicine_stop_reason", "Drug", "body", "Coded", "Reason stopped or reduced", "बन्द / कम गर्नुको कारण",
    answers="Not needed any more|Side effect|Iatrogenic risk|Patient's choice|Cost|Replaced", group="medicines")
# v0.2 had five free-text time slots; kept so anything already entered still shows
for cid, en, ne in [("dose_morning", "Morning time & dose", "बिहान समय र मात्रा"), ("dose_noon", "Afternoon time & dose", "दिउँसो समय र मात्रा"),
                    ("dose_evening", "Evening time & dose", "साँझ समय र मात्रा"), ("dose_night", "Night time & dose", "रातमा समय र मात्रा"),
                    ("dose_bedtime", "Before sleep", "सुत्नु अघि")]:
    add(cid, "Drug", "body", "Text", en, ne, note="retired in v0.3: use dose_pattern", group="medicines")

# allergies told by the patient: substance and what happened, as said (no severity, no drug class, no warning)
add("allergen", "Allergy", "body", "Text", "Allergic to", "केमा एलर्जी", syn="allergy", group="allergies")
add("allergy_reaction", "Allergy", "body", "Text", "What happened", "के भयो", group="allergies")

# life events and supports (from History notes; captured as notes on any visit)
for cid, ring, en, ne in [("life_event", "relationships", "Life event (bereavement, move, loss…)", "जीवनका घटना"),
                          ("stress_source", "mind", "Main source of stress", "तनावको कारण"),
                          ("family_support", "relationships", "Family support", "परिवारको साथ"),
                          ("sleep_hours", "body", "Hours of sleep", "निद्राको घण्टा"),
                          ("purpose", "meaning", "What gives life meaning", "जीवनको अर्थ")]:
    add(cid, "Life", ring, "Numeric" if cid == "sleep_hours" else "Text", en, ne)

# ---------------- v0.2 additions ----------------
# self-ratings 0-10 at every visit (patient's own words)
for cid, ring, en, ne in [("rate_energy", "body", "Energy (0–10)", "शक्ति / जोस (०–१०)"),
                          ("rate_sleep", "body", "Sleep quality (0–10)", "निद्रा (०–१०)"),
                          ("rate_stress", "mind", "Stress (0–10)", "तनाव (०–१०)"),
                          ("rate_cheer", "mind", "Cheerfulness (0–10)", "खुसी (०–१०)")]:
    add(cid, "Self-rating", ring, "Numeric", en, ne, lo=0, hi=10, group="self_ratings")
# from Bahmni's diabetes intake
add("eye_exam_last", "History", "organ", "Date", "Last eye examination", "आँखा पछिल्लो पटक जाँचेको मिति", syn="retina, fundus")
add("foot_check", "Finding", "organ", "Coded", "Foot check", "खुट्टाको जाँच", answers="Feels touch well|Reduced feeling|Wound or ulcer|Not checked", syn="monofilament, neuropathy, foot ulcer")
add("exercise", "Habit", "body", "Text", "Exercise / movement", "व्यायाम / हिँडडुल", syn="walking, yoga, five Tibetan rites")
add("smoking", "Habit", "body", "Coded", "Smoking / tobacco", "धुम्रपान / सुर्ती", answers="Never|Stopped|Current", syn="tobacco, cigarette, khaini, gutkha")
add("alcohol", "Habit", "body", "Coded", "Alcohol", "मदिरा", answers="Never|Occasional|Regular|Stopped", syn="drinking, raksi")
add("condition_certainty", "Diagnosis", "body", "Coded", "How known", "कसरी थाहा भयो", answers="Told by patient|Confirmed", group="conditions")

# ---------------- forms ----------------
FORMS = {
    "first_visit": ["identity", "address", "vitals", "referred_by", "accompanied_by", "profession", "household", "children",
                    "diabetes_since", "zen_checklist", "sugar_checks", "nocturia", "family_diabetes",
                    "habits_cant_live_without", "smoking", "alcohol", "exercise", "food_diary", "conditions", "allergies", "medicines",
                    "eye_exam_last", "foot_check", "self_ratings", "yearly_check", "other_info", "doctor_note", "consent"],
    "follow_up": ["vitals", "self_ratings", "zen_checklist", "allergies", "medicines", "foot_check", "eye_exam_last",
                  "life_event", "stress_source", "sleep_hours", "yearly_check", "other_info", "doctor_note"],
    "lab_report": ["labs"],
    "story": ["conditions"],  # corrections to the Story so far box; not a visit
}

os.makedirs(OUT, exist_ok=True)
cols = ["id", "class", "ring", "datatype", "units", "name_en", "name_ne", "synonyms", "answers",
        "absolute_low", "absolute_high", "set", "note", "snomed", "loinc", "dimension", "replaced_by"]
with open(os.path.join(OUT, "concepts.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(cols)
    for c in C:
        w.writerow([c["id"], c["class_"], c["ring"], c["datatype"], c["units"], c["name_en"], c["name_ne"], c["synonyms"],
                    c["answers"], c["absolute_low"], c["absolute_high"], c["set"], c["note"], "", "", c["dimension"],
                    c["replaced_by"]])
with open(os.path.join(OUT, "forms.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["form", "order", "item"])
    for form, items in FORMS.items():
        for i, it in enumerate(items, 1):
            w.writerow([form, i, it])
ids = [c["id"] for c in C]
assert len(ids) == len(set(ids)), "duplicate concept id"
print(len(C), "concepts")
