"""Writes a review workbook from register/dictionary/*.csv: python tools/dictionary_xlsx.py OUT.xlsx"""
import csv, os, sys
import openpyxl
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

D = os.path.join(os.path.dirname(__file__), "..", "register", "dictionary")
read = lambda n: list(csv.DictReader(open(os.path.join(D, n), encoding="utf-8")))


def sheet(wb, title, header, rows, widths, freeze="B2"):
    ws = wb.create_sheet(title)
    ws.append(header)
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    t = Table(displayName=title.replace(" ", ""), ref=f"A1:{get_column_letter(len(header))}{len(rows) + 1}")
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=True)
    ws.add_table(t)
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.freeze_panes = freeze


def main(out):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    con = read("concepts.csv")
    cols = [("set", "Group"), ("id", "ID"), ("name_en", "English"), ("name_ne", "नेपाली"), ("class", "Class"), ("ring", "Ring"),
            ("datatype", "Type"), ("units", "Unit"), ("answers", "Choices"), ("synonyms", "Also found by"), ("note", "Note"),
            ("absolute_low", "Typo guard low"), ("absolute_high", "Typo guard high"), ("snomed", "SNOMED"), ("loinc", "LOINC")]
    sheet(wb, "Concepts", [h for _, h in cols] + ["Your comment"], [[r[k] for k, _ in cols] + [""] for r in con],
          [16, 20, 40, 40, 12, 13, 10, 9, 34, 26, 30, 8, 8, 10, 10, 30], "C2")
    med = read("medicines.csv")
    sheet(wb, "Medicines", list(med[0].keys()) + ["Your correction"],
          [[r[k] if k != "notes mentioning it" else int(r[k]) for k in med[0]] + [""] for r in med],
          [18, 34, 28, 16, 16, 34, 12, 14, 28])
    names = {r["id"]: r["name_en"] for r in con}
    sets = {}
    for r in con:
        sets.setdefault(r["set"], []).append(r["name_en"])
    frm = read("forms.csv")
    sheet(wb, "Forms", ["Form", "Order", "Item", "What it is"],
          [[f["form"], int(f["order"]), f["item"], names.get(f["item"]) or ", ".join(sets.get(f["item"], []))[:120]] for f in frm],
          [14, 7, 26, 80])
    sheet(wb, "Rings", ["Ring", "What sits here", "Wellness dimension it feeds"], [
        ["marker", "Lab values, BP, pulse, computed indices", "Physical"], ["organ", "Eye, ear, heart, gut, nerves, kidney signs", "Physical"],
        ["body", "Weight, sleep, energy, pain, food, habits, medicines", "Physical"], ["mind", "Thinking and feeling patterns, stress", "Emotional, Intellectual"],
        ["relationships", "Family, companions, how they relate to others", "Social"], ["community", "Work, profession, standing in society", "Occupational, Financial"],
        ["land", "Where they live", "Environmental"], ["meaning", "Purpose, emptiness, faith", "Spiritual"], ["(none)", "Identity and admin fields", "—"]],
        [14, 52, 26])
    wb.save(out)
    print("saved", out, len(con), "concepts")


if __name__ == "__main__":
    main(sys.argv[1])
