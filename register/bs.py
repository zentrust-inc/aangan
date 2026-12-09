"""Bikram Sambat <-> AD dates. Month lengths from nepali-datetime (MIT licence)."""
from __future__ import annotations

import csv
import datetime as dt
import functools
import os

REF_AD = dt.date(1918, 4, 13)  # = BS 1975-01-01
FIRST_BS_YEAR = 1975
MONTHS_NE = ["बैशाख", "जेठ", "असार", "साउन", "भदौ", "असोज", "कात्तिक", "मंसिर", "पुस", "माघ", "फागुन", "चैत"]


@functools.lru_cache(maxsize=1)
def _table() -> list[list[int]]:
    with open(os.path.join(os.path.dirname(__file__), "dictionary", "calendar_bs.csv")) as f:
        rows = list(csv.reader(f))[1:]
    return [[int(x) for x in r[1:13]] for r in rows]


def to_bs(d: dt.date) -> tuple[int, int, int]:
    days = (d - REF_AD).days
    if days < 0:
        raise ValueError("date before BS 1975")
    for yi, months in enumerate(_table()):
        if days < sum(months):
            for mi, n in enumerate(months):
                if days < n:
                    return FIRST_BS_YEAR + yi, mi + 1, days + 1
                days -= n
        days -= sum(months)
    raise ValueError("date after BS 2100")


def to_ad(y: int, m: int, d: int) -> dt.date:
    t = _table()
    yi = y - FIRST_BS_YEAR
    if not (0 <= yi < len(t)) or not (1 <= m <= 12) or not (1 <= d <= t[yi][m - 1]):
        raise ValueError("not a valid BS date")
    days = sum(sum(r) for r in t[:yi]) + sum(t[yi][:m - 1]) + d - 1
    return REF_AD + dt.timedelta(days=days)
