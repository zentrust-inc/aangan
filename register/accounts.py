"""Named clinic accounts and a local, append-only audit trail."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
import secrets
import time

from . import dictionary as dic, formdefs

ROLES = {"owner", "doctor", "staff", "read_only"}
SESSION_AGE = 30 * 60
ATTEMPTS = 5
LOCK_FOR = 5 * 60
COOKIE = "aangan_session"


def configured(con):
    return bool(con.execute("SELECT 1 FROM clinic_users LIMIT 1").fetchone())


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def audit(con, actor, action, key, detail=""):
    if not actor:
        return
    con.execute("INSERT INTO clinic_audit(created_at,user_id,actor,action,record_key,detail) VALUES (?,?,?,?,?,?)",
                (now(), actor.get("id"), actor["display_name"], action, str(key), str(detail)[:300]))


def name(actor):
    return actor["display_name"] if isinstance(actor, dict) else actor


def public(row):
    out = {k: row[k] for k in ("id", "username", "display_name", "role", "disabled")}
    out["council_no"] = row["council_no"] if "council_no" in row.keys() else ""
    return out


# A professional council registration number (directive 2081 §22(3)), as the person writes it, e.g. "NMC 12345".
_COUNCIL_NO = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ./-]{0,29}")


def _council_no(value):
    value = " ".join(str(value or "").split())
    if value and not _COUNCIL_NO.fullmatch(value):
        raise ValueError("Write the council registration number with letters, numbers, spaces, dots, dashes or slashes.")
    return value


def signature(actor):
    """The name a signed note keeps: the display name, and the council number when the account has one."""
    if not isinstance(actor, dict):
        return actor
    number = actor.get("council_no") or ""
    return f"{actor['display_name']} ({number})" if number else actor["display_name"]


def _pin(pin):
    return formdefs._pin_ok(str(pin or ""))


def _valid_pin(stored, pin):
    try:
        _, rounds, salt, _ = stored.split("$")
        return hmac.compare_digest(stored, formdefs._hash(str(pin or ""), bytes.fromhex(salt), int(rounds)))
    except (AttributeError, TypeError, ValueError):
        return False


def _token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _create_session(con, user, token=None):
    token = token or secrets.token_urlsafe(32)
    con.execute("DELETE FROM clinic_sessions WHERE expires_at<=?", (time.time(),))
    con.execute("INSERT INTO clinic_sessions(token_hash, user_id, expires_at) VALUES (?,?,?)",
                (_token_hash(token), user["id"], time.time() + SESSION_AGE))
    return token


def session(con, token, touch=True):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    hashed = _token_hash(token)
    row = con.execute("SELECT u.* FROM clinic_sessions s JOIN clinic_users u ON u.id=s.user_id "
                      "WHERE s.token_hash=? AND s.expires_at>? AND u.disabled=0", (hashed, time.time())).fetchone()
    if row and touch:
        with con:
            con.execute("UPDATE clinic_sessions SET expires_at=? WHERE token_hash=?", (time.time() + SESSION_AGE, hashed))
    return public(row) if row else None


def logout(con, token):
    if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        with con:
            con.execute("DELETE FROM clinic_sessions WHERE token_hash=?", (_token_hash(token),))


def _create(con, body, role):
    username = str(body.get("username") or "").strip().casefold()
    display = str(body.get("display_name") or "").strip()[:80]
    pin = str(body.get("pin") or "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{1,39}", username) or not display:
        raise ValueError("Enter a name and a username of 2 to 40 letters, numbers, dots, or dashes.")
    if (err := _pin(pin)) is not None:
        raise ValueError(err)
    if role not in ROLES or con.execute("SELECT 1 FROM clinic_users WHERE username=?", (username,)).fetchone():
        raise ValueError("Choose a role and a username that is not already in use.")
    council = _council_no(body.get("council_no"))
    user_id = con.execute("INSERT INTO clinic_users(username,display_name,role,pin_hash,council_no) VALUES (?,?,?,?,?)",
                          (username, display, role, formdefs._hash(pin, secrets.token_bytes(16)), council)).lastrowid
    return {"id": user_id, "username": username, "display_name": display, "role": role, "disabled": 0,
            "council_no": council}


def bootstrap(con, body):
    if configured(con):
        raise ValueError("An owner account already exists.")
    if formdefs.has_pin(con):
        prior = formdefs.login(con, str(body.get("old_pin") or ""))
        if prior.get("errors"):
            raise ValueError(prior["errors"][0])
        formdefs.logout(prior["token"])
    with con:
        user = _create(con, body, "owner")
        audit(con, user, "account.created", user["id"], "owner")
        token = _create_session(con, user)
    return user, token


def login(con, body):
    username, pin = str(body.get("username") or "").strip().casefold(), str(body.get("pin") or "")
    row = con.execute("SELECT * FROM clinic_users WHERE username=?", (username,)).fetchone()
    if not row or row["disabled"]:
        formdefs._hash(pin[:12], b"\x00" * 16)
        raise ValueError("Check your username and PIN.")
    t = time.time()
    if t < row["locked_until"]:
        raise ValueError("Too many attempts. Try again in five minutes or ask the owner to reset your PIN.")
    if len(pin) > 12 or not _valid_pin(row["pin_hash"], pin):
        failures = (0 if row["locked_until"] else row["failures"]) + 1
        with con:
            con.execute("UPDATE clinic_users SET failures=?,locked_until=? WHERE id=?",
                        (failures, t + LOCK_FOR if failures >= ATTEMPTS else 0, row["id"]))
        raise ValueError("Check your username and PIN.")
    with con:
        con.execute("UPDATE clinic_users SET failures=0,locked_until=0 WHERE id=?", (row["id"],))
        token = _create_session(con, row)
    return public(row), token


def users(con):
    return [public(row) for row in con.execute("SELECT * FROM clinic_users ORDER BY display_name, username")]


def create(con, actor, body):
    with con:
        result = _create(con, body, body.get("role"))
        audit(con, actor, "account.created", result["id"], result["role"])
    return result


def update(con, actor, user_id, body):
    old = con.execute("SELECT * FROM clinic_users WHERE id=?", (user_id,)).fetchone()
    if not old:
        raise ValueError("Account not found.")
    disabled, role = bool(body.get("disabled", old["disabled"])), body.get("role", old["role"])
    if role not in ROLES or (user_id == actor["id"] and (disabled or role != old["role"])):
        raise ValueError("You cannot disable your own account or change your own role.")
    display = str(body.get("display_name", old["display_name"])).strip()[:80]
    if not display:
        raise ValueError("Enter a display name.")
    council = _council_no(body.get("council_no", old["council_no"]))
    pin = body.get("pin")
    with con:
        if pin is not None:
            reset_pin(con, old, pin, actor)
        con.execute("UPDATE clinic_users SET role=?,disabled=?,display_name=?,council_no=? WHERE id=?",
                    (role, disabled, display, council, user_id))
        if role != old["role"] or disabled:
            con.execute("DELETE FROM clinic_sessions WHERE user_id=?", (user_id,))
        audit(con, actor, "account.updated", user_id, ("Disabled, " if disabled else "") + role)
    return {"ok": True}


def reset_pin(con, user, pin, actor):
    pin = str(pin or "")
    if (err := _pin(pin)) is not None:
        raise ValueError(err)
    con.execute("UPDATE clinic_users SET pin_hash=?,failures=0,locked_until=0 WHERE id=?",
                (formdefs._hash(pin, secrets.token_bytes(16)), user["id"]))
    con.execute("DELETE FROM clinic_sessions WHERE user_id=?", (user["id"],))
    audit(con, actor, "account.pin_reset", user["id"])


def recover_owner(con, username, pin):
    user = con.execute("SELECT * FROM clinic_users WHERE username=? AND role='owner' AND disabled=0",
                       (username.strip().casefold(),)).fetchone()
    if not user:
        raise ValueError("Active owner account not found.")
    who = {"id": user["id"], "display_name": user["display_name"] + " (local recovery)"}
    with con:
        reset_pin(con, user, pin, who)
        if "totp_secret" in user.keys() and user["totp_secret"]:  # lost phone and recovery codes: start again
            from . import twofactor
            twofactor.clear_for_recovery(con, user["id"])
            audit(con, who, "twofactor.off", user["id"], "local owner recovery on the PC")


def staff_fields(definition, form):
    """What staff may fill on a new-patient form they are not otherwise allowed: Who, ID documents, payment, address
    and vitals."""
    return {q["id"] for section in definition["sections"] for q in section["concepts"]
            if q.get("class") == "Demographic" or section["set"] in REGISTRATION_SECTIONS}


# The front desk's part of registering a patient (directive 2081, §18): who, their IDs, who pays, address, vitals.
REGISTRATION_SECTIONS = {"identity", "id_documents", "payment", "address", "vitals"}


def may_fill(role, form):
    """Whether this role may record visits with this form. The owner always may; read-only never does."""
    if role == "owner":
        return True
    info = dic.form_info(form) if isinstance(form, str) else None
    return bool(info and role in dic.ACCESS_ROLES and info["access"].get(role))


def registers_only(actor, form):
    """Staff who are not allowed a new-patient form may still use it to register someone: Who, address and vitals."""
    return bool(actor and actor["role"] == "staff" and not may_fill("staff", form))


def can_save(con, actor, path, body):
    if not actor or actor["role"] == "owner":
        return True
    role = actor["role"]
    if role not in dic.ACCESS_ROLES:
        return False
    parts = path.strip("/").split("/")
    if parts == ["api", "document"] and role == "staff":
        from .documents import PHOTO
        return body.get("doc_type") == PHOTO  # staff at the desk may add a patient's photo, not their papers
    if parts[1] != "encounter" or len(parts) > 3:
        return role == "doctor"  # documents, and withdrawing a visit
    form = body.get("form")
    if len(parts) == 3:
        current = con.execute("SELECT form FROM encounters WHERE id=? AND voided=0", (parts[2],)).fetchone()
        if not current:
            return role == "doctor"  # the save itself answers "visit not found"
        form = current["form"]
    definition = dic.form(form) if isinstance(form, str) else None
    if not definition:
        return role == "doctor"  # the save itself answers "unknown form"
    if may_fill(role, form):
        return True
    if role != "staff" or len(parts) != 2 or definition.get("kind") != "first" or body.get("patient_key") or body.get("rows"):
        return False
    values = body.get("values") or {}
    return isinstance(values, dict) and set(values).issubset(staff_fields(definition, form))
