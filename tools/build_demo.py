"""Build the public demo snapshot from the repository's synthetic test clinic."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from fixtures import seed_clinic
from register import clinic, db, server


def build():
    clinic.configure({"clinic_name": "Demo clinic", "clinic_prefix": "DEMO-"})
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "register.db")
        with patch("register.entries._now", return_value="2024-01-01T00:00:00"):
            records = seed_clinic(path)
        con = db.connect(path)
        try:
            snapshot = {
                "patients": {str(row["id"]): server.patient(con, row["id"]) for row in records.values()},
                "search": server.search_rows(con),
                "api": server.read_api_all(con),
            }
        finally:
            con.close()
    # A snapshot uses public synthetic records only. Device and backup state belong to the clinic PC.
    snapshot["api"]["/api/status"] = {"patients": len(records), **clinic.public()}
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
