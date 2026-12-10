"""B4: reports on the clinic's own data. Counts for a period and a list of patients found by their answers, with no
averages, ranges or flags. Made-up patients only (tests/fixtures.py)."""
import json
import csv
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fixtures import WHO, seed_clinic  # noqa: E402
from register import accounts, db, entries, reports, server  # noqa: E402


@pytest.fixture()
def clinic(tmp_path):
    dbp = str(tmp_path / "register.db")
    people = seed_clinic(dbp)
    con = db.connect(dbp)
    yield con, people
    con.close()


def report(con, **req):
    return reports.run(con, reports.parse({"to": "2026-12-10", **req}))


def names(result):
    return [p["name"] for p in result["patients"]]


def test_counts_for_a_period_by_bs_month(clinic):
    con, _ = clinic
    r = report(con, **{"from": "2021-01-01", "to": "2021-03-31"})
    c = r["counts"]
    # in these three months: Bikram's lab report (9 Jan) and Sita's first visit with its lab report (2 Mar)
    assert (c["patients"], c["new_patients"], c["visits"], c["lab_reports"]) == (2, 1, 1, 2)
    assert not c["by_year"]
    assert [m["label"] for m in c["months"]] == ["2077 पुस", "2077 माघ", "2077 फागुन", "2077 चैत"]
    assert c["months"][0]["from"] == "2021-01-01" and c["months"][-1]["to"] == "2021-03-31"
    assert sum(m["visits"] + m["lab_reports"] for m in c["months"]) == 3
    assert {f["form"]: f["visits"] for f in c["forms"]} == {"first_visit": 1, "lab_report": 2}
    # a long period is counted by BS year
    assert report(con)["counts"]["by_year"]


def test_a_number_uses_the_latest_reading_and_shows_it_as_recorded(clinic):
    con, _ = clinic
    # Sita: 8.1 then 7.2; Bikram: 9.4 then 7.0; the other Bikram 6.0; Kamala 6.8
    assert names(report(con, where=[{"q": "hba1c", "op": "ge", "v": "7.1"}])) == ["Sita Maharjan"]
    assert names(report(con, where=[{"q": "hba1c", "op": "ge", "v": 9}])) == []          # 9.4 was not the latest
    assert names(report(con, where=[{"q": "hba1c", "op": "le", "v": 6.8}])) == ["Bikram Shrestha", "Kamala Tuladar"]
    # up to the end date only: at the end of 2020 Bikram's latest was still 9.4
    early = report(con, **{"from": "2019-01-01", "to": "2020-12-31"}, where=[{"q": "hba1c", "op": "ge", "v": 9}],
                   measure="hba1c")
    assert names(early) == ["Bikram Shresta"]
    assert early["patients"][0]["shown"] == [{"value": "9.4", "date": "2020-01-05"}]
    assert early["patients"][0]["readings"] == [["2020-01-05", 9.4]]
    assert early["conditions"] == ["latest HbA1c is at least 9 %"]


def test_answers_look_at_the_whole_record_and_the_list_is_who_was_seen(clinic):
    con, people = clinic
    # Sita's sex was recorded in 2021; she is seen again in 2022 with a lab report only
    r = report(con, **{"from": "2022-01-01", "to": "2022-12-31"}, where=[{"q": "sex", "op": "is", "v": "female"}])
    assert names(r) == ["Sita Maharjan"] and r["conditions"] == ["Sex is Female"]
    assert r["patients"][0]["shown"][0] == {"value": "Female", "date": "2021-03-02"}
    assert r["patients"][0]["visits"] == 0  # a typed lab report is not counted as a visit
    # text contains, ignoring case; conditions are joined by AND
    r = report(con, where=[{"q": "accompanied_by", "op": "contains", "v": "DAUGHTER"}, {"q": "creatinine", "op": "any"}])
    assert names(r) == ["Kamala Tuladar"]
    assert names(report(con, where=[{"q": "accompanied_by", "op": "contains", "v": "daughter"},
                                    {"q": "tsh", "op": "any"}])) == []
    # a withdrawn visit is not counted, and its answers are not used
    eid = con.execute("SELECT id FROM encounters WHERE patient_key=? AND form='first_visit'", (people["kamala"]["key"],)).fetchone()[0]
    entries.void_encounter(con, eid, WHO, "entered on the wrong patient")
    assert names(report(con, where=[{"q": "accompanied_by", "op": "any"}])) == ["Bikram Shresta", "Sita Maharjan"]
    assert report(con)["counts"]["visits"] == 3


