"""R8e: write the HMIS form row lists in register/dictionary/ from the official PDF of each monthly reporting form.

    pip install pdfplumber
    python tools/read_hmis_form.py <folder with the three PDFs>

The PDFs are the 2082/83 edition of the HMIS monthly reporting forms, from the revised HMIS tools 2082/83 that Lumbini
Province's Health Directorate publishes for the Department of Health Services (honawal.lumbini.gov.np, "परिमार्जित
HMIS Tools, 2082/83", Jestha 5, 2083; the zip's folder 9). Copies are kept in Kakani-3 › Abhilekh, never in this
repository. File names in the folder:

    HMIS 9.3 Basic Health Facility Reporting Form-final.pdf     (section 18: pages 13-17, 18a: page 18)
    HMIS 9.4 Public Hospital reporting form.pdf                 (section 18: pages 16-20, 18a: page 21)
    HMIS 9.5 Non Public Health Facility Reporting Form1.pdf     (section 18: pages 16-20, 18a: page 21)

Section 18 is read from the PDF's own text and cell shading, by position. Section 18a packs three columns of rows and
group titles so tightly that the text layer drops and merges some of them, so its rows were read from the page images
(15 Dec 2026) and are written from READ_18A below; the text layer is still used to check every code. Nothing is
guessed: a printed code that is not a valid ICD-11 code is kept as printed and matches nothing.
"""
from __future__ import annotations

import csv
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "register", "dictionary")
FORMS = {
    "93": ("HMIS 9.3 Basic Health Facility Reporting Form-final.pdf", (13, 17), 18,
           "HMIS 9.3 Basic Health Facilities Monthly Reporting Form (2082/83 edition)"),
    "94": ("HMIS 9.4 Public Hospital reporting form.pdf", (16, 20), 21,
           "HMIS 9.4 Public Hospital Monthly Reporting Form (2082/83 edition)"),
    "95": ("HMIS 9.5 Non Public Health Facility Reporting Form1.pdf", (16, 20), 21,
           "HMIS 9.5 Non-Public Health Facility Monthly Reporting Form (2082/83 edition)"),
}
# ICD-11 stem codes: a digit or letter, a letter, a digit, a letter or digit; no I or O anywhere; optional .x or .xx parts
ICD11 = re.compile(r"^[0-9A-HJ-NP-Z][A-HJ-NP-Z][0-9][0-9A-HJ-NP-Z](\.[0-9A-HJ-NP-Z]{1,2})*$")
HEADER = "row,sn,icd11_printed,icd11,name,group,only,note"


def icd11(printed: str) -> tuple[str, str]:
    """(code, note): the printed code where it is a valid ICD-11 code, after the two slips seen on these forms (a
    capital O printed for zero, which ICD-11 never uses, and a stray full stop at the end); else blank and why."""
    code = printed.strip()
    note = ""
    if "O" in code:
        code, note = code.replace("O", "0"), "printed with the letter O for zero"
    if code.endswith("."):
        code, note = code[:-1], "printed with a stray full stop"
    if not ICD11.match(code):
        return "", "printed code is not an ICD-11 code, so nothing is matched to this row"
    return code, note


def _grey(colour) -> bool:
    """The dark grey of a shaded (closed) cell: 0.35 or 0.5 grey, given as one value or as equal RGB values."""
    if isinstance(colour, (int, float)):
        return 0.2 < colour < 0.62
    if isinstance(colour, (tuple, list)) and len(colour) in (1, 3):
        return 0.2 < colour[0] < 0.62 and max(colour) - min(colour) < 0.02
    return False


