"""Local web page. Listens on 127.0.0.1 only, so no other computer can reach it."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import sqlite3
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import datetime as dt
import glob
import hashlib
import shutil

from . import bs
from . import db as dbm
from . import dictionary as dic
from . import documents
from . import criteria
from . import embedded_photos
from . import entries
from . import formdefs
from . import pillars
from . import story
from .search import search

STATIC = os.path.join(os.path.dirname(__file__), "static")

LAB_ORDER = ["weight", "height", "waist", "sbp", "dbp", "pulse", "glucose", "insulin", "hba1c", "tg", "hdl",
             "ldl", "total_cholesterol", "uric_acid", "creatinine", "urine_protein", "urine_creatinine",
             "alt", "ast", "ggt", "hscrp", "ft3", "ft4", "tsh", "glucose_pp", "ldl", "urine_albumin", "haemoglobin",
             "vitamin_d", "vitamin_b12", "spo2", "temperature", "resp_rate",
             "rate_energy", "rate_sleep", "rate_stress", "rate_cheer", "age"]
LAB_NAMES = {
    "weight": "Weight", "height": "Height", "waist": "Waist", "sbp": "Systolic BP", "dbp": "Diastolic BP",
    "pulse": "Pulse", "glucose": "Glucose (fasting)", "insulin": "Insulin", "hba1c": "HbA1c", "tg": "Triglycerides",
    "hdl": "HDL", "ldl": "LDL", "total_cholesterol": "Total cholesterol", "uric_acid": "Uric acid",
    "creatinine": "Creatinine", "urine_protein": "Urine protein", "urine_creatinine": "Spot urine creatinine",
    "alt": "ALT (SGPT)", "ast": "AST (SGOT)", "ggt": "GGT", "hscrp": "hsCRP", "ft3": "FT3", "ft4": "FT4",
    "tsh": "TSH", "age": "Age recorded", "sex": "Sex",
}
for _c in dic.concepts().values():  # everything else is named by the dictionary
    LAB_NAMES.setdefault(_c["id"], _c["name_en"])


def patient(con: sqlite3.Connection, pid: int) -> dict | None:
    p = con.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    if not p:
        return None
    obs = con.execute("SELECT o.date, o.code, o.value_num, o.value_text, o.unit, s.kind, d.id AS doc_id "
                      "FROM observations o LEFT JOIN sources s ON s.id=o.source_id "
                      "LEFT JOIN docs d ON s.kind='lab pdf' AND d.path=s.path AND d.patient_id=o.patient_id "
                      "WHERE o.patient_id=? ORDER BY o.date, s.kind='lab pdf'", (pid,)).fetchall()
    dates = sorted({o["date"] for o in obs})
    table: dict[str, dict] = {}
    for o in obs:
        if o["code"] == "sex":
            continue
        row = table.setdefault(o["code"], {"code": o["code"], "name": LAB_NAMES.get(o["code"]) or dic.concepts().get(o["code"], {}).get("name_en") or o["code"],
                                           "unit": "", "values": {}, "pdf": {}})
        if o["unit"] and (not row["unit"] or o["kind"] != "lab pdf" and row.get("unit_from_pdf")):
            row["unit"], row["unit_from_pdf"] = o["unit"], o["kind"] == "lab pdf"
        if o["date"] in row["values"]:
            continue
        row["values"][o["date"]] = o["value_num"] if o["value_num"] is not None else o["value_text"]
        if o["kind"] == "lab pdf" and o["doc_id"]:
            row["pdf"][o["date"]] = o["doc_id"]
    for row in table.values():
        row.pop("unit_from_pdf", None)
    rows = sorted(table.values(), key=lambda r: (LAB_ORDER.index(r["code"]) if r["code"] in LAB_ORDER else 99, r["name"]))
    photos = [r["id"] for r in con.execute("SELECT id FROM photos WHERE patient_id=? ORDER BY id", (pid,))]
    docs = [dict(id=r["id"], date=r["date"], name=os.path.basename(r["path"]))
            for r in con.execute("SELECT id, date, path FROM docs WHERE patient_id=? ORDER BY date DESC", (pid,))]
    sources = [dict(name=os.path.basename(r["path"]), layout=r["layout"], problems=r["problems"])
               for r in con.execute("SELECT path, layout, problems FROM sources WHERE patient_id=? AND kind!='lab pdf'", (pid,))]
    review = [dict(r) for r in con.execute(
        "SELECT kind, detail, patient_ids FROM review WHERE ','||patient_ids||',' LIKE ?", (f"%,{pid},%",))]
    reg = con.execute("SELECT clinic_id, origin FROM registry WHERE key=?", (p["key"],)).fetchone()
    meds = entries.medicine_timeline(con, p["key"], pid)
    return {"patient": dict(p), "dates": dates, "labs": rows, "criteria": criteria.table(rows, dates, p["sex"]), "photos": photos, "docs": docs,
            "sources": sources, "review": review,
            "clinic_id": reg["clinic_id"] if reg else None, "origin": reg["origin"] if reg else "excel",
            "encounters": [e for e in entries.encounters_for(con, p["key"]) if e["form"] != "story"],
            "changes": entries.history_of_changes(con, p["key"]),
            "medicines": meds,
            "story": story.build(con, p["key"], pid, meds),
            "documents": documents.for_patient(con, p["key"])}


def backup(db_path: str, dirs: list[str], keep: int = 30) -> list[str]:
    """One copy per day, made with SQLite's own backup so it is consistent; keep the last `keep`."""
    made = []
    day = dt.date.today().isoformat()
    for d in dirs:
        try:
            os.makedirs(d, exist_ok=True)
            target = os.path.join(d, f"register-{day}.db")
            if not os.path.exists(target):
                src = sqlite3.connect(db_path)
                dst = sqlite3.connect(target)
                with dst:
                    src.backup(dst)
                dst.close()
                src.close()
                made.append(target)
            for old in sorted(glob.glob(os.path.join(d, "register-*.db")))[:-keep]:
                os.remove(old)
            src_docs = os.path.join(os.path.dirname(os.path.abspath(db_path)), "documents")
            if os.path.isdir(src_docs) and os.path.abspath(d) != os.path.abspath(src_docs):
                for root, _, files in os.walk(src_docs):  # papers are never changed, so copying new ones is enough
                    for fn in files:
                        if fn.endswith(".part"):
                            continue
                        dst_dir = os.path.join(d, "documents", os.path.relpath(root, src_docs))
                        if not os.path.exists(os.path.join(dst_dir, fn)):
                            os.makedirs(dst_dir, exist_ok=True)
                            shutil.copy2(os.path.join(root, fn), os.path.join(dst_dir, fn))
        except OSError as e:  # a missing USB stick must not stop the app
            print(f"Backup to {d} skipped: {e}")
    return made


