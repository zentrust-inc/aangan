"""Read one patient workbook (.xls or .xlsx), whatever template version.

Rows are found by their printed label, never by fixed cell positions, so
the four known layouts (labels in column A or B, with or without urine
rows) are handled by the same code. Nothing is written back to the file.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import struct
import zipfile
from dataclasses import dataclass, field

import xlrd
from xlrd import compdoc

# label regex -> (code, unit). First match wins, so specific labels go first.
LAB_LABELS: list[tuple[str, str, str]] = [
    (r"^age\b", "age", "years"),
    (r"^height", "height", "cm"),
    (r"^weight", "weight", "kg"),
    (r"^gender|^sex\b", "sex", ""),
    (r"^waist", "waist", "cm"),
    (r"^systolic", "sbp", "mmHg"),
    (r"^diastolic", "dbp", "mmHg"),
    (r"heart rate|pulse", "pulse", "/min"),
    (r"^insulin", "insulin", "µIU/mL"),
    (r"^glucose|blood sugar|^fbs", "glucose", "mg/dL"),
    (r"crp", "hscrp", "mg/L"),
    (r"^tg\b|triglycer", "tg", "mg/dL"),
    (r"^hdl", "hdl", "mg/dL"),
    (r"^ldl", "ldl", "mg/dL"),
    (r"cholesterol", "total_cholesterol", "mg/dL"),
    (r"uric", "uric_acid", "mg/dL"),
    (r"spot creatinine|urine creatinine", "urine_creatinine", "mg/dL"),
    (r"urine protein", "urine_protein", "mg/dL"),
    (r"creatinine", "creatinine", "mg/dL"),
    (r"sgpt|^alt\b", "alt", "U/L"),
    (r"sgot|^ast\b", "ast", "U/L"),
    (r"hba1c|a1c", "hba1c", "%"),
    (r"ggt", "ggt", "U/L"),
    (r"ft3", "ft3", "pg/mL"),
    (r"ft4", "ft4", "ng/dL"),
    (r"tsh", "tsh", "mIU/L"),
]

# header label (lower, without trailing colon) -> field name
HEADER_LABELS = {
    "name": "name",
    "mobile": "mobile",
    "contact no.": "contact",
    "contact no": "contact",
    "date of birth": "dob",
    "profession": "profession",
    "home address": "address",
    "address": "address",
    "e-mail": "email",
    "email": "email",
    "facebook": "facebook",
    "family diabetics": "family_history",
    "family history": "family_history",
    "accompanied by": "accompanied_by",
    "referred by": "referred_by",
    "duration of t2d": "t2d_duration_at_first_visit",
}

SECTION_WORDS = {"description", "vitals & lab reports", "criteria for health restoration",
                 "anthropometric and biochemical measurements", "ideal", "date"}


@dataclass
class Visit:
    date: dt.date
    values: dict[str, tuple[float | str, str]] = field(default_factory=dict)  # code -> (value, unit)


@dataclass
class Workbook:
    path: str
    layout: str = "unknown"
    header: dict[str, str] = field(default_factory=dict)
    visits: list[Visit] = field(default_factory=list)
    history: str = ""
    other_text: list[str] = field(default_factory=list)
    all_text: list[str] = field(default_factory=list)  # every text cell on every sheet
    unknown_labels: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# A small grid abstraction so .xls and .xlsx share the parsing code.

class Grid:
    def __init__(self, cells: dict[tuple[int, int], object], nrows: int, ncols: int):
        self.cells, self.nrows, self.ncols = cells, nrows, ncols

    def get(self, r: int, c: int):
        return self.cells.get((r, c))

    def text(self, r: int, c: int) -> str:
        v = self.get(r, c)
        if v is None or isinstance(v, (dt.date, dt.datetime)):
            return ""
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return re.sub(r"\s+", " ", str(v)).strip()


def _formula_text_cells_xls(path: str) -> set[tuple[int, int, int]]:
    """(sheet, row, col) of every formula whose result is text (BIFF8 FORMULA records).

    These are the template's generated messages ("you are considered ..."), which
    are not something anyone wrote about the patient, so they are not indexed.
    """
    with open(path, "rb") as f:
        cd = compdoc.CompDoc(f.read())
    data = cd.get_named_stream("Workbook") or cd.get_named_stream("Book") or b""
    out: set[tuple[int, int, int]] = set()
    i, n, sheet = 0, len(data), -1
    while i + 4 <= n:
        rtype, rlen = struct.unpack_from("<HH", data, i)
        body = data[i + 4:i + 4 + rlen]
        if rtype == 0x0809 and rlen >= 4 and struct.unpack_from("<H", body, 2)[0] == 0x0010:
            sheet += 1
        elif rtype == 0x0006 and rlen >= 14 and sheet >= 0:
            row, col = struct.unpack_from("<HH", body, 0)
            res = body[6:14]
            if res[6:8] == b"\xff\xff" and res[0] == 0:
                out.add((sheet, row, col))
        i += 4 + rlen
    return out


def _formula_cells_xlsx(path: str) -> set[tuple[int, int, int]]:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=False)
    out = set()
    for si, ws in enumerate(wb.worksheets):
        for r, row in enumerate(ws.iter_rows(values_only=True)):
            for c, v in enumerate(row):
                if isinstance(v, str) and v.startswith("="):
                    out.add((si, r, c))
    wb.close()
    return out


def _grid_xls(book: xlrd.Book, skip: set = frozenset()) -> Grid:
    sh = book.sheet_by_index(0)
    cells: dict[tuple[int, int], object] = {}
    for r in range(sh.nrows):
        for c in range(sh.ncols):
            t = sh.cell_type(r, c)
            if t in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
                continue
            v = sh.cell_value(r, c)
            if t == xlrd.XL_CELL_DATE:
                try:
                    v = xlrd.xldate_as_datetime(v, book.datemode).date()
                except Exception:
                    continue
            elif isinstance(v, str) and (not v.strip() or (0, r, c) in skip):
                continue
            cells[(r, c)] = v
    return Grid(cells, sh.nrows, sh.ncols)


def _grid_xlsx(path: str, skip: set = frozenset()) -> Grid:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    cells: dict[tuple[int, int], object] = {}
    nrows = ncols = 0
    for r, row in enumerate(ws.iter_rows(values_only=True)):
        for c, v in enumerate(row):
            if v is None or (isinstance(v, str) and (not v.strip() or (0, r, c) in skip)):
                continue
            if isinstance(v, dt.datetime):
                v = v.date()
            cells[(r, c)] = v
            nrows, ncols = max(nrows, r + 1), max(ncols, c + 1)
    wb.close()
    return Grid(cells, nrows, ncols)


def _uniq(items):
    seen, out = set(), []
    for t in items:
        t = re.sub(r"\s+", " ", str(t)).strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _all_text_xls(book: xlrd.Book, skip: set = frozenset()) -> list[str]:
    texts = []
    for i in range(book.nsheets):
        sh = book.sheet_by_index(i)
        for r in range(sh.nrows):
            for c in range(sh.ncols):
                v = sh.cell_value(r, c)
                if isinstance(v, str) and v.strip() and (i, r, c) not in skip:
                    texts.append(v)
    return _uniq(texts)


def _all_text_xlsx(path: str, skip: set = frozenset()) -> list[str]:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    texts = []
    for si, ws in enumerate(wb.worksheets):
        for r, row in enumerate(ws.iter_rows(values_only=True)):
            texts.extend(v for c, v in enumerate(row)
                         if isinstance(v, str) and v.strip() and (si, r, c) not in skip)
    wb.close()
    return _uniq(texts)


# --------------------------------------------------------------------------
# Text boxes and comments

def _txo_texts(data: bytes) -> list[str]:
    """Text of every text box (TXO record + CONTINUE) in a BIFF8 stream."""
    out: list[str] = []
    i, n = 0, len(data)
    while i + 4 <= n:
        rtype, rlen = struct.unpack_from("<HH", data, i)
        body = data[i + 4:i + 4 + rlen]
        nxt = i + 4 + rlen
        if rtype == 0x01B6 and rlen >= 12:
            cch = struct.unpack_from("<H", body, 10)[0]
            text, j = "", nxt
            while len(text) < cch and j + 4 <= n:
                t2, l2 = struct.unpack_from("<HH", data, j)
                if t2 != 0x003C or l2 < 1:
                    break
                b2 = data[j + 5:j + 4 + l2]
                text += b2.decode("utf-16-le", "replace") if data[j + 4] & 1 else b2.decode("cp1252", "replace")
                j += 4 + l2
            out.append(text[:cch])
        i = nxt
    return out


def _textboxes_xls(path: str) -> list[str]:
    with open(path, "rb") as f:
        raw = f.read()
    cd = compdoc.CompDoc(raw)
    data = cd.get_named_stream("Workbook") or cd.get_named_stream("Book")
    return [t for t in _txo_texts(data or b"") if t.strip()]


def _textboxes_xlsx(path: str) -> list[str]:
    out: list[str] = []
    with zipfile.ZipFile(path) as z:
        for name in sorted(z.namelist()):
            if not re.match(r"xl/drawings/drawing\d+\.xml$", name):
                continue
            xml = z.read(name).decode("utf-8", "replace")
            for shape in re.findall(r"<xdr:sp\b.*?</xdr:sp>", xml, re.S):
                paras = re.findall(r"<a:p>(.*?)</a:p>", shape, re.S)
                lines = ["".join(re.findall(r"<a:t>(.*?)</a:t>", p, re.S)) for p in paras]
                text = "\n".join(lines).strip()
                if text:
                    out.append(html.unescape(text))
        for name in sorted(z.namelist()):
            if re.match(r"xl/comments.*\.xml$", name):
                xml = z.read(name).decode("utf-8", "replace")
                for body in re.findall(r"<comment\b.*?</comment>", xml, re.S):
                    text = "".join(re.findall(r"<t[^>]*>(.*?)</t>", body, re.S)).strip()
                    if text:
                        out.append(html.unescape(text))
    return out


# --------------------------------------------------------------------------

def _num(v):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.fullmatch(r"\s*([<>]?)\s*(\d+(?:\.\d+)?)\s*", v)
        if m:
            return float(m.group(2))
    return None


def _label_code(label: str):
    low = label.lower().strip()
    for rx, code, unit in LAB_LABELS:
        if re.search(rx, low):
            return code, unit
    return None


def _phone(v) -> str:
    if isinstance(v, float):
        v = int(v)
    return re.sub(r"\D", "", str(v or ""))


def _find_label_column(g: Grid) -> int | None:
    for c in (1, 0, 2):
        for r in range(0, min(g.nrows, 12)):
            if g.text(r, c).lower() == "name":
                return c
    return None


def _read_header(g: Grid, wb: Workbook) -> None:
    """Every 'Label:' cell anywhere on the sheet followed by its values."""
    for (r, c), v in sorted(g.cells.items()):
        if not isinstance(v, str):
            continue
        key = re.sub(r"\s+", " ", v).strip().rstrip(":").strip().lower()
        fld = HEADER_LABELS.get(key)
        if not fld or fld in wb.header:
            continue
        vals = []
        for cc in range(c + 1, min(c + 6, g.ncols + 1)):
            cell = g.get(r, cc)
            if cell is None:
                if vals:
                    break
                continue
            if isinstance(cell, str) and cell.strip().rstrip(":").lower() in HEADER_LABELS:
                break
            if isinstance(cell, (dt.date, dt.datetime)):
                vals.append(cell.isoformat())
            elif fld in ("mobile", "contact"):
                vals.append(_phone(cell))
            else:
                vals.append(g.text(r, cc))
        value = " · ".join(x for x in vals if x)
        if fld == "email" and "@" not in value:
            continue
        if value:
            wb.header[fld] = value


def _with_year(d: dt.date, y: int) -> dt.date | None:
    try:
        return d.replace(year=y)
    except ValueError:  # 29 February
        return None


def fix_years(dates: list[dt.date], today: dt.date | None = None) -> list[dt.date]:
    """Visit columns are filled left to right, one per visit. When a date was typed as "23-Sep", Excel adds the
    year it was typed in, which can be wrong. If the dates are not in column order, change as few years as
    possible (then by as little as possible, then later columns rather than earlier) so that every column comes after the one before it, never past
    today. Day and month are kept as typed."""
    if len(dates) < 2 or all(b > a for a, b in zip(dates, dates[1:])):
        return dates
    today = today or dt.date.today()
    # dynamic programme over the candidate years of each column: cost = (years changed, total shift)
    best: dict[dt.date, tuple] = {}
    for y in range(dates[0].year - 3, dates[0].year + 4):
        d = _with_year(dates[0], y)
        if d and d <= today:
            best[d] = ((y != dates[0].year, abs(y - dates[0].year), len(dates) * (y != dates[0].year)), [d])
    for i, orig in enumerate(dates[1:], 1):
        nxt: dict[dt.date, tuple] = {}
        for y in range(orig.year - 3, orig.year + 4):
            d = _with_year(orig, y)
            if not d or d > today:
                continue
            for prev, (cost, path) in best.items():
                if d <= prev:
                    continue
                # on a tie, change a later column: the first column is usually typed on the day itself
                c = (cost[0] + (y != orig.year), cost[1] + abs(y - orig.year), cost[2] + (len(dates) - i) * (y != orig.year))
                if d not in nxt or c < nxt[d][0]:
                    nxt[d] = (c, path + [d])
        if not nxt:
            return dates  # cannot be put in order: keep what was typed
        best = nxt
    return min(best.values(), key=lambda t: t[0])[1]


def _read_visits(g: Grid, lc: int, wb: Workbook) -> None:
    desc_row = next((r for r in range(0, min(g.nrows, 40)) if g.text(r, lc).lower() == "description"), None)
    if desc_row is None:
        wb.problems.append("no Description row")
        return
    cols: list[tuple[int, dt.date]] = []
    for c in range(lc + 1, g.ncols):
        v = g.get(desc_row, c)
        if isinstance(v, str) and v.strip().lower() == "description":
            break  # start of the calculated block on the right
        if isinstance(v, dt.date):
            if v.year < 1990:
                wb.problems.append(f"implausible visit date in column {c + 1}")
                continue
            cols.append((c, v))
    fixed = fix_years([d for _c, d in cols])
    if fixed != [d for _c, d in cols]:
        wb.problems.append("visit years put in column order")
    cols = [(c, d) for (c, _old), d in zip(cols, fixed)]
    by_date: dict[dt.date, Visit] = {}
    for c, d in cols:
        by_date.setdefault(d, Visit(d))
    for r in range(desc_row + 1, min(g.nrows, desc_row + 45)):
        label = g.text(r, lc)
        if not label or label.lower() in SECTION_WORDS:
            continue
        hit = _label_code(label)
        if not hit:
            if any(g.get(r, c) is not None for c, _ in cols):
                wb.unknown_labels.append(label[:60])
            continue
        code, unit = hit
        for c, d in cols:
            v = g.get(r, c)
            if v is None:
                continue
            if code == "sex":
                s = str(v).strip().upper()[:1]
                if s in ("M", "F"):
                    by_date[d].values[code] = (s, "")
                continue
            n = _num(v)
            if n is not None:
                by_date[d].values[code] = (n, unit)
    wb.visits = sorted((v for v in by_date.values() if v.values), key=lambda v: v.date)


KNOWN_HEADINGS = ("vitals & lab reports", "anthropometric")


def read_workbook(path: str) -> Workbook:
    wb = Workbook(path=path)
    low = path.lower()
    if low.endswith(".xls"):
        try:
            book = xlrd.open_workbook(path, on_demand=True)
        except xlrd.biffh.XLRDError as e:
            wb.problems.append(f"unreadable: {e}")
            return wb
        try:
            skip = _formula_text_cells_xls(path)
        except Exception:
            skip = set()
        g = _grid_xls(book, skip)
        wb.all_text = _all_text_xls(book, skip)
        try:
            boxes = _textboxes_xls(path)
        except Exception as e:  # text boxes are optional
            boxes = []
            wb.problems.append(f"text boxes unreadable: {type(e).__name__}")
    else:
        try:
            skip = _formula_cells_xlsx(path)
            g = _grid_xlsx(path, skip)
            wb.all_text = _all_text_xlsx(path, skip)
        except (zipfile.BadZipFile, KeyError, OSError) as e:
            wb.problems.append(f"unreadable: {type(e).__name__}")
            return wb
        try:
            boxes = _textboxes_xlsx(path)
        except Exception as e:
            boxes = []
            wb.problems.append(f"text boxes unreadable: {type(e).__name__}")

    lc = _find_label_column(g)
    if lc is None:
        wb.problems.append("no Name label found")
    else:
        heading = g.text(4, lc).lower()
        # only known template headings are named; anything else could be patient text
        kind = next((k for k in KNOWN_HEADINGS if k in heading), "other")
        wb.layout = f"labels-col-{'AB'[lc] if lc < 2 else 'C'}:{kind}"
        _read_visits(g, lc, wb)
    _read_header(g, wb)

    for t in boxes:
        if t.strip().lower().startswith("history"):
            wb.history = (wb.history + "\n\n" + t).strip() if wb.history else t.strip()
        else:
            wb.other_text.append(t.strip())
    return wb