def section18(pdf, pages: tuple[int, int]) -> list[dict]:
    """Every printed row of section 18, in order: serial number, code, name (wrapped lines joined), group title and
    which sex column is left open when the other is shaded."""
    rows = []
    for number in range(pages[0], pages[1] + 1):
        page = pdf.pages[number - 1]
        words = page.extract_words()
        heads = sorted((w for w in words if w["text"] == "SN"), key=lambda w: w["x0"])
        top = heads[0]["top"]
        shaded = [r for r in page.rects if _grey(r.get("non_stroking_color")) and r["width"] > 20 and r["height"] > 8]
        for i, head in enumerate(heads):
            end = heads[i + 1]["x0"] if i + 1 < len(heads) else page.width
            line = [w for w in words if abs(w["top"] - head["top"]) < 3 and head["x0"] - 2 <= w["x0"] < end - 2]
            female = next(w["x0"] for w in line if w["text"] == "Female")
            male = next(w["x0"] for w in line if w["text"].startswith("Male"))
            lines: dict[float, list] = {}
            for w in sorted((w for w in words if w["top"] > top + 18 and head["x0"] - 12 <= w["x0"] < end - 2
                             and not re.match(r"Revised|Printed", w["text"])), key=lambda w: (round(w["top"]), w["x0"])):
                key = next((t for t in lines if abs(t - w["top"]) < 3), w["top"])
                lines.setdefault(key, []).append(w)
            group = ""
            for y in sorted(lines):
                parts = sorted(lines[y], key=lambda w: w["x0"])
                first = parts[0]
                if re.fullmatch(r"\d{3}", first["text"]):
                    rest = [w for w in parts[1:] if w["x0"] < female - 3]
                    def closed(x):
                        return any(r["x0"] <= x + 5 <= r["x1"] and r["top"] - 2 <= first["top"] <= r["bottom"] for r in shaded)
                    f, m = closed(female), closed(male)
                    rows.append({"sn": first["text"], "printed": rest[0]["text"] if rest else "",
                                 "name": " ".join(w["text"] for w in rest[1:]), "group": group, "top": y,
                                 "only": "Male" if f and not m else "Female" if m and not f else ""})
                else:
                    text = " ".join(w["text"] for w in parts if w["x0"] < female - 3)
                    if re.match(r"^[A-Z]\. ", text):
                        group = text
                    elif rows and y - rows[-1]["top"] < 12:  # the second line of a wrapped name
                        rows[-1]["name"] += " " + text
    return rows


