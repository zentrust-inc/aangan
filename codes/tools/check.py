"""Check the code lists and the examples. Standard library only; uses jsonschema too if it is installed.

    python tools/check.py
"""
import csv, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
problems = []

concepts = list(csv.DictReader(open(ROOT.parent / "register" / "dictionary" / "concepts.csv", encoding="utf-8")))
ids = [c["id"] for c in concepts]
dupes = sorted({i for i in ids if ids.count(i) > 1})
if dupes:
    problems.append(f"duplicate concept ids: {dupes}")
for c in concepts:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", c["id"]):
        problems.append(f"bad concept id: {c['id']!r}")
    if not c["name_en"]:
        problems.append(f"{c['id']}: no English name")
known = set(ids)

labs = list(csv.DictReader(open(ROOT / "labs.csv", encoding="utf-8")))
for l in labs:
    if l["code"] not in known:
        problems.append(f"labs.csv {l['code']}: not in concepts.csv")
    if not l["printed_names"]:
        problems.append(f"labs.csv {l['code']}: no printed names")

schema = json.load(open(ROOT / "exchange" / "zentrust.exchange.v1.schema.json", encoding="utf-8"))
try:
    import jsonschema
except ImportError:
    jsonschema = None

for ex in sorted((ROOT / "examples").glob("*.json")):
    msg = json.load(open(ex, encoding="utf-8"))
    if msg.get("format") != "zentrust.exchange.v1":
        problems.append(f"{ex.name}: wrong format")
    if msg.get("kind") not in msg:
        problems.append(f"{ex.name}: kind {msg.get('kind')!r} has no block")
    for a in (msg.get("told") or {}).get("answers", []):
        if a["code"] not in known:
            problems.append(f"{ex.name}: unknown code {a['code']}")
    if jsonschema:
        for e in jsonschema.Draft202012Validator(schema).iter_errors(msg):
            problems.append(f"{ex.name}: {e.message}")

no_ne = sum(1 for c in concepts if not c["name_ne"])
print(f"{len(concepts)} concepts ({no_ne} without a Nepali name), {len(labs)} lab tests, "
      f"{len(list((ROOT / 'examples').glob('*.json')))} examples, schema check {'on' if jsonschema else 'off (pip install jsonschema)'}")
for p in problems:
    print("PROBLEM:", p)
sys.exit(1 if problems else 0)
