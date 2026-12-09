"""Build the public demo snapshot from synthetic records in the repository."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from fixtures import seed_clinic
from register import clinic, db, entries, formdefs, server
from register import dictionary


# Fictional names and visits for the public demo. No contact details are assigned.
DEMO_PATIENTS = [
    ("Maya Gurung", "Female", "Pokhara", "Routine check-up", {"weight": 58, "sbp": 114, "dbp": 74}, {}),
    ("Arjun Rai", "Male", "Dharan", "Blood pressure follow-up", {"sbp": 148, "dbp": 91}, {"sbp": 136, "dbp": 83}),
    ("Nirmala Bhandari", "Female", "Butwal", "Tiredness", {"weight": 52}, {"haemoglobin": 11.4}),
    ("Prakash Tamang", "Male", "Hetauda", "Knee pain after walking", {"weight": 72}, {}),
    ("समीरा थापा", "Female", "कीर्तिपुर", "टाउको दुख्ने", {"sbp": 118, "dbp": 76}, {}),
    ("Deepak Karki", "Male", "Biratnagar", "Diabetes follow-up", {"weight": 77}, {"hba1c": 7.4, "glucose": 146}),
    ("Anita Chaudhary", "Female", "Dhangadhi", "Cough for four days", {"temperature": 37.5, "spo2": 98}, {}),
    ("Nabin Shahi", "Male", "Birendranagar", "Annual check-up", {"weight": 68, "height": 168}, {"creatinine": 0.94}),
    ("Rupa Adhikari", "Female", "Bharatpur", "Thyroid follow-up", {"weight": 59}, {"tsh": 3.1}),
    ("Suman Lama", "Male", "Boudha", "Back pain", {"weight": 69, "height": 172}, {}),
    ("Laxmi KC", "Female", "Tansen", "Blood pressure review", {"sbp": 142, "dbp": 86}, {"sbp": 132, "dbp": 80}),
    ("Manish Yadav", "Male", "Janakpur", "Eye irritation", {"temperature": 36.7}, {}),
    ("Bina Sunar", "Female", "Baglung", "Dizziness", {"sbp": 106, "dbp": 68}, {"haemoglobin": 11.8}),
    ("Kiran Khatri", "Other", "Lalitpur", "Routine check-up", {"sbp": 120, "dbp": 79}, {}),
    ("गोपाल श्रेष्ठ", "Male", "भक्तपुर", "मधुमेहको फलोअप", {"weight": 66}, {"hba1c": 7.1, "glucose": 139}),
    ("Asha Moktan", "Female", "Dhulikhel", "Seasonal nasal congestion", {"temperature": 36.8, "spo2": 99}, {}),
    ("Santosh Mahato", "Male", "Birgunj", "Kidney function review", {"sbp": 128, "dbp": 82}, {"creatinine": 1.12}),
    ("Meena Pun", "Female", "Beni", "Fatigue at follow-up", {"weight": 55}, {"tsh": 2.9, "haemoglobin": 12.2}),
    ("Rajan Poudel", "Male", "Waling", "Weight and blood pressure review", {"weight": 81, "sbp": 132, "dbp": 84}, {"weight": 79}),
    ("Jyoti Bishwakarma", "Female", "Ghorahi", "Wrist pain after work", {"temperature": 36.6}, {}),
]


def seed_demo_patients(con):
    def save(form, date, values, patient_key=None):
        visit = entries.save(con, {
            "form": form, "date": date, "values": values,
            "patient_key": patient_key, "entered_by": "Demo clinician",
        })
        if visit.get("errors"):
            raise ValueError(visit["errors"])
        return visit["patient_key"]

    for day, (name, sex, address, complaint, vitals, follow_up) in enumerate(DEMO_PATIENTS, 1):
        key = save("first_visit", f"2026-09-{day:02}", {
            "name": name, "sex": sex, "address_text": address, "chief_complaint": complaint, **vitals,
        })
        if follow_up:
            is_lab = any(code in {"haemoglobin", "hba1c", "glucose", "creatinine", "tsh"} for code in follow_up)
            values = {"lab_name": "Demo lab", **follow_up} if is_lab else follow_up
            save("lab_report" if is_lab else "follow_up", f"2026-10-{day:02}", values, key)


def build():
    clinic.configure({"clinic_name": "Demo clinic", "clinic_prefix": "DEMO-"})
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "register.db")
        with patch("register.entries._now", return_value="2026-11-01T00:00:00"):
            seed_clinic(path)
            con = db.connect(path)
            try:
                seed_demo_patients(con)
                snapshot = {
                    "patients": {str(row["id"]): server.patient(con, row["id"])
                                 for row in con.execute("SELECT id FROM patients ORDER BY id")},
                    "search": server.search_rows(con),
                    "api": server.read_api_all(con),
                    "form_builder": {
                        "forms": [dictionary.form_info(form["name"]) for form in formdefs.forms_list()],
                        "sections": [formdefs._section(section["key"]) for section in formdefs.library()],
                        "repeating": sorted(dictionary.REPEATING),
                    },
                }
            finally:
                con.close()
    # A snapshot uses public synthetic records only. Device and backup state belong to the clinic PC.
    snapshot["api"]["/api/status"] = {"patients": len(snapshot["patients"]), **clinic.public()}
    return json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify that the committed snapshot is current.")
    target = ROOT / "register" / "static" / "demo-data.json"
    content = build()
    if parser.parse_args().check:
        if target.read_text(encoding="utf-8") != content:
            raise SystemExit("Run python tools/build_demo.py and commit the updated demo snapshot.")
    else:
        target.write_text(content, encoding="utf-8", newline="\n")