# Section 18a as printed, read from the page images. Rows are (serial number as printed, code as printed, name as
# printed, group title). Shared by all three forms except where FORM_18A says otherwise.
_GROUPS = {
    "A": "A. Respiratory Emergencies", "B": "B. Cardiac Emergencies", "C": "C. Neurological Emergencies",
    "D": "D. Gastrointestinal Emergencies", "E": "E. Genitourinary Emergencies",
    "F": "F. Gynecology and Obstetrical Emergencies", "G": "G. Orthopaedic & Trauma", "H": "H. Metabolic Emergencies",
    "I": "I. Ocular Emergencies", "J": "J. Ent Emergencies", "K": "K. Burns", "L": "L. Mental Health Emergencies",
    "M": "M. Toxicological Emergencies", "N": "N. Bite", "O": "O. Paediatric Emergencies",
}
READ_18A = [
    ("1", "MD11.5", "Shorthness of breath", "A"), ("2", "CA22.0", "Acute exacerbation of (COPD)", "A"),
    ("3", "CA23.32", "Bronchial Asthma", "A"), ("4", "CA40", "Pneumonia", "A"), ("5", "CA71.0", "Aspiration Pneumonia", "A"),
    ("6", "CB21", "Pneumothorax", "A"), ("7", "MD22", "Hemoptysis", "A"), ("8", "BB00.0", "Acute Pulmonary Embolism", "A"),
    ("9", "NF04", "Acute Mountain Sickness", "A"), ("10", "CA81.1", "High Altitude Pulmonary Edema (HAPE)", "A"),
    ("11", "8D60.1", "High Altitude Cerebral Edema (HACE)", "A"), ("12", "CB41.0", "Acute Respiratory Failure", "A"),
    ("13", "CB00", "Acute Respiratory Distress Syndrome", "A"),
    ("14", "MD30", "Chest pain", "B"), ("15", "BA4Z", "Acute Coronary Syndrome", "B"),
    ("16", "BA41", "Acute Myocardial Infraction", "B"),
    ("17", "BC9Z", "Arrhythmias-tachyarrhythmias and bradyarrhythmias", "B"), ("18", "CB01", "Actute Pulmonary Edema", "B"),
    ("19", "BB23", "Cardiac Tamponade", "B"), ("20", "MG40.0", "Cardiogenic Shock", "B"),
    ("21", "BA03", "Hypertensive Emergencies", "B"),
    ("22", "MB20.1", "Coma", "C"), ("23", "8A68", "Seizures", "C"), ("24", "1D0Z", "Acute CNS Infections", "C"),
    ("25", "8B20", "Cerebrovascular Accidents", "C"), ("26", "8C01.0", "Guillain- Barre Syndrome (GBS)", "C"),
    ("27", "8D60", "Raised Intracranial Pressure", "C"),
    ("28", "MD81", "Abdominal pain", "D"), ("29", "DA42", "Acute Gastritis", "D"), ("30", "1A40", "Acute Gastroenteritis", "D"),
    ("31", "DB10.0", "Acute Appendicitis", "D"), ("32", "DC12.0", "Acute Cholecystitis", "D"),
    ("33", "ME24.9", "Gastrointestinal Bleeding (GIB)", "D"), ("34", "DB91", "Fulminant Hepatic Failure", "D"),
    ("35", "DC31", "Acute Pancreatitis", "D"), ("36", "DB50.0", "Strangulated/Obstructed Herina", "D"),
    ("37", "DB30", "Intestinal Obstrucction", "D"), ("38", "ME24.3", "Hallow Viscus Perforation", "D"),
    ("39", "DC50", "Peritonitis", "D"),
    ("40", "MF56", "Renal Colic", "E"), ("41", "MF50.4", "Hematuria", "E"), ("42", "MF50.3", "Actute Retention of Urine", "E"),
    ("43", "GB01.0", "Testicular Torsion", "E"), ("44", "GB05.3", "Paraphimosis", "E"),
    ("45", "JA01", "Ectopic Pregnancy", "F"), ("46", "JA41", "Antepartum Haemorrhage", "F"),
    ("47", "JB0A.1", "Ruptured Uterus", "F"), ("48", "JA23", "Pregnancy Induced Hypertension (PIH)", "F"),
    ("49", "JB06", "Obstructed Labour", "F"), ("50", "JA43", "Postpartum Haemorrhage", "F"),
    ("51", "JB40.0", "Puerperal pyrexia", "F"), ("52", "JA60.0", "Hypermesis Gravidraum", "F"),
    ("53", "NA0Z", "Head Injury", "G"), ("54", "NB9Z", "Abdominal and pelvic Injury", "G"), ("55", "NB3Z", "Chest Injuries", "G"),
    ("56", "ND56", "Muskuloskeletal Injuries", "G"), ("57", "NF0A.6", "Compartment Syndrome", "G"),
    ("58", "ND56.8", "Traumatic amputation", "G"), ("59", "DA0Y", "Toothace/Odontalgia", "G"),
    ("60", "NA0D.02", "Dental Fractures", "G"), ("61", "NA03.0", "Temporomandibular joint (TMJ) Dislocation", "G"),
    ("62", "MD80", "Gum Bleeding", "G"),
    ("63", "5C77", "Hypoklaemia", "H"), ("64", "5C76", "Hyperkalemia", "H"), ("65", "5C70.1", "Hyponatremia", "H"),
    ("66", "5C71", "Hypernatremia", "H"), ("67", "5A41", "Hypoglycemia", "H"), ("68", "5A22.0", "Diabetic Ketoacidosis (DKA)", "H"),
    ("69", "5A74.1", "Acute Adrenal Crisis", "H"),
    ("70", "ND70", "Foreign body Eye", "I"), ("71", "9D5Y", "Sudden loss of Vision", "I"), ("72", "ND99.1", "Chemical Injuries", "I"),
    ("73", "MD20", "Epistaxis", "J"), ("74", "NA00.2", "Foreign body ENT", "J"),
    ("75", "NE2Z", "Thermal burns", "K"), ("76", "NF08.0", "Electrical and Lighetning Injuries", "K"),
    ("77", "6C40.3", "Alchohol intoxication", "L"), ("78", "6C40", "Alchohol use disorder", "L"), ("79", "6B00", "Anxiety disorder", "L"),
    ("80", "6B60", "Conversion Disorder", "L"), ("81", "6A7Z", "Depression", "L"), ("82", "6A23", "Acute psychosis", "L"),
    ("83", "NE60", "Outline of Poisoning", "M"), ("84", "PB33", "Organophosphorus Poisoning", "M"),
    ("85", "NE60", "Aluminium Phosphide", "M"), ("86", "NE61", "Mushroom Poisoning", "M"), ("87", "NE61", "Wild Honey Poisoning", "M"),
    ("88", "NE61", "Dhatura Poisoning", "M"), ("89", "NE59", "Paracetamol Poisoning", "M"), ("90", "NE60", "Antidotes", "M"),
    ("91", "PA7Z", "Snake Bite", "N"), ("92", "PA7Z", "Animal Bite", "N"), ("93", "1C82", "Rabies", "N"), ("94", "PA75", "Insect Bite", "N"),
    ("95", "KB8C", "Diarrhoea", "O"), ("96", "CA4Z", "Acute Respiratory Tract infection", "O"), ("97", "CA06.1", "Acute epiglottitis", "O"),
    ("98", "CA05.0", "Laryngitis and laryngotracheobrochitis", "O"), ("99", "KB23", "Pneumonia", "O"),
    ("100", "KB06", "Febrile Convulsions", "O"),
]
# Where a form prints 18a differently, as read from its page: rows left off, row 52 printed without its number,
# wording, and 9.5 printing no "E." title (its rows 40-44 sit under D).
FORM_18A = {
    "93": {"drop": {"34", "69", "100"}, "no_sn": {"52"}},
    "94": {"drop": {"34", "69", "100"}, "no_sn": {"52"},
           "names": {"17": "Arrhythmias-tachyarrhythmias and", "84": "Organophosphorus Poisoning (Rodenticides)"}},
    "95": {"drop": set(), "no_sn": set(), "groups": {"40": "D", "41": "D", "42": "D", "43": "D", "44": "D"},
           "names": {"76": "Electrical and Lightening Injuries"}},
}
NOTES_18A = {"46": "printed without Female and Male boxes"}


