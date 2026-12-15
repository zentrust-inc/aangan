"""R5a: the plugin API (directive 2081 §47 interoperability; Annex 3 item 4 asks that an EMR can be extended).

A plugin is a separate program on the clinic PC (billing, pharmacy stock, lab, decision support…). It talks to Aangan
only through the same local API the page uses, on 127.0.0.1, so the AGPL core stays clean and every rule the page
obeys applies to the plugin too:

- The owner adds each plugin by name and gives it one role: doctor, staff or read-only. Never owner. Owner-only
  screens, accounts, Sync, backup, restore, corrections and whole-register downloads stay closed to it.
- The plugin sends its key in an "Authorization: Bearer" header. The key is shown once; only its hash is kept.
- It may call only the documented paths below (ALLOWED). Saves go through saving.apply like anyone else's, so the
  role's form permissions apply, and a plugin's correction to a saved visit waits for the owner (§35).
- Every call is written to the audit log under the plugin's name, so the owner sees what each plugin read or changed.
- The owner can switch a plugin off; its key stops working at once.

Aangan itself sends nothing anywhere here. What a plugin does with what it reads is up to that program, so the
owner adds only programs the clinic trusts (the Account screen says this).
"""
from __future__ import annotations

import hashlib
import re
import secrets

from . import accounts

ROLES = ("doctor", "staff", "read_only")
PREFIX = "aangan_plugin_"
KEY = re.compile(PREFIX + r"[A-Za-z0-9_-]{43}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS clinic_plugins (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    purpose TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL,
    disabled_at TEXT NOT NULL DEFAULT '',
    last_used_at TEXT NOT NULL DEFAULT ''
);
"""

# (method, path pattern) a plugin may use. Anything else is refused before it reaches the register.
ALLOWED = (
    ("GET", re.compile(r"/api/search")),                    # find patients, as the search box does
    ("GET", re.compile(r"/api/patient/\d+")),               # one patient's record, as the patient page shows it
    ("GET", re.compile(r"/api/fhir/patient/\d+")),          # one patient as an NP Core FHIR Bundle (doctor role)
    ("GET", re.compile(r"/api/(forms|concepts|status)")),   # the clinic's forms and what their answers mean
    ("GET", re.compile(r"/api/form/[A-Za-z0-9_.-]+")),
    ("GET", re.compile(r"/api/drugs")),                     # the DDA registered medicine list
    ("POST", re.compile(r"/api/encounter(/\d+(/void)?)?")),  # save, correct or remove a visit (role rules apply)
)


def allowed(method: str, parts: list[str]) -> bool:
    path = "/" + "/".join(parts)
    return any(method == m and rx.fullmatch(path) for m, rx in ALLOWED)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def _clean_name(value) -> str:
    name = re.sub(r"\s+", " ", str(value or "")).strip()
    if not 2 <= len(name) <= 60:
        raise ValueError("Give the plugin a name of 2 to 60 characters.")
    return name


def add(con, actor, body) -> dict:
    """The owner adds a plugin. Returns the key once; Aangan keeps only its hash."""
    name = _clean_name(body.get("name"))
    role = body.get("role")
    if role not in ROLES:
        raise ValueError("Choose the plugin's role: doctor, staff or read-only. A plugin is never the owner.")
    if con.execute("SELECT 1 FROM clinic_plugins WHERE name=?", (name,)).fetchone():
        raise ValueError("A plugin with this name already exists.")
    purpose = re.sub(r"\s+", " ", str(body.get("purpose") or "")).strip()[:200]
    key = PREFIX + secrets.token_urlsafe(32)
    with con:
        plugin_id = con.execute(
            "INSERT INTO clinic_plugins(name,purpose,role,key_hash,created_at,created_by) VALUES (?,?,?,?,?,?)",
            (name, purpose, role, _hash(key), accounts.now(), accounts.name(actor))).lastrowid
        accounts.audit(con, actor, "plugin.added", plugin_id, f"{name} · {role}")
    return {**get(con, plugin_id), "key": key}


def get(con, plugin_id) -> dict | None:
    row = con.execute("SELECT id,name,purpose,role,created_at,created_by,disabled_at,last_used_at FROM clinic_plugins "
                      "WHERE id=?", (plugin_id,)).fetchone()
    return dict(row) if row else None


def listing(con) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT id,name,purpose,role,created_at,created_by,disabled_at,last_used_at "
                                         "FROM clinic_plugins ORDER BY disabled_at != '', name")]


def switch_off(con, actor, plugin_id) -> dict:
    plugin = get(con, plugin_id)
    if not plugin:
        raise ValueError("Plugin not found.")
    if not plugin["disabled_at"]:
        with con:
            con.execute("UPDATE clinic_plugins SET disabled_at=? WHERE id=?", (accounts.now(), plugin_id))
            accounts.audit(con, actor, "plugin.switched_off", plugin_id, plugin["name"])
    return get(con, plugin_id)


def bearer(header: str | None) -> str | None:
    """The key from an "Authorization: Bearer …" header, or None when the request didn't send one."""
    if not header or not header.startswith("Bearer "):
        return None
    return header[7:].strip()


def actor(con, key: str) -> dict | None:
    """The plugin acting as its role, or None for a wrong, malformed or switched-off key."""
    if not KEY.fullmatch(key or ""):
        return None
    row = con.execute("SELECT * FROM clinic_plugins WHERE key_hash=? AND disabled_at=''", (_hash(key),)).fetchone()
    if not row:
        return None
    return {"id": None, "plugin_id": row["id"], "username": "", "display_name": f"Plugin: {row['name']}",
            "role": row["role"], "disabled": 0, "council_no": ""}


def record_call(con, plugin, method: str, parts: list[str]) -> None:
    with con:
        con.execute("UPDATE clinic_plugins SET last_used_at=? WHERE id=?", (accounts.now(), plugin["plugin_id"]))
        accounts.audit(con, plugin, "plugin.read" if method == "GET" else "plugin.write", "/" + "/".join(parts))
