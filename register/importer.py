"""Build the register from the patient and lab folders.

The run is read-only on the sources and rebuilds every table except the
PDF text cache, so it is always safe to run again.
"""
from __future__ import annotations

import collections
import hashlib
import datetime as dt
import os
import re
import sqlite3
import time
import warnings
from dataclasses import dataclass, field

from . import db as dbm

# openpyxl warns about print areas and other sheet settings it skips; harmless for reading values
warnings.filterwarnings("ignore", module="openpyxl")
from . import embedded_photos
from . import history_meds
from . import dictionary as dic
from . import lab_reader
from .excel_reader import Workbook, read_workbook
from .textnorm import digits, roman_text, skeleton, skeleton_text, tokens

WORKBOOK_EXT = (".xls", ".xlsx")
PHOTO_EXT = (".jpg", ".jpeg", ".png")
PDF_EXT = (".pdf",)

# search weights per field
WEIGHTS = {
    "name": 10, "phone": 10,
    "address": 5, "referred_by": 5, "accompanied_by": 5,
    "profession": 3, "family_history": 3, "email": 3, "dob": 3,
    "history": 3,
    "lab report": 1, "workbook text": 1,
    "medicine": 4, "medicine in history": 4, "document": 3, "allergy": 4, "diagnosis": 4, "symptom": 3, "visit note": 2, "clinic number": 10,
}
FIELD_LABELS = {
    "name": "Name", "phone": "Phone", "address": "Address", "referred_by": "Referred by",
    "accompanied_by": "Accompanied by", "profession": "Profession", "family_history": "Family history",
    "email": "E-mail", "dob": "Date of birth", "history": "History", "lab report": "Lab report",
    "workbook text": "Workbook", "medicine": "Medicine", "medicine in history": "Medicine (History)", "document": "Document", "allergy": "Allergy", "diagnosis": "Diagnosis", "symptom": "Symptom",
    "visit note": "Visit note", "clinic number": "Clinic number",
}


BOILERPLATE_SHARE = 0.03  # a text in more than 3% of workbooks is template text, not about the patient


@dataclass
class Report:
    started: float = field(default_factory=time.time)
    counts: collections.Counter = field(default_factory=collections.Counter)
    layouts: collections.Counter = field(default_factory=collections.Counter)
    problems: collections.Counter = field(default_factory=collections.Counter)
    unknown_labels: collections.Counter = field(default_factory=collections.Counter)

    def as_text(self) -> str:
        lines = [f"Import finished in {time.time() - self.started:.0f} s"]
        lines += [f"  {k}: {v}" for k, v in sorted(self.counts.items())]
        if self.layouts:
            lines.append("Template layouts:")
            lines += [f"  {v:5d}  {k}" for k, v in self.layouts.most_common()]
        if self.problems:
            lines.append("Problems (files):")
            lines += [f"  {v:5d}  {k}" for k, v in self.problems.most_common()]
        if self.unknown_labels:
            lines.append("Unrecognised lab-row labels (kept as text, not as values):")
            lines += [f"  {v:5d}  {k}" for k, v in self.unknown_labels.most_common(30)]
        return "\n".join(lines)


def _walk(folder: str, exts: tuple[str, ...]) -> list[str]:
    out = []
    if not folder or not os.path.isdir(folder):
        return out
    for dp, _dn, fn in os.walk(folder):
        for f in fn:
            if f.lower().endswith(exts) and not f.startswith("~$"):
                out.append(os.path.join(dp, f))
    return sorted(out)


def _name_key(name: str) -> str:
    return skeleton_text(name)


def _patient_key(wb: Workbook) -> tuple[str, str]:
    name = wb.header.get("name", "")
    phone = digits(wb.header.get("mobile", "") or wb.header.get("contact", ""))
    return _name_key(name), phone[-7:] if len(phone) >= 7 else ""