def section18a(form: str) -> list[tuple]:
    fix = FORM_18A[form]
    rows = []
    for sn, code, name, group in READ_18A:
        if sn in fix["drop"]:
            continue
        note = NOTES_18A.get(sn, "")
        if sn in fix["no_sn"]:
            note = "printed without a serial number"
        rows.append(("" if sn in fix["no_sn"] else sn, code, fix.get("names", {}).get(sn, name),
                     _GROUPS[fix.get("groups", {}).get(sn, group)], note))
    return rows


def _write(path: str, comment: list[str], rows: list[list]):
    buf = io.StringIO()
    buf.write("".join(f"# {line}\n" for line in comment))
    buf.write(HEADER + "\r\n")  # rows end as Python's csv module ends them, as the first list (R8c) did
    csv.writer(buf).writerows(rows)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())


def main(folder: str):
    import pdfplumber  # only this tool needs it

    for form, (file, pages18, page18a, title) in FORMS.items():
        with pdfplumber.open(os.path.join(folder, file)) as pdf:
            rows = section18(pdf, pages18)
            text18a = pdf.pages[page18a - 1].extract_text() or ""
        out = []
        for n, r in enumerate(rows, 1):
            code, note = icd11(r["printed"])
            out.append([n, r["sn"], r["printed"], code, r["name"], r["group"], r["only"], note])
        _write(os.path.join(OUT, f"hmis{form}_section18.csv"), [
            f"{title}, section 18 New Outpatient Morbidity: every row as printed (pages {pages18[0]}-{pages18[1]}),",
            "written by tools/read_hmis_form.py from the official PDF (revised HMIS tools 2082/83; copy in Kakani-3 › Abhilekh).",
            "icd11_printed is the form's own text; icd11 is that code where it is a valid ICD-11 code (ICD-11 has no letters",
            "I or O, so a printed O is 0), else blank. only: the sex column left open when the other is shaded.",
            "Aangan never maps one code to another."], out)
        out = []
        for n, (sn, printed, name, group, note) in enumerate(section18a(form), 1):
            if printed not in text18a:
                raise SystemExit(f"{form} 18a: {printed} is not in the page's text; read the page again")
            code, code_note = icd11(printed)
            out.append([n, sn, printed, code, name, group, "", "; ".join(x for x in (note, code_note) if x)])
        _write(os.path.join(OUT, f"hmis{form}_section18a.csv"), [
            f"{title}, section 18a Common Emergency Diseases (page {page18a}): every row as printed, read from the page",
            "image on 15 Dec 2026 and checked against the PDF's text by tools/read_hmis_form.py. Counted from visits saved",
            "with a form the owner marked as an Emergency service (HMIS 8.3) form, as the HMIS guideline 2082 asks.",
            "Same columns as section 18; Aangan never maps one code to another."], out)
        print(f"HMIS 9.{form[1]}: section 18 {len(rows)} rows, section 18a {len(out)} rows")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
