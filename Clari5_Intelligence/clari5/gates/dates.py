"""Date parsing and window checks (architecture spec §7, Q4; product spec §3 date rules). PROTECTED.

Kimi copies date text exactly as written. Code parses it here, using the source's locale:
day first for India, MENA, Europe and APAC; month first for US (and the Philippines).
A date that could be read both ways under an unknown locale, a month-only date, or a Hijri
date that code cannot convert is marked uncertain.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from dateutil import parser as du_parser

from clari5.rules import Rules, load_rules

HIJRI_MONTHS = {
    "muharram": 1, "safar": 2,
    "rabi al-awwal": 3, "rabi' al-awwal": 3, "rabi ul awwal": 3, "rabi al-awal": 3, "rabi i": 3,
    "rabi al-thani": 4, "rabi' al-thani": 4, "rabi al-akhir": 4, "rabi ul akhir": 4, "rabi ii": 4,
    "jumada al-ula": 5, "jumada al-awwal": 5, "jumada i": 5,
    "jumada al-akhirah": 6, "jumada al-thani": 6, "jumada ii": 6,
    "rajab": 7, "sha'ban": 8, "shaban": 8, "ramadan": 9, "shawwal": 10,
    "dhu al-qadah": 11, "dhu al-qi'dah": 11, "dhul qadah": 11,
    "dhu al-hijjah": 12, "dhul hijjah": 12,
}
_NUMERIC_RE = re.compile(r"^\s*(\d{1,4})\s*([./-])\s*(\d{1,2})\s*\2\s*(\d{1,4})\s*$")
_ISO_RE = re.compile(r"^\s*(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$")
_HIJRI_RE = re.compile(r"(\d{1,2})\s+([A-Za-z' -]+?)\s*,?\s+(\d{4})\s*(?:AH|A\.H\.|H)?\b", re.I)
_HAS_DAY_RE = re.compile(r"\b\d{1,2}(st|nd|rd|th)?\b")


@dataclass(frozen=True)
class ParsedDate:
    original: str
    value: date | None
    uncertain: bool = False
    reason: str = ""


def _ascii_digits(s: str) -> str:
    out = []
    for c in s:
        if c.isdigit() and not c.isascii():
            out.append(str(unicodedata.digit(c)))
        else:
            out.append(c)
    return "".join(out)


def locale_order(locale: str | None, rules: Rules | None = None) -> str:
    """'dmy', 'mdy' or 'unknown'."""
    r = rules or load_rules()
    if locale in r.dates.day_first_regions:
        return "dmy"
    if locale in r.dates.month_first_regions:
        return "mdy"
    return "unknown"


def _fix_year(y: int) -> int:
    if y < 100:
        y += 2000
    if y > 2400:  # Thai Buddhist era
        y -= 543
    return y


def _parse_hijri(text: str) -> ParsedDate | None:
    low = text.lower()
    is_hijri = bool(re.search(r"\b(ah|a\.h\.|hijri)\b", low)) or any(m in low for m in HIJRI_MONTHS)
    if not is_hijri:
        return None
    m = _HIJRI_RE.search(text)
    if m:
        month = HIJRI_MONTHS.get(" ".join(m.group(2).lower().split()))
        if month:
            try:
                from hijridate import Hijri

                g = Hijri(int(m.group(3)), month, int(m.group(1))).to_gregorian()
                return ParsedDate(text, date(g.year, g.month, g.day))
            except Exception as e:  # out of range or invalid
                return ParsedDate(text, None, True, f"hijri date not converted: {e}")
    return ParsedDate(text, None, True, "hijri date not converted")


def parse_date(text: str | None, locale: str | None = None, rules: Rules | None = None) -> ParsedDate:
    if not text or not str(text).strip():
        return ParsedDate(text or "", None, False, "no date")
    original = str(text)
    t = _ascii_digits(unicodedata.normalize("NFKC", original)).strip()

    h = _parse_hijri(t)
    if h is not None:
        return h

    m = _ISO_RE.match(t)
    if m:
        try:
            return ParsedDate(original, date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            return ParsedDate(original, None, True, "invalid date")

    m = _NUMERIC_RE.match(t)
    if m:
        a, b, c = m.group(1), m.group(3), m.group(4)
        if len(a) == 4:  # yyyy/mm/dd
            try:
                return ParsedDate(original, date(int(a), int(b), int(c)))
            except ValueError:
                return ParsedDate(original, None, True, "invalid date")
        x, y, year = int(a), int(b), _fix_year(int(c))
        order = locale_order(locale, rules)
        both_ways = x <= 12 and y <= 12 and x != y
        if x > 12 and y <= 12:
            d, mo, unc = x, y, False
        elif y > 12 and x <= 12:
            d, mo, unc = y, x, False
        elif order == "mdy":
            d, mo, unc = y, x, False
        elif order == "dmy":
            d, mo, unc = x, y, False
        else:
            d, mo, unc = x, y, both_ways
        try:
            return ParsedDate(original, date(year, mo, d), unc, "day and month order unknown" if unc else "")
        except ValueError:
            return ParsedDate(original, None, True, "invalid date")

    # Named-month dates: unambiguous order; a missing day makes it uncertain.
    order = locale_order(locale, rules)
    try:
        default = datetime(1900, 1, 1)
        dt = du_parser.parse(t, dayfirst=(order != "mdy"), default=default, fuzzy=True)
    except (ValueError, OverflowError):
        return ParsedDate(original, None, True, "date not parsed")
    if dt.year == 1900:
        return ParsedDate(original, None, True, "no year")
    year = _fix_year(dt.year)
    value = date(year, dt.month, dt.day)
    if not _HAS_DAY_RE.search(re.sub(r"\b\d{4}\b", "", t)):
        return ParsedDate(original, value, True, "month only")
    return ParsedDate(original, value, False)


# ---- window ---------------------------------------------------------------

IN_WINDOW = "in_window"
EDGE = "edge_of_window"
LATE = "late"
BACKGROUND = "background"
NO_DATE = "no_date"


@dataclass(frozen=True)
class WindowCheck:
    klass: str            # in_window | edge_of_window | late | background | no_date
    anchor: date | None   # the date the class was decided on
    deadline: date | None  # future event date (rule takes effect), if any
    age_days: int | None


def classify(
    event: date | None,
    published: date | None,
    window_start: date,
    window_end: date,
    rules: Rules | None = None,
) -> WindowCheck:
    """Classify an item by calendar day.

    The anchor is the event date. A future event date (a rule taking effect later) is a deadline;
    the item is then placed by its published date. Old news with a new publish date stays old.
    """
    r = rules or load_rules()
    slack = timedelta(days=r.window.slack_days)
    deadline = None
    anchor = event
    if event is not None and event > window_end + slack:
        deadline = event
        anchor = published
    if anchor is None:
        anchor = published if event is None else anchor
    if anchor is None:
        return WindowCheck(NO_DATE, None, deadline, None)
    age = (window_end - anchor).days
    if window_start <= anchor <= window_end:
        return WindowCheck(IN_WINDOW, anchor, deadline, age)
    if window_start - slack <= anchor <= window_end + slack:
        return WindowCheck(EDGE, anchor, deadline, age)
    if anchor > window_end + slack:
        # published in the future: treat as edge so a person looks at it
        return WindowCheck(EDGE, anchor, deadline, age)
    if age <= r.window.late_max_days:
        return WindowCheck(LATE, anchor, deadline, age)
    return WindowCheck(BACKGROUND, anchor, deadline, age)
