"""python -m register [import|serve|report|reset-pin]

Settings come from config.ini next to this project (see config.example.ini).
"""
from __future__ import annotations

import argparse
import configparser
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "patients_dir": r"F:\Mero Kagaz\Health Data Patients",
    "labs_dir": r"F:\Mero Kagaz\Blood Reports",
    "data_dir": r"F:\Mero Kagaz\Register",
    "port": "8765",
    # the DDA Nepal registered-drug list built for Abhilekh; used for the medicine box
    "drug_index": r"F:\Chauthe Google Drive\Kakani-3\Abhilekh\abhilekh-nepal-drugs.zip",
    # optional second copy of the daily backup, e.g. a USB stick (data_dir\backups is always kept)
    "backup_dir": "",
}


def load_config(path: str | None = None) -> dict:
    cfg = dict(DEFAULTS)
    path = path or os.path.join(ROOT, "config.ini")
    if os.path.exists(path):
        cp = configparser.ConfigParser()
        cp.read(path, encoding="utf-8")
        if cp.has_section("register"):
            cfg.update({k: v for k, v in cp.items("register")})
    return cfg


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="register")
    ap.add_argument("command", choices=["import", "serve", "report", "reset-pin"], nargs="?", default="serve")
    ap.add_argument("--config")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    os.makedirs(cfg["data_dir"], exist_ok=True)
    db_path = os.path.join(cfg["data_dir"], "register.db")

    if args.command == "import" or (args.command == "serve" and not os.path.exists(db_path)):
        from . import importer

        for key in ("patients_dir", "labs_dir"):
            if not os.path.isdir(cfg[key]):
                print(f"Folder not found: {cfg[key]}  (set {key} in config.ini)")
        from . import dictionary as dic

        dic.load_drug_index(cfg.get("drug_index"))  # History medicines not on the clinic list are looked up here
        print("Importing… (your original files are only read, never changed)")
        rep = importer.run(db_path, cfg["patients_dir"], cfg["labs_dir"])
        text = rep.as_text()
        print(text)
        with open(os.path.join(cfg["data_dir"], "import-report.txt"), "w", encoding="utf-8") as f:
            f.write(text + "\n")
        if args.command == "import":
            return 0
    if args.command == "reset-pin":  # a forgotten superadmin PIN: the next visit to Forms sets a new one
        from . import db as dbm
        from . import formdefs

        formdefs.reset_pin(dbm.connect(db_path))
        print("The superadmin PIN is cleared. Open Forms in Aangan to set a new one.")
        return 0
    if args.command == "report":
        from . import db as dbm

        con = dbm.connect(db_path)
        row = con.execute("SELECT v FROM meta WHERE k='report'").fetchone()
        print(row[0] if row else "No import yet.")
        return 0
    from .server import serve

    serve(db_path, int(cfg["port"]), open_browser=not args.no_browser,
          drug_index=cfg.get("drug_index"), backup_dirs=[os.path.join(cfg["data_dir"], "backups")] +
          ([cfg["backup_dir"]] if cfg.get("backup_dir") else []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