def make_handler(con: sqlite3.Connection, lock: threading.Lock, docs_dir: str | None = None):
    formdefs.load(con)  # what the superadmin changed in the Forms screen
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console quiet; nothing is logged to disk
            pass

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode(), "application/json; charset=utf-8")

        def _file(self, path: str | None):
            if not path or not os.path.isfile(path):
                return self._send(404, b"not found", "text/plain")
            with open(path, "rb") as f:
                data = f.read()
            self._send(200, data, mimetypes.guess_type(path)[0] or "application/octet-stream")

        def do_GET(self):
            # refuse requests that did not come to the loopback address (DNS-rebinding guard)
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost"):
                return self._send(403, b"forbidden", "text/plain")
            url = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(url.query)
            parts = [p for p in url.path.split("/") if p]
            with lock:
                if not parts:
                    return self._file(os.path.join(STATIC, "index.html"))
                if parts == ["api", "search"]:
                    return self._json(search(con, (qs.get("q") or [""])[0], cat=(qs.get("cat") or [None])[0]))
                if len(parts) == 3 and parts[:2] == ["api", "patient"] and parts[2].isdigit():
                    data = patient(con, int(parts[2]))
                    return self._json(data) if data else self._json({"error": "not found"}, 404)
                if parts == ["api", "status"]:
                    meta = {r["k"]: r["v"] for r in con.execute("SELECT k, v FROM meta")}
                    n = con.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
                    return self._json({"patients": n, **meta})
                if parts == ["api", "four-pillars"]:  # the question bank in use (Forms screen versions, else the file)
                    return self._json(pillars.bank())
                if parts == ["api", "review"]:
                    return self._json([dict(r) for r in con.execute("SELECT kind, detail, patient_ids FROM review")])
                if len(parts) == 2 and parts[0] == "photo" and parts[1].isdigit():
                    r = con.execute("SELECT path FROM photos WHERE id=?", (int(parts[1]),)).fetchone()
                    if r and "#" in r["path"]:  # a photo pasted inside a workbook: cut out of it on request
                        wbp, sha = r["path"].rsplit("#", 1)
                        img = next(((b, e) for b, e in embedded_photos.images(wbp) if hashlib.sha1(b).hexdigest() == sha), None)
                        if not img:
                            return self._send(404, b"not found", "text/plain")
                        return self._send(200, img[0], "image/png" if img[1] == "png" else "image/jpeg")
                    return self._file(r["path"] if r else None)
                if len(parts) == 2 and parts[0] == "doc" and parts[1].isdigit():
                    r = con.execute("SELECT path FROM docs WHERE id=?", (int(parts[1]),)).fetchone()
                    return self._file(r["path"] if r else None)
                if parts == ["api", "drugs"]:
                    return self._json(dic.find_drugs((qs.get("q") or [""])[0]))
                if len(parts) == 3 and parts[:2] == ["api", "form"]:
                    f = dic.form(parts[2])
                    return self._json(f) if f else self._json({"error": "not found"}, 404)
                if parts == ["api", "forms"]:  # the forms in use, for the New patient and New visit buttons
                    return self._json([f for f in formdefs.forms_list() if not f["retired"]])
                if parts == ["api", "concepts"]:  # every question ever asked, so old visits show their names
                    return self._json({k: {x: v for x, v in c.items() if not x.startswith("_")} for k, c in dic.concepts().items()})
                if parts == ["api", "admin", "status"]:
                    return self._json({"has_pin": formdefs.has_pin(con), "signed_in": formdefs.check(self.headers.get("X-Admin-Token"))})
                if parts[:2] == ["api", "admin"]:
                    if not formdefs.check(self.headers.get("X-Admin-Token")):
                        return self._json({"errors": ["superadmin PIN needed"]}, 401)
                    if parts == ["api", "admin", "forms"]:
                        return self._json(formdefs.forms_list())
                    if parts == ["api", "admin", "library"]:
                        return self._json(formdefs.library())
                    if len(parts) == 4 and parts[2] == "form":
                        f = formdefs.form_detail(con, parts[3])
                        return self._json(f) if f else self._json({"errors": ["not found"]}, 404)
                    if parts == ["api", "admin", "bank"]:
                        return self._json({"bank": pillars.bank(), "history": formdefs.history(con, "bank", "four_pillars")})
                    if len(parts) == 5 and parts[2] == "history" and parts[3] in ("section", "concept"):
                        return self._json(formdefs.history(con, parts[3], parts[4]))
                if len(parts) == 2 and parts[0] == "page" and parts[1].isdigit() and docs_dir:
                    r = con.execute("SELECT sha256, mime FROM document_pages WHERE id=?", (int(parts[1]),)).fetchone()
                    return self._file(documents.page_path(docs_dir, r["sha256"], r["mime"]) if r else None)
                if parts == ["api", "document-types"]:
                    return self._json(documents.TYPES)
                if parts == ["api", "favourites"]:
                    return self._json(entries.favourites(con))
                if parts == ["api", "places"]:
                    return self._json(dic.places_tree())
                if parts == ["api", "toles"]:
                    addrs = [r[0] for r in con.execute("SELECT address FROM patients WHERE address IS NOT NULL")]
                    typed = [r[0] for r in con.execute("SELECT value FROM entries WHERE concept='tole' AND voided=0")]
                    return self._json([t for t, _ in dic.tole_suggestions(addrs, typed)][:3000])
                if parts == ["api", "bs-calendar"]:
                    return self._json({"first_year": bs.FIRST_BS_YEAR, "ref_ad": bs.REF_AD.isoformat(),
                                       "months": bs._table(), "names": bs.MONTHS_NE})
            return self._send(404, b"not found", "text/plain")

        def do_POST(self):
            host = (self.headers.get("Host") or "").split(":")[0]
            origin = self.headers.get("Origin") or ""
            # only this page may write: same host, and an Origin header from the loopback address
            if host not in ("127.0.0.1", "localhost") or not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", origin):
                return self._send(403, b"forbidden", "text/plain")
            if (self.headers.get("Content-Type") or "").split(";")[0] != "application/json":
                return self._send(415, b"json only", "text/plain")
            n = int(self.headers.get("Content-Length") or 0)
            is_doc = self.path.split("?")[0] == "/api/document"
            if n > (200_000_000 if is_doc else 1_000_000):
                return self._send(413, b"too large", "text/plain")
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json({"errors": ["bad request"]}, 400)
            parts = [p for p in urllib.parse.urlparse(self.path).path.split("/") if p]
            with lock:
                if parts[:2] == ["api", "admin"]:
                    res = self._admin(parts[2:], body)
                    return self._json(res, 401 if res.get("signin") else 400 if res.get("errors") else 200)
                if parts == ["api", "encounter"]:
                    res = entries.save(con, body)
                elif len(parts) == 3 and parts[:2] == ["api", "encounter"] and parts[2].isdigit():
                    res = entries.save(con, body, encounter_id=int(parts[2]))
                elif len(parts) == 4 and parts[:2] == ["api", "encounter"] and parts[3] == "void" and parts[2].isdigit():
                    res = entries.void_encounter(con, int(parts[2]), body.get("entered_by") or "", body.get("reason") or "")
                elif parts == ["api", "document"] and docs_dir:
                    res = documents.add(con, docs_dir, body)
                    if not res.get("errors"):
                        entries.materialize(con, body["patient_key"])
                        con.commit()
                elif len(parts) == 4 and parts[:2] == ["api", "document"] and parts[3] == "void" and parts[2].isdigit():
                    res = documents.void(con, int(parts[2]), body.get("entered_by") or "", body.get("reason") or "")
                    if not res.get("errors"):
                        entries.materialize(con, res["patient_key"])
                        con.commit()
                else:
                    return self._send(404, b"not found", "text/plain")
            return self._json(res, 400 if res.get("errors") else 200)

        def _admin(self, parts: list[str], body: dict) -> dict:
            """The Forms screen. Everything except setting up and signing in needs the superadmin's token."""
            if parts == ["setup"]:
                return formdefs.setup_pin(con, str(body.get("pin") or ""))
            if parts == ["login"]:
                return formdefs.login(con, str(body.get("pin") or ""))
            token = self.headers.get("X-Admin-Token")
            if parts == ["logout"]:
                formdefs.logout(token)
                return {"ok": True}
            if not formdefs.check(token):
                return {"errors": ["superadmin PIN needed"], "signin": True}
            if parts == ["pin"]:
                return formdefs.change_pin(con, str(body.get("old") or ""), str(body.get("new") or ""))
            if parts == ["forms"]:
                return formdefs.new_form(con, body)
            if len(parts) == 2 and parts[0] == "form":
                return formdefs.save_form(con, parts[1], body)
            if parts == ["section"]:
                return formdefs.new_section(con, body)
            if len(parts) == 2 and parts[0] == "section":
                return formdefs.save_section(con, parts[1], body)
            if parts == ["concept"]:
                return formdefs.new_concept(con, body)
            if len(parts) == 2 and parts[0] == "concept":
                return formdefs.save_concept(con, parts[1], body)
            if parts == ["bank"]:
                return formdefs.save_bank(con, body)
            if parts == ["restore"]:
                return formdefs.restore(con, body)
            return {"errors": ["not found"]}

    return Handler


def serve(db_path: str, port: int = 8765, open_browser: bool = True, drug_index: str | None = None,
          backup_dirs: list[str] | None = None) -> None:
    con = dbm.connect(db_path)
    n = dic.load_drug_index(drug_index)
    print(f"Medicine list: {n} registered products" if n else "Medicine list: only the clinic's own list (drug_index not found)")
    if backup_dirs:
        def daily():
            backup(db_path, backup_dirs)
            t = threading.Timer(3600, daily)
            t.daemon = True
            t.start()
        daily()
    docs_dir = os.path.join(os.path.dirname(os.path.abspath(db_path)), "documents")
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(con, threading.Lock(), docs_dir))
    url = f"http://127.0.0.1:{port}/"
    print(f"Register is running at {url}  (close this window to stop)")
    if open_browser:
        import webbrowser

        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
