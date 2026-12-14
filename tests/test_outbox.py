"""Changes saved on a phone, taken in by the clinic PC: once only, through the same saving code, PC wins on a clash."""
import gzip
import json
import os
import secrets
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from register import db, entries, mirror, outbox, server  # noqa: E402
from test_mirror import FakeDrive, clinic  # noqa: E402,F401


def _sync(clinic, drive, con, lock):
    return mirror.sync(clinic["dbp"], drive, server.patient, lambda c, pid, d: server.mirror_files(c, pid, d, None),
                       mirror.Status(), search_fn=server.search_rows, api_fn=server.read_api_all,
                       take_in_fn=server.take_in_fn(con, lock, clinic["data_dir"], os.path.join(clinic["data_dir"], "documents")))


def _index(drive, key):
    name, blob = next(v for v in drive.files.values() if v[0] == "index.aan")
    return json.loads(gzip.decompress(mirror.unseal(key, blob, "index")))


def _post(drive, key, folder, path, body, base, made_at="2026-12-08T10:00:00"):
    nid = secrets.token_hex(16)
    note = {"v": 1, "id": nid, "made_at": made_at, "base": base, "device": "iPhone", "path": path, "body": body}
    drive.add(nid + ".aan", mirror.seal(key, gzip.compress(json.dumps(note).encode()), "outbox/" + nid), folder)
    return nid


def test_phone_changes_are_taken_in_once_and_the_pc_wins(clinic):
    con = db.connect(clinic["dbp"])
    lock = threading.Lock()
    drive = FakeDrive()
    assert not _sync(clinic, drive, con, lock).get("error")
    key = mirror.load_key(clinic["data_dir"])
    ix = _index(drive, key)
    folder, base = ix["outbox"], ix["made_at"]
    sita = next(d for d in ix["patients"].values() if d["patient"]["name"] == "Sita Maharjan")

    # a visit for Sita on the PC first, so the phone can correct it
    eid = entries.save(con, {"form": "follow_up", "patient_key": sita["patient"]["key"], "date": "2026-12-01",
                             "entered_by": "Dr M", "values": {"weight": 60}})["encounter_id"]
    base = "2026-12-07T00:00:00"  # the phone's copy was made after that visit was entered
    con.execute("UPDATE entries SET created_at='2026-12-06T09:00:00' WHERE encounter_id=?", (eid,))
    con.commit()

    new = _post(drive, key, folder, "/api/encounter", {"form": "first_visit", "date": "2026-12-08", "entered_by": "Dr M",
                                                       "values": {"name": "Maya Gurung", "mobile": "9811111111", "sex": "Female"}}, base,
                "2026-12-08T09:00:00")
    _post(drive, key, folder, "/api/encounter", {"form": "follow_up", "date": "2026-12-08", "entered_by": "Dr M",
                                                 "patient_key": "pending:" + new, "values": {"weight": 55}}, base, "2026-12-08T09:05:00")
    _post(drive, key, folder, "/api/encounter", {"form": "follow_up", "date": "2026-12-08", "entered_by": "Dr M",
                                                 "patient_key": sita["patient"]["key"], "values": {"weight": 61}}, base)
    fix = _post(drive, key, folder, f"/api/encounter/{eid}", {"form": "follow_up", "date": "2026-12-01", "entered_by": "Dr M",
                                                             "values": {"weight": 59}, "correction": {  # §35
                                                                 "kind": "entry_mistake", "reason": "typed wrong"}}, base)
    # meanwhile, on the PC, the same visit is corrected: the PC's version must stay
    entries.save(con, {"form": "follow_up", "date": "2026-12-01", "entered_by": "Staff", "values": {"weight": 62}}, encounter_id=eid)
    _post(drive, key, folder, "/api/mirror/sync", {"entered_by": "x"}, base)  # not something a phone may ask

    res = _sync(clinic, drive, con, lock)
    assert res["phone"] == {"applied": 3, "held": 2}
    assert drive.list(folder) == []  # every note was taken out of Drive

    maya = con.execute("SELECT * FROM patients WHERE name='Maya Gurung'").fetchone()
    assert maya and con.execute("SELECT clinic_id FROM registry WHERE key=?", (maya["key"],)).fetchone()[0].startswith("C-")
    assert con.execute("SELECT COUNT(*) FROM encounters WHERE patient_key=?", (maya["key"],)).fetchone()[0] == 2
    page = server.patient(con, sita["patient"]["id"])
    v = {e["id"]: e for e in page["encounters"]}
    assert v[eid]["values"]["weight"] in ("62", "62.0")  # the PC won
    assert any(e["date"] == "2026-12-08" for e in page["encounters"])
    assert [h["id"] for h in page["phone_held"]] == [fix] and "changed on the clinic PC" in page["phone_held"][0]["reason"]

    # the new index tells the phone what was taken in; its waiting list empties
    ix2 = _index(drive, key)
    assert {new, fix} <= set(ix2["taken_in"])
    assert any(d["patient"]["name"] == "Maya Gurung" for d in ix2["patients"].values())

    # a note seen again (Drive kept a copy) is not applied twice
    drive.add(new + ".aan", b"whatever", folder)
    assert outbox.take_in(con, drive, key, folder, None) == {"applied": 0, "held": 0}
    assert con.execute("SELECT COUNT(*) FROM patients WHERE name='Maya Gurung'").fetchone()[0] == 1

    # from Review on the PC: apply the phone's correction after all
    assert outbox.resolve(con, fix, "apply", None) == {"ok": True}
    page = server.patient(con, sita["patient"]["id"])
    assert {e["id"]: e for e in page["encounters"]}[eid]["values"]["weight"] in ("59", "59.0") and not page["phone_held"]


def test_a_note_locked_with_another_key_is_left_alone(clinic):
    con = db.connect(clinic["dbp"])
    drive = FakeDrive()
    _sync(clinic, drive, con, threading.Lock())
    key = mirror.load_key(clinic["data_dir"])
    folder = _index(drive, key)["outbox"]
    _post(drive, secrets.token_bytes(32), folder, "/api/encounter", {"form": "first_visit", "entered_by": "x", "values": {"name": "Evil"}}, None)
    assert outbox.take_in(con, drive, key, folder, None) == {"applied": 0, "held": 0}
    assert len(drive.list(folder)) == 1
