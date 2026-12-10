from fixtures import seed_clinic
from register import accounts, db, outbox, remote_access, reports


def test_the_pc_rechecks_remote_permissions_and_reports_match(tmp_path):
    path = str(tmp_path / "register.db")
    p = seed_clinic(path)["sita"]
    con = db.connect(path)
    owner, _ = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "483027"})
    staff = accounts.create(con, owner, {"username": "staff", "display_name": "Test Staff", "pin": "160285", "role": "staff"})
    grant = remote_access.issue(con, owner, staff["id"])
    assert grant not in str(remote_access.grants(con))
    assert remote_access.actor_for(con, grant)["role"] == "staff"
    note = {"path": "/api/encounter", "grant": grant, "body": {
        "patient_key": p["key"], "form": "follow_up", "date": "2026-12-10", "values": {"weight": 63},
    }}
    assert outbox.apply_note(con, note, None)["status"] == "held"
    note["body"]["form"] = "vitals_only"
    assert outbox.apply_note(con, note, None)["status"] == "applied"
    assert outbox.apply_note(con, {"path": "/api/encounter/1/void", "grant": grant}, None)["status"] == "held"
    accounts.update(con, owner, staff["id"], {"disabled": True})
    assert remote_access.actor_for(con, grant) is None

    doctor = accounts.create(con, owner, {"username": "doctor", "display_name": "Test Doctor", "pin": "182639", "role": "doctor"})
    doctor_grant = remote_access.issue(con, owner, doctor["id"])
    signed = outbox.apply_note(con, {"path": "/api/encounter/1/sign", "grant": doctor_grant}, None)
    assert signed["status"] == "applied" and signed["result"]["signed_by"] == "Test Doctor"

    from register import dictionary, formdefs
    request = {"to": "2026-12-10", "where": [{"q": "weight", "op": "any"}], "measure": "weight"}
    labels = {f["name"]: f["label_en"] for f in formdefs.forms_list()}
    expected = reports.run(con, reports.parse(request))
    assert reports.run_snapshot(reports.snapshot(con), request, dictionary.concepts(), labels) == expected
    con.close()
