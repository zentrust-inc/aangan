import base64
import json

from Cryptodome.Hash import SHA256
from Cryptodome.PublicKey import ECC
from Cryptodome.Signature import DSS

from fixtures import seed_clinic
from register import accounts, db, dictionary, formdefs, outbox, remote_access, reports


def _sign(grant, note):
    grant_id, private = grant.split(".")
    key = ECC.import_key(base64.urlsafe_b64decode(private + "=" * (-len(private) % 4)))
    signed = json.dumps(note)
    signature = DSS.new(key, "fips-186-3").sign(SHA256.new(signed.encode())).hex()
    return {"id": note["id"], "grant_id": grant_id, "signed": signed, "signature": signature}


def test_the_pc_rechecks_remote_permissions_and_reports_match(tmp_path):
    path = str(tmp_path / "register.db")
    p = seed_clinic(path)["sita"]
    con = db.connect(path)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    staff = accounts.create(con, owner, {"username": "staff", "display_name": "Test Staff", "pin": "160285", "role": "staff"})
    grant = remote_access.issue(con, owner, staff["id"])
    assert grant.split(".")[1] not in str(remote_access.grants(con))
    note = {"id": "1" * 32, "path": "/api/encounter", "body": {
        "patient_key": p["key"], "form": "follow_up", "date": "2026-12-10", "values": {"weight": 63},
    }}
    envelope = _sign(grant, note)
    content, actor = remote_access.verified_note(con, envelope)
    assert actor["role"] == "staff"
    assert outbox.apply_note(con, content, None, actor=actor)["status"] == "held"
    assert remote_access.verified_note(con, {**envelope, "signed": envelope["signed"].replace("follow_up", "vitals_only")}) is None
    note["body"]["form"] = "vitals_only"
    content, actor = remote_access.verified_note(con, _sign(grant, note))
    assert outbox.apply_note(con, content, None, actor=actor)["status"] == "applied"
    assert outbox.apply_note(con, {"path": "/api/encounter/1/void"}, None, actor=actor)["status"] == "held"
    paper = {"id": "3" * 32, "path": "/api/document", "body": {"patient_key": p["key"]}}
    content, actor = remote_access.verified_note(con, _sign(grant, paper))
    assert outbox.apply_note(con, content, str(tmp_path), actor=actor)["reason"] == "The clinic account cannot use this form."
    accounts.update(con, owner, staff["id"], {"disabled": True})
    assert remote_access.verified_note(con, envelope) is None

    doctor = accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "pin": "182639", "role": "doctor"})
    doctor_grant = remote_access.issue(con, owner, doctor["id"])
    payload, actor = remote_access.verified_note(con, _sign(doctor_grant, {"id": "2" * 32, "path": "/api/encounter/1/sign"}))
    signed = outbox.apply_note(con, payload, None, actor=actor)
    assert signed["status"] == "applied" and signed["result"]["signed_by"] == "Test Doctor"

    request = {"to": "2026-12-10", "where": [{"q": "weight", "op": "any"}], "measure": "weight"}
    labels = {f["name"]: f["label_en"] for f in formdefs.forms_list()}
    expected = reports.run(con, reports.parse(request))
    assert reports.run_snapshot(reports.snapshot(con), request, dictionary.concepts(), labels) == expected
    con.close()
