"""Make register/dictionary/nepal_drugs.csv, the Nepal medicine list that ships with Aangan.

Source: abhilekh-nepal-drugs.zip (its drugs.csv), extracted from the Department of Drug Administration (DDA) Nepal
public registered-drug search, https://dams.dda.gov.np/manLogin/publicInfo. Only human allopathic and ayurvedic
products are kept, with the columns Aangan reads. Nothing is added or changed: a name is copied as DDA registered it.

    python tools/make_nepal_drugs.py path/to/abhilekh-nepal-drugs.zip
"""
import csv
import io
import os
import sys
import zipfile

KEEP_SYSTEMS = {"ALLOPATHY - HUMAN", "AYURVEDIC"}
COLUMNS = ["brand", "generics", "strength", "strength_unit", "dosage_form", "system", "manufacturer", "atc_codes",
           "registration_valid", "validity_date"]
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "register", "dictionary",
                   "nepal_drugs.csv")


def read_source(path: str) -> list[dict]:
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.endswith("/drugs.csv") or n == "drugs.csv")
            text = z.read(name).decode("utf-8")
    else:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    return list(csv.DictReader(io.StringIO(text)))


def main(path: str) -> None:
    rows = [r for r in read_source(path) if r.get("system") in KEEP_SYSTEMS and (r.get("brand") or "").strip()]
    seen, out = set(), []
    for r in rows:
        row = {c: " ".join((r.get(c) or "").split()) for c in COLUMNS}
        key = tuple(row.values())
        if key not in seen:
            seen.add(key)
            out.append(row)
    out.sort(key=lambda r: (r["brand"].lower(), r["generics"].lower(), r["strength"], r["dosage_form"]))
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print(f"{OUT}: {len(out)} products")


if __name__ == "__main__":
    main(sys.argv[1])
