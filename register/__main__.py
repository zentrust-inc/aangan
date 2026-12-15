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
    ap.add_argument("command", choices=["serve", "app", "shortcut", "reset-pin", "reset-owner-pin"], nargs="?", default="serve")
    ap.add_argument("--config")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--user", help="Owner username for reset-owner-pin")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    from . import clinic

    clinic.configure(cfg)
    os.makedirs(cfg["data_dir"], exist_ok=True)
    from . import logs

    # aangan.log in the data folder, however Aangan was started (D1). Start Aangan.bat still shows every message in
    # its black window; the Aangan icon has no window, so there the log is the only place they go.
    logs.setup(cfg["data_dir"], args.command, streams=args.command in ("serve", "app"))
    db_path = os.path.join(cfg["data_dir"], "register.db")

    if args.command == "shortcut":  # the Aangan icon on the desktop and in Start (Windows)
        from . import shortcut

        return shortcut.main()
    if args.command == "app":  # the Aangan icon: open it, and it stops when its window is closed
        from . import app

        return app.main(cfg, db_path)
    if args.command == "reset-owner-pin":
        import getpass
        from . import accounts, db

        if not args.user:
            ap.error("reset-owner-pin needs --user followed by the owner's username")
        pin = getpass.getpass("New owner PIN: ")
        if pin != getpass.getpass("Repeat the new owner PIN: "):
            ap.error("The PINs do not match")
        connection = db.connect(db_path)
        try:
            accounts.recover_owner(connection, args.user, pin)
        except ValueError as exc:
            ap.error(str(exc))
        finally:
            connection.close()
        print("Owner PIN reset. Sign in with the new PIN.")
        return 0
    if args.command == "reset-pin":  # earlier installs used one superadmin PIN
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
