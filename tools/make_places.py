"""Build register/dictionary/places.csv from local-states-nepal (MIT, (c) 2020 Sagar Gautam).

Source: https://github.com/sagautam5/local-states-nepal  dataset/alldataset/{en,np}.json
Usage: python tools/make_places.py en.json np.json
"""
import csv, json, os, sys

PROVINCE_EN = {1: "Koshi", 2: "Madhesh", 3: "Bagmati", 4: "Gandaki", 5: "Lumbini", 6: "Karnali", 7: "Sudurpashchim"}
PROVINCE_NE = {1: "कोशी", 2: "मधेश", 3: "बागमती", 4: "गण्डकी", 5: "लुम्बिनी", 6: "कर्णाली", 7: "सुदूरपश्चिम"}
CATEGORY = {1: "Metropolitan City", 2: "Sub-Metropolitan City", 3: "Municipality", 4: "Rural Municipality"}


def _list(x):
    return list(x.values()) if isinstance(x, dict) else list(x)


def main(en_path, np_path):
    en, ne = json.load(open(en_path, encoding="utf-8")), json.load(open(np_path, encoding="utf-8"))
    ne_d = {d["id"]: d for p in ne for d in _list(p["districts"])}
    ne_m = {m["id"]: m for d in ne_d.values() for m in _list(d["municipalities"])}
    out = os.path.join(os.path.dirname(__file__), "..", "register", "dictionary", "places.csv")
    n = 0
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["province", "province_ne", "district", "district_ne", "municipality", "municipality_ne", "category", "wards"])
        for p in en:
            for d in _list(p["districts"]):
                for m in _list(d["municipalities"]):
                    w.writerow([PROVINCE_EN[p["id"]], PROVINCE_NE[p["id"]], d["name"].strip(), ne_d[d["id"]]["name"].strip(), m["name"].strip(),
                                ne_m[m["id"]]["name"].strip(), CATEGORY.get(m["category_id"], ""), max(m["wards"]) if m["wards"] else ""])
                    n += 1
    print(n, "local levels")


if __name__ == "__main__":
    main(*sys.argv[1:3])