def _file_name_tokens(path: str) -> tuple[str, str]:
    stem = os.path.splitext(os.path.basename(path))[0]
    words = [t for t in tokens(stem) if not t.isdigit()]
    nums = "".join(t for t in tokens(stem) if t.isdigit())
    return " ".join(skeleton(w) for w in words if skeleton(w)), nums


DATE_RX = [
    (re.compile(r"\b(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})\b"), ("y", "m", "d")),
    (re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](20\d\d)\b"), ("d", "m", "y")),
    (re.compile(r"\b(\d{1,2})[-/ ]([A-Za-z]{3})[a-z]*[-/ ,]+(20\d\d)\b"), ("d", "b", "y")),
]


def _first_date(text: str) -> str | None:
    for rx, order in DATE_RX:
        for m in rx.finditer(text[:3000]):
            parts = dict(zip(order, m.groups()))
            try:
                if "b" in parts:
                    month = dt.datetime.strptime(parts["b"][:3].title(), "%b").month
                else:
                    month = int(parts["m"])
                d = dt.date(int(parts["y"]), month, int(parts["d"]))
                if 2000 <= d.year <= dt.date.today().year + 1:
                    return d.isoformat()
            except ValueError:
                continue
    return None


def _pdf_text(con: sqlite3.Connection, path: str) -> str:
    st = os.stat(path)
    row = con.execute("SELECT mtime, size, text FROM pdf_cache WHERE path=?", (path,)).fetchone()
    if row and row["mtime"] == st.st_mtime and row["size"] == st.st_size:
        return row["text"]
    text = ""
    try:
        import logging

        from pypdf import PdfReader

        logging.getLogger("pypdf").setLevel(logging.ERROR)  # hide harmless font warnings

        reader = PdfReader(path)
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:12])
    except Exception:
        text = ""
    con.execute("INSERT OR REPLACE INTO pdf_cache(path, mtime, size, text) VALUES (?,?,?,?)",
                (path, st.st_mtime, st.st_size, text))
    return text


def _lab_values(con: sqlite3.Connection, rep: Report, pid: int, date: str, path: str, text: str) -> None:
    """Put the values printed in a lab PDF into the table. A value already in Excel (same test, within
    3 days) wins and is only compared; the PDF value fills the gaps."""
    vals = lab_reader.read(text)
    if not vals:
        return
    d0 = dt.date.fromisoformat(date)
    lo, hi = (d0 - dt.timedelta(days=3)).isoformat(), (d0 + dt.timedelta(days=3)).isoformat()
    sid = None
    for code, v in vals.items():
        have = con.execute("SELECT o.value_num, s.kind FROM observations o LEFT JOIN sources s ON s.id=o.source_id "
                           "WHERE o.patient_id=? AND o.code=? AND o.date BETWEEN ? AND ? AND o.value_num IS NOT NULL",
                           (pid, code, lo, hi)).fetchall()
        excel = [r["value_num"] for r in have if r["kind"] == "workbook"]
        if excel:
            e, p = excel[0], v["value"]
            if abs(p - e) <= max(0.051, 0.011 * abs(e)):
                rep.counts["lab PDF values: same as Excel"] += 1
            else:
                rep.counts["lab PDF values: differ from Excel (Excel kept)"] += 1
                if not 0.9 <= (p / e if e else 0) <= 1.1:
                    con.execute("INSERT INTO review(kind, detail, patient_ids) VALUES (?,?,?)",
                                ("lab PDF and Excel differ", f"{code} around {date}: PDF {p:g}, Excel {e:g} (Excel kept)",
                                 str(pid)))
            continue
        if have:  # another PDF of the same days already gave it
            continue
        if sid is None:
            sid = con.execute("INSERT INTO sources(patient_id, kind, path, layout, problems) VALUES (?,?,?,?,?)",
                              (pid, "lab pdf", path, "B" if lab_reader.is_layout_b(text) else "A", "")).lastrowid
        con.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?)", (pid, date, code, v["value"], None, v["unit"], sid))
        rep.counts["lab PDF values added to the table"] += 1


