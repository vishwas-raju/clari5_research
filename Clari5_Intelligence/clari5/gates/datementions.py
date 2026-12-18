"""Dates written inside a sentence or quote (architecture spec §7, Q4). PROTECTED.

Finds "15/12/2026", "2026-12-15", "31 March 2027", "March 31, 2027", "16 Dec" and "March 2025".
Each mention gives the readings it may have as (year, month, day); year or day may be None.
Numbers inside a date are not numbers for the number gate; the Card date gate checks them instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4, "may": 5,
    "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_M = "|".join(sorted(MONTHS, key=len, reverse=True))
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
PATTERNS = [
    ("dmy", re.compile(rf"(?<![\w.])(\d{{1,4}})([/.\-])(\d{{1,2}})\2(\d{{1,4}})(?![\d])")),
    ("d_mon_y", re.compile(rf"\b{_DAY}\s+({_M})\b\.?,?(?:\s+(\d{{4}})\b)?", re.I)),
    ("mon_d_y", re.compile(rf"\b({_M})\b\.?\s+{_DAY}\b(?:,?\s+(\d{{4}})\b)?", re.I)),
    ("mon_y", re.compile(rf"\b({_M})\b\.?,?\s+(\d{{4}})\b", re.I)),
]

Reading = tuple  # (year | None, month, day | None)


@dataclass(frozen=True)
class DateMention:
    start: int
    end: int
    text: str
    readings: frozenset


def _year(y: str | None) -> int | None:
    if not y:
        return None
    n = int(y)
    return n + 2000 if n < 100 else n


def _valid(y, m, d) -> bool:
    return 1 <= m <= 12 and (d is None or 1 <= d <= 31) and (y is None or 1900 <= y <= 2100)


def date_mentions(text: str) -> list[DateMention]:
    out: list[DateMention] = []
    taken: list[tuple[int, int]] = []
    for kind, rx in PATTERNS:
        for m in rx.finditer(text or ""):
            s, e = m.span()
            if any(s < te and ts < e for ts, te in taken):
                continue
            readings = set()
            if kind == "dmy":
                a, b, c = int(m.group(1)), int(m.group(3)), m.group(4)
                if len(m.group(1)) == 4:  # yyyy-mm-dd
                    readings.add((a, b, int(c)))
                else:
                    y = _year(c)
                    readings.add((y, b, a))  # day first
                    readings.add((y, a, b))  # month first
            elif kind == "d_mon_y":
                readings.add((_year(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))))
            elif kind == "mon_d_y":
                readings.add((_year(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2))))
            else:
                readings.add((_year(m.group(2)), MONTHS[m.group(1).lower()], None))
            readings = {r for r in readings if _valid(*r)}
            if not readings:
                continue
            # "may" and "mar" are also words: need a day or a year next to them
            if m.group(0).strip().lower() in MONTHS:
                continue
            taken.append((s, e))
            out.append(DateMention(s, e, m.group(0), frozenset(readings)))
    return sorted(out, key=lambda d: d.start)


def mask_dates(text: str) -> str:
    """Replace date mentions with spaces (same length), so their digits are not read as numbers."""
    chars = list(text)
    for d in date_mentions(text):
        for i in range(d.start, d.end):
            chars[i] = " "
    return "".join(chars)


def reading_supported(r: Reading, allowed: set) -> bool:
    """A sentence date is supported if a source date agrees on month, and on year and day where the sentence states them."""
    y, m, d = r
    for ay, am, ad in allowed:
        if am != m:
            continue
        if y is not None and ay is not None and y != ay:
            continue
        if d is not None and ad != d:
            continue
        return True
    return False
