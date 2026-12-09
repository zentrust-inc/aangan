"""python -m register [serve|app|shortcut|reset-pin]

Settings come from config.ini next to this project (see config.example.ini).
"""
from __future__ import annotations

import argparse
import configparser
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "data_dir": r"C:\Aangan\Register",
    "port": "8765",
    # optional: the DDA Nepal registered-drug list (a .zip), for the medicine box
    "drug_index": "",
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
    ap.add_argument("command", choices=["serve", "app", "shortcut", "reset-pin"], nargs="?", default="serve")
    ap.add_argument("--config")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    from . import clinic

    clinic.configure(cfg)
    os.makedirs(cfg["data_dir"], exist_ok=True)
    if sys.stdout is None or sys.stderr is None:  # opened from the Aangan icon (no black window): messages to a log
        log = open(os.path.join(cfg["data_dir"], "aangan.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    db_path = os.path.join(cfg["data_dir"], "register.db")

    if args.command == "shortcut":  # the Aangan icon on the desktop and in Start (Windows)
        from . import shortcut

        return shortcut.main()
    if args.command == "app":  # the Aangan icon: open it, and it stops when its window is closed
        from . import app

        return app.main(cfg, db_path)
    if args.command == "reset-pin":  # a forgotten superadmin PIN: the next visit to Forms sets a new one
        from . import db as dbm
        from . import formdefs

        formdefs.reset_pin(dbm.connect(db_path))
        print("The superadmin PIN is cleared. Open Forms in Aangan to set a new one.")
        return 0
    from .server import serve

    serve(db_path, int(cfg["port"]), open_browser=not args.no_browser,
          drug_index=cfg.get("drug_index"), backup_dirs=[os.path.join(cfg["data_dir"], "backups")] +
          ([cfg["backup_dir"]] if cfg.get("backup_dir") else []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