def run(db_path: str, patients_dir: str, labs_dir: str | None = None,
        progress=print) -> Report:
    rep = Report()
    con = dbm.connect(db_path)
    dbm.clear_for_rebuild(con)

    # ---- 1. read every workbook ------------------------------------------
    books: list[Workbook] = []
    files = _walk(patients_dir, WORKBOOK_EXT)
    for i, path in enumerate(files, 1):
        wb = read_workbook(path)
        books.append(wb)
        rep.layouts[wb.layout] += 1
        for p in wb.problems:
            rep.problems[re.sub(r"\d+", "#", p)] += 1
        for lab in wb.unknown_labels:
            rep.unknown_labels[lab] += 1
        if i % 200 == 0:
            progress(f"  read {i}/{len(files)} workbooks")
    rep.counts["workbooks found"] = len(files)

    text_freq = collections.Counter()
    for wb in books:
        text_freq.update(set(wb.all_text) | set(wb.other_text))
    boiler_min = max(3, int(len(books) * BOILERPLATE_SHARE))
    boilerplate = {t for t, n in text_freq.items() if n >= boiler_min}

    # ---- 2. group into patients -----------------------------------------
    groups: dict[str, list[Workbook]] = collections.OrderedDict()
    for wb in books:
        if not wb.header.get("name"):
            rep.counts["workbooks without a name (skipped)"] += 1
            continue
        nk, ph = _patient_key(wb)
        key = f"{nk}|{ph}" if ph else f"{nk}|nophone|{wb.path}"
        groups.setdefault(key, []).append(wb)

    by_name: dict[str, list[int]] = collections.defaultdict(list)
    pid_by_key: dict[str, int] = {}
    patient_names: dict[int, str] = {}
    patient_files: dict[int, list[str]] = {}
    rows_search = []

    for key, wbs in groups.items():
        header: dict[str, str] = {}
        for wb in wbs:
            for k, v in wb.header.items():
                header.setdefault(k, v)
        phones = sorted({digits(w.header.get(k, "")) for w in wbs for k in ("mobile", "contact")} - {""})
        histories = []
        for wb in wbs:
            if wb.history and wb.history not in histories:
                histories.append(wb.history)
        history = "\n\n".join(histories)
        visits: dict[str, dict] = {}
        conflicts = 0
        for wb in wbs:
            for v in wb.visits:
                d = v.date.isoformat()
                slot = visits.setdefault(d, {})
                for code, val in v.values.items():
                    if code in slot and slot[code] != val:
                        conflicts += 1
                        continue
                    slot.setdefault(code, val)
        dates = sorted(visits)
        sex = next((visits[d]["sex"][0] for d in reversed(dates) if "sex" in visits[d]), None)
        cur = con.execute(
            """INSERT INTO patients(key, name, mobile, phones, dob, sex, address, profession, family_history,
                   accompanied_by, referred_by, email, t2d_duration_at_first_visit, history,
                   first_visit, last_visit, n_visits)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (key, header.get("name"), header.get("mobile") or header.get("contact"), ", ".join(phones),
             header.get("dob"), sex, header.get("address"), header.get("profession"),
             header.get("family_history"), header.get("accompanied_by"), header.get("referred_by"),
             header.get("email"), header.get("t2d_duration_at_first_visit"), history,
             dates[0] if dates else None, dates[-1] if dates else None, len(dates)))
        pid = cur.lastrowid
        pid_by_key[key] = pid
        patient_names[pid] = header.get("name", "")
        patient_files[pid] = [wb.path for wb in wbs]
        by_name[_name_key(header.get("name", ""))].append(pid)
        if len(wbs) > 1:
            rep.counts["patients merged from several files"] += 1
        if conflicts:
            con.execute("INSERT INTO review(kind, detail, patient_ids) VALUES (?,?,?)",
                        ("conflicting values", f"{conflicts} lab values differ between merged files; first file kept",
                         str(pid)))
        for wb in wbs:
            sid = con.execute("INSERT INTO sources(patient_id, kind, path, layout, problems) VALUES (?,?,?,?,?)",
                              (pid, "workbook", wb.path, wb.layout, "; ".join(wb.problems))).lastrowid
            for v in wb.visits:
                for code, (val, unit) in v.values.items():
                    if isinstance(val, str):
                        con.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?)",
                                    (pid, v.date.isoformat(), code, None, val, unit, sid))
                    else:
                        con.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?)",
                                    (pid, v.date.isoformat(), code, val, None, unit, sid))
        rep.counts["visits"] += len(dates)

        # search rows
        def add(fld: str, text: str):
            if text and text.strip():
                rows_search.append((pid, fld, text.strip(), WEIGHTS[fld], roman_text(text), skeleton_text(text)))

        add("name", header.get("name", ""))
        for ph in phones:
            add("phone", ph)
        for fld in ("address", "referred_by", "accompanied_by", "profession", "family_history", "email", "dob"):
            add(fld, header.get(fld, ""))
        for line in history.splitlines():
            add("history", line)
        hm = history_meds.parse(history, _first_date, dates[0] if dates else None)
        clinic_names = dic.medicine_lookup()
        con.executemany("INSERT INTO history_meds VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        [(pid, h["line_no"], h["date"], h["date_basis"], h["written"], h["generic"], h["class"], h["intent"],
                          h["atc"], h["dose"], h["kind"], h["line"]) for h in hm])
        rep.counts["medicine mentions in History"] += len(hm)
        rep.counts["History lines saying no medications"] += sum(1 for h in hm if h["kind"].startswith("stopped ") and not h["generic"])
        rep.counts["History medicine names found only in the DDA list"] += sum(1 for h in hm if h["generic"] and h["written"].lower() not in clinic_names)
        rep.counts["History medicine names on neither list"] += sum(1 for h in hm if h["intent"] == "name not found")
        for line_no in dict.fromkeys(h["line_no"] for h in hm):  # one search row per line, with every generic and class
            hs = [h for h in hm if h["line_no"] == line_no]
            extra = " ".join(f"{h['generic']} {h['class']}" for h in hs)
            line = hs[0]["line"]
            rows_search.append((pid, "medicine in history", line, WEIGHTS["medicine"], roman_text(line + " " + extra),
                                skeleton_text(line + " " + extra)))
        extra = []
        for wb in wbs:
            for t in wb.all_text + wb.other_text:
                if t not in boilerplate and t not in extra and t != header.get("name"):
                    extra.append(t)
        for t in extra:
            add("workbook text", t)

    rep.counts["patients"] = len(pid_by_key)

    # possible duplicates: same sounding name, different (or no) phone
    for nk, pids in by_name.items():
        if len(pids) > 1 and nk:
            con.execute("INSERT INTO review(kind, detail, patient_ids) VALUES (?,?,?)",
                        ("possible same person", "same name, different or missing phone — kept separate",
                         ",".join(map(str, pids))))
            rep.counts["review: possible same person (groups)"] += 1

    # ---- 3. photos ---------------------------------------------------------
    file_index: dict[str, list[int]] = collections.defaultdict(list)  # name skeleton -> patients
    file_nums: dict[int, set[str]] = collections.defaultdict(set)
    for pid, paths in patient_files.items():
        for p in paths:
            sk, nums = _file_name_tokens(p)
            if sk:
                file_index[sk].append(pid)
            if nums:
                file_nums[pid].add(nums)

    def match_by_filename(path: str) -> list[int]:
        sk, nums = _file_name_tokens(path)
        cands = sorted(set(file_index.get(sk, []) or by_name.get(sk, [])))
        if len(cands) > 1 and nums:
            narrowed = [p for p in cands if nums in file_nums[p]]
            if narrowed:
                cands = narrowed
        return cands

    # the photo pasted into the patient's own workbook comes first; a picture found in the workbooks of three
    # or more patients is part of the template (a logo), not a photo
    found: dict[int, list[tuple[str, str, str]]] = {}
    users: dict[str, set[int]] = collections.defaultdict(set)
    for pid, paths in patient_files.items():
        for p in paths:
            for img, _ext in embedded_photos.images(p):
                sha = hashlib.sha1(img).hexdigest()
                found.setdefault(pid, []).append((p, sha, _ext))
                users[sha].add(pid)
    for pid, imgs in found.items():
        own = next((x for x in imgs if len(users[x[1]]) < 3), None)
        if own:
            con.execute("INSERT INTO photos(patient_id, path) VALUES (?,?)", (pid, f"{own[0]}#{own[1]}"))
            rep.counts["photos found inside workbooks"] += 1

    for path in _walk(patients_dir, PHOTO_EXT):
        cands = match_by_filename(path)
        if len(cands) == 1:
            con.execute("INSERT INTO photos(patient_id, path) VALUES (?,?)", (cands[0], path))
            rep.counts["photos linked"] += 1
        else:
            con.execute("INSERT INTO review(kind, detail, patient_ids) VALUES (?,?,?)",
                        ("photo not linked", os.path.basename(path), ",".join(map(str, cands))))
            rep.counts["photos not linked (review)"] += 1

    # ---- 4. lab PDFs ---------------------------------------------------------
    roman_names: dict[str, list[int]] = collections.defaultdict(list)
    for pid, name in patient_names.items():
        rn = " ".join(tokens(roman_text(name)))
        if rn:
            roman_names[rn].append(pid)
    max_words = max((len(k.split()) for k in roman_names), default=0)

    pdfs = _walk(labs_dir, PDF_EXT) + _walk(patients_dir, PDF_EXT)
    for i, path in enumerate(pdfs, 1):
        text = _pdf_text(con, path)
        cands = match_by_filename(path)
        how = "file name"
        if len(cands) != 1 and text:
            head = " ".join(tokens(roman_text(text[:1500])))
            words = head.split()
            exact, fuzzy = set(), set()
            for n in range(2, max_words + 1):
                for j in range(len(words) - n + 1):
                    gram = " ".join(words[j:j + n])
                    exact.update(roman_names.get(gram, []))
                    fuzzy.update(by_name.get(" ".join(skeleton(w) for w in words[j:j + n]), []))
            pool = exact or fuzzy
            if cands:
                pool = pool & set(cands) or pool
            cands, how = sorted(pool), "name in report"
        date = (lab_reader.sample_date(text) or _first_date(text)) if text else None
        if len(cands) == 1:
            did = con.execute("INSERT INTO docs(patient_id, path, date, kind) VALUES (?,?,?,?)",
                              (cands[0], path, date, "lab report")).lastrowid
            rep.counts[f"lab PDFs linked by {how}"] += 1
            if date:
                _lab_values(con, rep, cands[0], date, path, text)
            for line in text.splitlines():
                if line.strip():
                    rows_search.append((cands[0], "lab report", line.strip(), WEIGHTS["lab report"],
                                        roman_text(line), skeleton_text(line)))
        else:
            con.execute("INSERT INTO review(kind, detail, patient_ids) VALUES (?,?,?)",
                        ("lab PDF not linked", os.path.basename(path), ",".join(map(str, cands))))
            rep.counts["lab PDFs not linked (review)"] += 1
        if not text.strip():
            rep.counts["lab PDFs without text"] += 1
        if i % 200 == 0:
            progress(f"  read {i}/{len(pdfs)} lab PDFs")
            con.commit()

    con.executemany("INSERT INTO search(patient_id, field, display, weight, raw, skel) VALUES (?,?,?,?,?,?)",
                    rows_search)
    from . import entries

    for k, v in entries.materialize_all(con).items():
        rep.counts[k] += v
    con.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('imported_at', ?)", (dt.datetime.now().isoformat(timespec="seconds"),))
    con.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('report', ?)", (rep.as_text(),))
    con.commit()
    con.close()
    return rep
