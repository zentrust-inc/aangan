"""Clinic-scale budgets sampled on a dedicated CI runner, with fake Drive transport."""
import json
import os
import shutil
import threading
import time
import urllib.parse

import pytest

from register import accounts, app, db, entries, mirror, server
from test_mirror import FakeDrive
from tools.make_big_clinic import PAPERS, PATIENTS, VISITS, data

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(os.environ.get("RUN_CLINIC_PERF") != "1", reason="dedicated clinic-size CI job"),
]


@pytest.mark.directive("Annex 2.6")
def test_clinic_scale_budgets(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    timings = {}
    path = data(tmp_path / "register.db")
    con = db.connect(path)
    try:
        for table, count in (("patients", PATIENTS), ("encounters", VISITS), ("documents", PAPERS)):
            assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == count
        accounts.bootstrap(con, {"username": "owner", "display_name": "SAMPLE owner", "pin": "483027"})
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=app.browser() or shutil.which("chromium"), args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            started = time.perf_counter()
            httpd = server.start(path, port=0)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                base = f"http://127.0.0.1:{httpd.server_port}/"
                page.goto(base)
                page.get_by_role("heading", name="Sign in to Aangan").wait_for()
                timings["Opening the app"] = time.perf_counter() - started
                page.get_by_label("Username", exact=True).fill("owner")
                page.get_by_label("PIN", exact=True).fill("483027")
                page.get_by_role("button", name="Sign in", exact=True).click()
                page.locator("#q").wait_for()

                def measure(name, action):
                    started = time.perf_counter()
                    result = action()
                    timings[name] = time.perf_counter() - started
                    return result

                def get(path):
                    return page.evaluate("async url => (await fetch(url)).json()", path)

                results = measure("Search", lambda: get("/api/search?q=SAMPLE+Person+20000"))
                assert results[0]["name"] == "SAMPLE Person 20000"

                def open_page(anchor, selector):
                    page.goto(base + anchor)
                    page.locator(selector).wait_for()

                measure("Patient page", lambda: open_page("#p/20000", "#main .p-name"))
                assert "SAMPLE Person 20000" in page.locator("#main").inner_text()
                measure("Printed visit page", lambda: open_page("#print/20000/200000", ".vpage"))

                request = {"from": "2024-01-01", "to": "2024-12-31",
                           "where": [{"q": q, "op": "ge", "v": v}
                                     for q, v in (("sbp", 120), ("dbp", 70), ("weight", 60))]}
                result = measure("Report with three conditions", lambda:
                                 get("/api/reports/run?r=" + urllib.parse.quote(json.dumps(request))))
                assert result["matched"] > 0
            finally:
                httpd.shutdown()
                httpd.server_close()
                browser.close()

        drive = FakeDrive()

        def sync():
            return mirror.sync(path, drive, server.patient, lambda c, pid, d: [], mirror.Status(),
                               search_fn=server.search_rows, api_fn=server.read_api_all)

        assert sync()["patients"] == PATIENTS
        saved = entries.save(con, {"form": "follow_up", "patient_key": "app:20000", "date": "2024-11-15",
                                  "entered_by": "SAMPLE operator", "values": {"weight": "80"}})
        assert not saved.get("errors"), saved
        result = measure("Sync after one new visit", sync)
        assert result["patients"] == PATIENTS
    finally:
        con.close()
    limits = {"Search": .3, "Patient page": 1, "Report with three conditions": 3,
              "Printed visit page": 1, "Sync after one new visit": 120, "Opening the app": 10}
    for name, value in timings.items():
        print(f"{name}: {value:.3f} s (budget {limits[name]} s)")
    assert {name: value for name, value in timings.items() if value >= limits[name]} == {}
