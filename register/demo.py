"""The live demo at clinic.abhilekh.org: Aangan's own code, run in the visitor's browser.

The browser runs Python (Pyodide) in a worker; this module makes a small made-up clinic there and answers the
screens' requests with the clinic PC's own request handler (server.make_handler), so the demo is the real program:
the same search, patient page, saving and Forms screen. Nothing leaves the browser.

Every person, number and paper here is invented and every paper is stamped SAMPLE · नमूना.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import secrets
import threading
from email.message import Message

from . import db as dbm
from . import entries
from . import formdefs
from . import documents


def _pbkdf2_hmac(name: str, password: bytes, salt: bytes, rounds: int, dklen: int | None = None) -> bytes:
    inner, outer = hashlib.new(name), hashlib.new(name)
    key = password if len(password) <= inner.block_size else hashlib.new(name, password).digest()
    key = key.ljust(inner.block_size, b"\0")
    inner.update(bytes(x ^ 0x36 for x in key))
    outer.update(bytes(x ^ 0x5C for x in key))

    def prf(msg: bytes) -> bytes:
        i, o = inner.copy(), outer.copy()
        i.update(msg)
        o.update(i.digest())
        return o.digest()
    dklen = dklen or inner.digest_size
    out, block = b"", 1
    while len(out) < dklen:
        u = prf(salt + block.to_bytes(4, "big"))
        acc = int.from_bytes(u, "big")
        for _ in range(rounds - 1):
            u = prf(u)
            acc ^= int.from_bytes(u, "big")
        out += acc.to_bytes(inner.digest_size, "big")
        block += 1
    return out[:dklen]


if not hasattr(hashlib, "pbkdf2_hmac"):  # Pyodide is built without OpenSSL: the same PBKDF2, in Python
    hashlib.pbkdf2_hmac = _pbkdf2_hmac

OWNER_PIN = "123456"   # printed on the demo's sign-in page, so a visitor can open the Forms screen
WHO = "Demo Nurse"

# made-up patients, typed in the way a clinic types them: a first visit, later visits, lab reports
PATIENTS = [
    {"first": ("2024-02-12", {
        "name": "Sita Maharjan", "mobile": "9800000011", "sex": "Female", "dob": "1968-04-20", "address_text": "Kalimati",
        "profession": "Teacher", "referred_by": "Self", "accompanied_by": "son", "family_history": "Mother: sugar",
        "weight": 68, "height": 152, "sbp": 146, "dbp": 92, "pulse": 84,
        "chief_complaint": "Tiredness and thirst", "complaint_duration": "3 months",
        "hpi": "Passing urine often at night. No weight loss.", "allergen": "Sulfa drugs", "allergy_reaction": "Rash",
        "assessment": "SAMPLE note: blood sugar result received.", "plan": "SAMPLE note: reports filed with visit."},
        [{"medicine": "Metformin 500 mg tablet", "dose_morning": "1", "dose_evening": "1", "food_timing": "After food",
          "frequency": "Every day", "medicine_for": "sugar"}]),
     "visits": [("2024-05-14", {"weight": 65.5, "sbp": 138, "dbp": 88, "pulse": 80,
                                "chief_complaint": "Follow-up", "assessment": "SAMPLE note: feeling better."},
                 [{"medicine": "Metformin 500 mg tablet", "dose_morning": "1", "dose_evening": "1",
                   "food_timing": "After food", "frequency": "Every day", "medicine_for": "sugar"},
                  {"medicine": "Amlodipine 5 mg tablet", "dose_morning": "1", "frequency": "Every day",
                   "medicine_for": "BP"}]),
                ("2024-11-20", {"weight": 63, "sbp": 128, "dbp": 82, "pulse": 76,
                                "chief_complaint": "Follow-up", "assessment": "SAMPLE note: walking every day."},
                 None)],
     "labs": [("2024-02-10", {"lab_name": "Sample Lab", "hba1c": 8.4, "glucose": 182, "creatinine": 0.8}),
              ("2024-05-12", {"lab_name": "Sample Lab", "hba1c": 7.5, "glucose": 150}),
              ("2024-11-18", {"lab_name": "Sample Lab", "hba1c": 6.6, "glucose": 118, "creatinine": 0.8})],
     "paper": ("Lab report", "2024-11-18", "HbA1c 6.6 %   Fasting glucose 118 mg/dL")},
    {"first": ("2023-09-03", {
        "name": "Bikram Shrestha", "mobile": "9800000022", "sex": "Male", "dob": "1975-01-09", "address_text": "Gongabu",
        "profession": "Driver", "accompanied_by": "wife", "weight": 82, "height": 170, "sbp": 152, "dbp": 96,
        "chief_complaint": "Headache in the morning", "complaint_duration": "2 weeks",
        "assessment": "SAMPLE note: blood pressure recorded today.", "plan": "SAMPLE note: follow-up visit booked."}, None),
     "visits": [("2023-09-18", {"sbp": 144, "dbp": 90, "chief_complaint": "BP check"},
                 [{"medicine": "Amlodipine 5 mg tablet", "dose_morning": "1", "frequency": "Every day", "medicine_for": "BP"}])],
     "labs": [("2023-09-02", {"lab_name": "Sample Lab", "tsh": 5.2, "creatinine": 1.0, "hba1c": 5.6})],
     "paper": None},
    {"first": ("2025-01-22", {
        "name": "Kamala Tuladhar", "sex": "Female", "dob": "1952-07-15", "address_text": "Bhaktapur",
        "accompanied_by": "daughter", "weight": 54, "sbp": 132, "dbp": 78,
        "chief_complaint": "Knee pain", "complaint_duration": "1 year",
        "assessment": "SAMPLE note: pain on climbing stairs.", "plan": "Exercises shown. Review in 1 month."}, None),
     "visits": [], "labs": [("2025-01-20", {"lab_name": "Sample Lab", "creatinine": 1.4, "haemoglobin": 11.2})],
     "paper": ("Prescription / OPD note", "2025-01-22", "Exercises for the knee, twice a day")},
    {"first": ("2025-06-02", {
        "name": "Ram Bahadur Gurung", "mobile": "9800000044", "sex": "Male", "dob": "1990-11-30", "address_text": "Kirtipur",
        "profession": "Shopkeeper", "weight": 74, "height": 168, "sbp": 122, "dbp": 80, "pulse": 72,
        "chief_complaint": "Routine check", "assessment": "SAMPLE note: no complaints."}, None),
     "visits": [], "labs": [], "paper": None},
]


def _pdf(lines: list[str]) -> bytes:
    """A one-page PDF with a few lines of text and a SAMPLE stamp (pure Python: no PDF library in the browser)."""
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    text = ["BT /F1 30 Tf 0.75 0.1 0.1 rg 380 780 Td (SAMPLE) Tj ET",
            "BT /F1 11 Tf 0.75 0.1 0.1 rg 380 764 Td (made-up paper, not a real patient) Tj ET",
            "BT /F1 18 Tf 0 0 0 rg 60 720 Td (" + esc(lines[0]) + ") Tj ET"]
    y = 690
    for ln in lines[1:]:
        text.append(f"BT /F1 13 Tf 0 0 0 rg 60 {y} Td (" + esc(ln) + ") Tj ET")
        y -= 24
    stream = "\n".join(text).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for o in offs:
        out.write(b"%010d 00000 n \n" % o)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    return out.getvalue()


def seed(db_path: str, docs_dir: str) -> None:
    """Make the made-up clinic at db_path (a new, empty register)."""
    import base64
    con = dbm.connect(db_path)
    for p in PATIENTS:
        date, values, meds = p["first"]
        body = {"form": "first_visit", "date": date, "entered_by": WHO, "values": values}
        if meds:
            body["rows"] = {"medicines": meds}
        res = entries.save(con, body)
        assert not res.get("errors"), res
        key = res["patient_key"]
        for d, vals in p["labs"]:
            r = entries.save(con, {"form": "lab_report", "date": d, "entered_by": WHO, "patient_key": key, "values": vals})
            assert not r.get("errors"), r
        for d, vals, meds in p["visits"]:
            b = {"form": "follow_up", "date": d, "entered_by": "Demo Doctor", "patient_key": key, "values": vals}
            if meds:
                b["rows"] = {"medicines": meds}
            r = entries.save(con, b)
            assert not r.get("errors"), r
        if p["paper"]:
            kind, d, line = p["paper"]
            pdf = _pdf([f"{kind.split(' /')[0]} - Sample Clinic", f"Patient: {values['name']}", f"Date: {d}", line])
            r = documents.add(con, docs_dir, {"patient_key": key, "doc_type": kind, "date_written": d, "note": "SAMPLE · नमूना",
                                               "entered_by": WHO, "pages": [{"name": "sample.pdf", "data": base64.b64encode(pdf).decode()}]})
            assert not r.get("errors"), r
            entries.materialize(con, key)
    con.commit()
    # the owner's PIN, with fewer rounds than on the clinic PC so it opens quickly in the browser (it is printed anyway)
    con.execute("INSERT INTO meta(k, v) VALUES ('admin_pin', ?)", (formdefs._hash(OWNER_PIN, secrets.token_bytes(16), 2000),))
    con.commit()
    con.close()


class Server:
    """The clinic PC's request handler, answering one request at a time without a network socket."""

    def __init__(self, db_path: str, docs_dir: str):
        from . import server
        self.con = dbm.connect(db_path)
        self.Handler = server.make_handler(self.con, threading.Lock(), docs_dir=docs_dir)

    def handle(self, method: str, path: str, body: str = "", headers: dict | None = None) -> dict:
        """-> {status, type, body (bytes)}. As if the request came from the page on the clinic PC itself."""
        raw = body.encode() if isinstance(body, str) else bytes(body or b"")
        h = self.Handler.__new__(self.Handler)
        msg = Message()
        for k, v in (headers or {}).items():
            msg[k] = v
        msg["Host"] = "127.0.0.1:8765"
        if method == "POST":
            msg["Origin"] = "http://127.0.0.1:8765"
            msg["Content-Length"] = str(len(raw))
            if "Content-Type" not in msg:
                msg["Content-Type"] = "application/json"
        h.headers, h.path, h.command = msg, path, method
        h.request_version, h.requestline, h.client_address = "HTTP/1.1", f"{method} {path} HTTP/1.1", ("127.0.0.1", 0)
        h.server = type("S", (), {"server_address": ("127.0.0.1", 8765)})()
        h.rfile, h.wfile = io.BytesIO(raw), io.BytesIO()
        h.close_connection = True
        (h.do_POST if method == "POST" else h.do_GET)()
        head, _, out = h.wfile.getvalue().partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        status = int(lines[0].split()[1])
        ctype = next((ln.split(":", 1)[1].strip() for ln in lines[1:] if ln.lower().startswith("content-type:")), "text/plain")
        return {"status": status, "type": ctype, "body": out}


def open_demo(data_dir: str) -> Server:
    """The demo clinic in data_dir: made the first time, then the visitor's own changes."""
    db_path, docs_dir = os.path.join(data_dir, "register.db"), os.path.join(data_dir, "documents")
    os.makedirs(docs_dir, exist_ok=True)
    if not os.path.exists(db_path):
        seed(db_path, docs_dir)
    from . import dictionary
    if not dictionary._DRUGS:  # the medicine box finds every registered brand, as on a clinic PC
        dictionary.load_drug_index(None)
    return Server(db_path, docs_dir)


if __name__ == "__main__":  # python -m register.demo DIR: make the demo clinic on this PC, to look at it
    import sys
    d = sys.argv[1] if len(sys.argv) > 1 else "demo-data"
    s = open_demo(d)
    print(json.dumps(json.loads(s.handle("GET", "/api/search?q=sita")["body"]), ensure_ascii=False)[:300])