def test_requests_are_checked_in_plain_words(clinic):
    with pytest.raises(ValueError, match="start date is after"):
        reports.parse({"from": "2022-01-01", "to": "2021-01-01"})
    with pytest.raises(ValueError, match="type a number"):
        reports.parse({"where": [{"q": "hba1c", "op": "ge", "v": "high"}]})
    with pytest.raises(ValueError, match="Choose a question"):
        reports.parse({"where": [{"q": "name", "op": "any"}]})  # who someone is: the search box finds that
    with pytest.raises(ValueError, match="up to 3"):
        reports.parse({"where": [{"q": "hba1c"}] * 4})
    with pytest.raises(ValueError, match="number question"):
        reports.parse({"measure": "sex"})
    qs = {q["id"]: q for q in reports.questions(clinic[0])}
    assert qs["hba1c"]["kind"] == "number" and qs["sex"]["answers"] == ["Male", "Female", "Other"]
    assert "name" not in qs and "mobile" not in qs


def test_the_download_opens_in_excel_with_nepali_and_adds_nothing(clinic):
    con, _ = clinic
    result = reports.run(con, reports.parse({"to": "2026-12-10", "where": [{"q": "hba1c", "op": "ge", "v": 7}],
                                             "measure": "hba1c"}), limit=None, include_codes=True)
    data = reports.csv_bytes(result)
    assert data.startswith("﻿".encode())
    lines = data.decode("utf-8-sig").splitlines()
    assert lines[0].startswith("Clinic number,Name,Sex,Date of birth,Mobile")
    row = next(r for r in csv.reader(lines) if r and r[0] == "C-00001")
    assert row == ["C-00001", "Sita Maharjan", "Female", "", "9800000011", "1", "2022-03-09", "2078-11-25",
                   "7.2", "4548-4", "2022-03-09", "2", "8.1", "4548-4", "2021-03-02", "7.2", "4548-4", "2022-03-09"]
    text = data.decode("utf-8-sig").lower()
    for word in ("average", "mean", "high", "low", "normal", "control"):
        assert word not in text


def test_only_doctors_and_the_owner_open_reports_and_only_the_owner_downloads(clinic):
    con, _ = clinic
    owner, owner_token = accounts.bootstrap(con, {"username": "owner", "display_name": "Test Owner", "pin": "425613"})
    for username, role, pin in (("staff", "staff", "105739"), ("doctor", "doctor", "160285"), ("visitor", "read_only", "340184")):
        accounts.create(con, owner, {"username": username, "display_name": "Test " + username, "role": role, "pin": pin})
    tokens = {"owner": owner_token}
    for username, pin in (("staff", "105739"), ("doctor", "160285"), ("visitor", "340184")):
        tokens[username] = accounts.login(con, {"username": username, "pin": pin})[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(con, threading.Lock(), require_accounts=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    q = urllib.parse.quote(json.dumps({"to": "2026-12-10", "where": [{"q": "hba1c", "op": "ge", "v": 7}]}))

    def get(who, path):
        req = urllib.request.Request(base + path, headers={"Cookie": f"{accounts.COOKIE}={tokens[who]}"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    try:
        for who in ("staff", "visitor"):
            assert get(who, "/api/reports/questions")[0] == 403
            assert get(who, "/api/reports/run?r=" + q)[0] == 403
        status, body = get("doctor", "/api/reports/run?r=" + q)
        assert status == 200 and json.loads(body)["matched"] == 2
        assert get("doctor", "/api/reports/csv?r=" + q)[0] == 403
        bad = urllib.parse.quote(json.dumps({"from": "2022-01-01", "to": "2021-01-01"}))
        status, body = get("doctor", "/api/reports/run?r=" + bad)
        assert status == 400 and "after the end date" in json.loads(body)["errors"][0]
        status, body = get("owner", "/api/reports/csv?r=" + q)
        assert status == 200 and "Sita Maharjan" in body.decode("utf-8-sig")
        audit = con.execute("SELECT actor, detail FROM clinic_audit WHERE action='report.downloaded'").fetchall()
        assert [tuple(a) for a in audit] == [("Test Owner", "2 patients · latest HbA1c is at least 7 %")]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_a_medicine_is_found_by_part_of_its_name(tmp_path):
    from register import demo
    s = demo.open_demo(str(tmp_path))
    r = reports.run(s.con, reports.parse({"where": [{"q": "medicine", "op": "contains", "v": "METFORMIN"}]}))
    assert r["matched"] >= 1 and all("metformin" in p["shown"][0]["value"].lower() for p in r["patients"])
    assert r["conditions"] == ["Medicine contains METFORMIN"]
    assert {q["id"]: q["free"] for q in reports.questions(s.con)}["medicine"] is True
