"""Device-specific signing keys for remote writes."""
import base64
import json
import re
import secrets

from . import accounts

PREFIX = "remote_grant:"
WRITE = re.compile(r"^/api/(?:encounter(?:/\d+(?:/sign)?)?|document)$")


def issue(con, actor, user_id):
    from Cryptodome.PublicKey import ECC

    row = con.execute("SELECT id FROM clinic_users WHERE id=? AND disabled=0", (user_id,)).fetchone()
    if not row:
        raise ValueError("Choose an active clinic account.")
    key = ECC.generate(curve="P-256")
    grant_id = secrets.token_hex(24)
    info = {"user_id": user_id, "public": key.public_key().export_key(format="PEM")}
    with con:
        con.execute("INSERT INTO meta(k, v) VALUES (?, ?)", (PREFIX + grant_id, json.dumps(info)))
        accounts.audit(con, actor, "remote.enrolled", user_id)
    private = base64.urlsafe_b64encode(key.export_key(format="DER", use_pkcs8=True)).decode("ascii").rstrip("=")
    return grant_id + "." + private


def _grant_rows(con):
    active = {u["id"]: u for u in accounts.users(con) if not u["disabled"]}
    for row in con.execute("SELECT k,v FROM meta WHERE k GLOB ?", (PREFIX + "*",)):
        try:
            data = json.loads(row["v"])
            user = active.get(data["user_id"])
        except (ValueError, KeyError, TypeError):
            continue
        if user:
            yield row["k"][len(PREFIX):], data["public"], user


def grants(con):
    if not accounts.configured(con):
        return None
    return {grant_id: user for grant_id, _, user in _grant_rows(con)}


def verified_note(con, envelope):
    """Return the signed payload and the current PC account, or refuse."""
    from Cryptodome.Hash import SHA256
    from Cryptodome.PublicKey import ECC
    from Cryptodome.Signature import DSS

    grant_id, payload, signed = (envelope.get(k) for k in ("grant_id", "signed", "signature"))
    if not all(isinstance(v, str) for v in (grant_id, payload, signed)) or not re.fullmatch(r"[0-9a-f]{128}", signed):
        return None
    for candidate, public, user in _grant_rows(con):
        if grant_id != candidate:
            continue
        try:
            DSS.new(ECC.import_key(public), "fips-186-3").verify(SHA256.new(payload.encode("utf-8")), bytes.fromhex(signed))
            data = json.loads(payload)
        except (ValueError, UnicodeError):
            return None
        return (data, user) if isinstance(data, dict) and data.get("id") == envelope.get("id") else None
    return None
