"""Made-up patient workbooks for tests. No real patient data anywhere.

Builds .xlsx files in the four known layouts, adds text boxes (History
note, lifestyle note) and a cell comment by editing the package XML, and
optionally converts them to .xls with LibreOffice so the BIFF reader is
tested too.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess
import zipfile

import openpyxl
from openpyxl.comments import Comment

LABS_FULL = [
    ("Age", "age"), ("Height (cm)", "height"), ("Weight (Kg)", "weight"), ("Gender", "sex"),
    ("Waist (cm)", "waist"), ("Systolic BP", "sbp"), ("Diastolic BP", "dbp"),
    ("Heart Rate (Pulse)", "pulse"), ("Insulin (µIU/mL)", "insulin"), ("Glucose (mg/dl)", "glucose"),
    ("HsCRP (mg/L)", "hscrp"), ("TG (mg/dL)", "tg"), ("HDL (mg/dL)", "hdl"),
    ("Uric Acid (mg/dL)", "uric_acid"), ("Creatinine (mg/dl)", "creatinine"),
    ("ALT (SGPT) (U/L)", "alt"), ("AST (SGOT) (U/L)", "ast"), ("HbA1C %", "hba1c"),
    ("GGT (U/L)", "ggt"), ("FT3 (pg/ml)", "ft3"), ("FT4 (ng/dl)", "ft4"), ("TSH (mIU/ml)", "tsh"),
]
URINE = [("Urine Protein (mg/dl)", "urine_protein"), ("Spot Creatinine (mg/dl)", "urine_creatinine")]

LAYOUTS = {
    # name: (label column index, heading text, include urine rows)
    "colB_urine": (1, "Vitals & Lab Reports", True),
    "colB": (1, "Vitals & Lab Reports", False),
    "colA_anthro": (0, "Anthropometric and Biochemical Measurements", False),
    "colA_vitals": (0, "Vitals & Lab Reports", False),
}


def make_workbook(path: str, layout: str, patient: dict, visits: list[dict],
                  history: str = "", lifestyle: str = "") -> str:
    lc, heading, urine = LAYOUTS[layout]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Health Data"
    cell = lambda r, c, v: ws.cell(row=r + 1, column=c + 1, value=v)
    cell(0, lc, "Current Health Status and Recommendations for Restoring Health")
    cell(2, lc, "Name"); cell(2, lc + 1, patient["name"])
    cell(3, lc, "Mobile"); cell(3, lc + 1, float(patient["mobile"]) if patient.get("mobile") else None)
    cell(4, lc, heading)
    labs = LABS_FULL + (URINE if urine else [])
    cell(6, lc, "Description")
    for i, v in enumerate(visits):
        ws.cell(row=7, column=lc + 3 + i, value=dt.datetime.combine(v["date"], dt.time()))
    right = lc + 16
    cell(6, right, "Description")  # calculated block starts here; must be ignored
    cell(6, right + 2, "Ideal")
    for i, v in enumerate(visits):
        ws.cell(row=7, column=right + 4 + i, value=dt.datetime.combine(v["date"], dt.time()))
    for j, (label, code) in enumerate(labs):
        r = 7 + j
        cell(r, lc, label)
        for i, v in enumerate(visits):
            if code in v:
                cell(r, lc + 2 + i, v[code])
        cell(r, right, "HOMA-IR (Insulin Resistance)" if j == 0 else f"Index {j}")
        for i in range(len(visits)):
            cell(r, right + 3 + i, 99.9)  # calculated numbers that must not be read as labs
    hx = lc + 29
    for k, (label, key) in enumerate([
        ("Date of Birth:", "dob"), ("Profession:", "profession"), ("Home Address:", "address"),
        ("Contact No.:", "contact"), ("E-mail:", "email"), ("Family Diabetics:", "family"),
        ("Accompanied by:", "accompanied"), ("Referred by:", "referred"),
    ]):
        cell(2 + k, hx, label)
        val = patient.get(key)
        if isinstance(val, (list, tuple)):
            for m, x in enumerate(val):
                cell(2 + k, hx + 1 + m, x)
        elif val is not None:
            cell(2 + k, hx + 1, val)
    # a template message computed by a formula, in the e-mail row: must not be read or indexed
    cell(6, hx + 4, '=IF(1>0,"According to Asian Specific BMI, You Are Considered Medically Obese","")')
    cell(12, hx, "Duration of T2D:"); cell(12, hx + 1, patient.get("t2d", "1 y"))
    ws.cell(row=8 + 5, column=lc + 1).comment = Comment("Teaching note about triglycerides.", "test")
    s2 = wb.create_sheet("Symptom")
    s2["B3"] = "Increased thirst"; s2["C3"] = "धेरै तिर्खा लाग्ने"
    if patient.get("symptom_note"):
        s2["E3"] = patient["symptom_note"]
    wb.save(path)
    boxes = [t for t in (history, lifestyle) if t]
    if boxes:
        _add_textboxes(path, boxes)
    return path


def _add_textboxes(path: str, texts: list[str]) -> None:
    from xml.sax.saxutils import escape

    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        names = zin.namelist()
        has_drawing = "xl/drawings/drawing1.xml" in names
        anchors = []
        for i, t in enumerate(texts):
            paras = "".join(f"<a:p><a:r><a:t>{escape(line)}</a:t></a:r></a:p>" for line in t.split("\n"))
            anchors.append(
                f'<xdr:twoCellAnchor><xdr:from><xdr:col>{30 + 4 * i}</xdr:col><xdr:colOff>0</xdr:colOff>'
                f'<xdr:row>13</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>{33 + 4 * i}</xdr:col>'
                f'<xdr:colOff>0</xdr:colOff><xdr:row>40</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
                f'<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{10 + i}" name="TextBox {i + 1}"/>'
                f'<xdr:cNvSpPr txBox="1"/></xdr:nvSpPr><xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="2000000" cy="3000000"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr>'
                f'<xdr:txBody><a:bodyPr/><a:lstStyle/>{paras}</xdr:txBody></xdr:sp><xdr:clientData/></xdr:twoCellAnchor>')
        drawing = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
                   'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">' + "".join(anchors) + "</xdr:wsDr>")
        for n in names:
            data = zin.read(n)
            if n == "[Content_Types].xml" and not has_drawing:
                data = data.replace(b"</Types>", b'<Override PartName="/xl/drawings/drawing1.xml" '
                                    b'ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>')
            if n == "xl/worksheets/sheet1.xml":
                s = data.decode()
                if "<drawing " not in s:
                    s = re.sub(r"(<legacyDrawing [^>]*/>)", r'<drawing xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="rIdDrw1"/>\1', s, count=1) \
                        if "<legacyDrawing" in s else s.replace("</worksheet>", '<drawing xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="rIdDrw1"/></worksheet>')
                    if 'xmlns:r=' not in s:
                        s = s.replace("<worksheet ", '<worksheet xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ', 1)
                data = s.encode()
            if n == "xl/worksheets/_rels/sheet1.xml.rels":
                data = data.replace(b"</Relationships>", b'<Relationship Id="rIdDrw1" '
                                    b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" '
                                    b'Target="../drawings/drawing1.xml"/></Relationships>')
            zout.writestr(n, data)
        if "xl/worksheets/_rels/sheet1.xml.rels" not in names:
            zout.writestr("xl/worksheets/_rels/sheet1.xml.rels",
                          '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                          '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                          '<Relationship Id="rIdDrw1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" '
                          'Target="../drawings/drawing1.xml"/></Relationships>')
        zout.writestr("xl/drawings/drawing1.xml", drawing)
    os.replace(tmp, path)


def to_xls(path: str) -> str | None:
    """Convert with LibreOffice when it is installed; returns the .xls path."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    out = os.path.dirname(path)
    subprocess.run([soffice, "--headless", "--convert-to", "xls", "--outdir", out, path],
                   capture_output=True, timeout=180)
    xls = os.path.splitext(path)[0] + ".xls"
    return xls if os.path.exists(xls) else None


