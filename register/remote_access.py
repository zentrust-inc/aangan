"""Clinic-issued remote grants. Only their hashes are kept on the PC or copied to the mirror."""
import hashlib
import re
import secrets

from . import accounts

PREFIX = "remote_grant:"
WRITE = re.compile(r"^/api/encounter(?:/\d+(?:/sign)?)?$")


def issue(con, actor, user_id):
    row = con.execute("SELECT * FROM clinic_users WHERE id=? AND disabled=0", (user_id,)).fetchone()
    if not row:
        raise ValueError("Choose an active clinic account.")
    token = secrets.token_hex(24)
    with con:
        con.execute("INSERT INTO meta(k, v) VALUES (?, ?)", (PREFIX + _digest(token), str(user_id)))
        accounts.audit(con, actor, "remote.enrolled", user_id)
    return token


def _digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def actor_for(con, token):
    if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{48}", token):
        return None
    row = con.execute("SELECT u.* FROM clinic_users u JOIN meta m ON m.v=CAST(u.id AS TEXT) "
                      "WHERE m.k=? AND u.disabled=0", (PREFIX + _digest(token),)).fetchone()
    return accounts.public(row) if row else None


def grants(con):
    if not accounts.configured(con):
        return None
    return {row["k"][len(PREFIX):]: accounts.public(row) for row in con.execute(
        "SELECT m.k, u.* FROM meta m JOIN clinic_users u ON m.v=CAST(u.id AS TEXT) "
        "WHERE m.k GLOB ? AND u.disabled=0", (PREFIX + "*",))}