def make_pdf(path: str, lines: list[str]) -> str:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(path, pagesize=A4)
    y = 800
    for line in lines:
        c.drawString(50, y, line)
        y -= 16
    c.save()
    return path


def make_jpg(path: str) -> str:
    # smallest valid JPEG (1x1 grey pixel)
    data = bytes.fromhex(
        "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720"
        "222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101010100000000000000000102030405"
        "060708090a0bffc400b5100002010303020403050504040000017d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282"
        "090a161718191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495"
        "969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008"
        "010100003f00fbd3ffd9")
    with open(path, "wb") as f:
        f.write(data)
    return path


# ---------------------------------------------------------------------------
# A small made-up clinic

def build_clinic(root: str, xls: bool = True) -> dict:
    """Create a fake patients folder and labs folder under root."""
    pdir = os.path.join(root, "Health Data Patients")
    ldir = os.path.join(root, "Blood Reports")
    photos = os.path.join(pdir, "Photos")
    for d in (pdir, ldir, photos):
        os.makedirs(d, exist_ok=True)
    D = dt.date
    v = lambda d, **kw: {"date": d, **kw}
    specs = [
        ("Sita Maharjan 52", "colB_urine",
         {"name": "Sita Maharjan", "mobile": "9800000011", "address": "Kalimati", "profession": ["Teacher", "Kalimati School"],
          "referred": "Ramesh Thapa", "accompanied": ["Hari Maharjan", "son"], "family": "Mother", "t2d": "3 y",
          "symptom_note": "tick"},
         [v(D(2021, 3, 2), age=52, sex="F", weight=61.5, hba1c=8.1, glucose=170, creatinine=0.8, urine_protein=3.0),
          v(D(2022, 3, 9), age=53, sex="F", weight=59.0, hba1c=7.2, glucose=140, creatinine=0.82)],
         "History: 2 Mar 2021 Glycomet 500 mg twice daily\n4 Mar 2023 came with son Hari, mother passed away last month\ncataract planned",
         "Eat within an 8-hour window."),
        ("Bikram Shresta 61", "colB",
         {"name": "Bikram Shresta", "mobile": "9800000022", "address": "Balaju", "referred": "Self", "accompanied": "wife"},
         [v(D(2020, 1, 5), age=61, sex="M", hba1c=9.4, tsh=5.2)], "History: glimepiride 2 mg stopped", ""),
        ("Bikram Shresta 62", "colB",  # same person re-registered: same phone -> merged
         {"name": "Bikram Shresta", "mobile": "9800000022", "address": "Balaju"},
         [v(D(2021, 1, 9), age=62, sex="M", hba1c=7.0)], "", ""),
        ("Bikram Shrestha 45", "colA_anthro",  # different person, same name sound, other phone -> review list
         {"name": "Bikram Shrestha", "mobile": "9800000033", "address": "Patan"},
         [v(D(2019, 6, 1), age=45, sex="M", hba1c=6.0)], "", ""),
        ("Kamala Tuladar 70", "colA_vitals",
         {"name": "Kamala Tuladar", "mobile": None, "address": "Bhaktapur", "accompanied": "daughter Rita"},
         [v(D(2023, 8, 8), age=70, sex="F", hba1c=6.8, creatinine=1.4)], "History: lives alone, sleeps poorly", ""),
    ]
    made = []
    for fname, layout, patient, visits, hist, life in specs:
        p = make_workbook(os.path.join(pdir, fname + ".xlsx"), layout, patient, visits, hist, life)
        if xls:
            x = to_xls(p)
            if x:
                os.remove(p)
                p = x
        made.append(p)
    make_jpg(os.path.join(photos, "Sita Maharjan 52.jpg"))
    make_jpg(os.path.join(photos, "Kamala Tuladar.jpg"))
    make_jpg(os.path.join(photos, "Unknown Person.jpg"))
    make_pdf(os.path.join(ldir, "Sita Maharjan.pdf"),
             ["Test Lab Pvt Ltd", "Patient Name: Sita Maharjan  Age/Sex: 53/F", "Date: 09/03/2022", "HbA1c 7.2 %"])
    make_pdf(os.path.join(ldir, "report_0042.pdf"),
             ["Test Lab Pvt Ltd", "Patient Name: Kamala Tuladar  Age/Sex: 70/F", "Date: 2023-08-08", "Creatinine 1.4 mg/dL"])
    make_pdf(os.path.join(ldir, "report_0043.pdf"),
             ["Test Lab Pvt Ltd", "Patient Name: Bikram Shresta", "Date: 2021-01-09"])  # ambiguous -> review
    # layout A: name line, method line, then value / lab's flag / unit / printed range
    make_pdf(os.path.join(ldir, "report_0044.pdf"),
             ["Test Lab Pvt Ltd", "Patient Name: Sita Maharjan  Age/Sex: 53/F", "Sample Collected : 15/Sep/2022 09:10AM",
              "Reported : 16/Sep/2022 02:00PM", "Test Name Result Status Unit Bio. Ref. Range", "Triglycerides",
              "Method:GPO-Trinder", "182 H mg/dl 0 - 150", "HDL Cholesterol", "Method:Direct", "41.5 N mg/dl 40 - 60",
              "HbA1c", "Method: HPLC", "7.6 H % 4.0 - 5.6"])
    # layout B: each value, unit and range come out BEFORE the test's name
    make_pdf(os.path.join(ldir, "report_0045.pdf"),
             ["Zen Test Lab", "Patient Name: Kamala Tuladar", "Collected : 10/Feb/2024 10:20AM", "Test", "Method",
              "Result", "Units", "Reference", "BIOCHEMISTRY", "120", "mg/dl", "<150", "TRIGLYCERIDE", "GPO-Trinder's",
              "43.5", "mg/dl", "Male:35 - 55", "Female:45 - 65", "HDL CHOLESTEROL", "CHOD - POD", "5.2", "mg/dl",
              "Male: 3.4 - 7.0", "Female: 2.4 - 5.7", "URIC ACID", "Uricase /", "Bichromatic", "end Point", "0.9",
              "mg/dl", "Male: 0.7 - 1.3", "Female: 0.6 - 1.1", "CREATININE", "JAFFE'S", "KINETIC", "26", "U/L", "<40",
              "SGPT (ALT)", "IFCC"])
    return {"patients_dir": pdir, "labs_dir": ldir, "files": made}
