"""Number parsing (architecture spec §7, Q4). PROTECTED.

Code understands crore, lakh, million, billion, trillion, mn, bn, tn, k, bps, %, and currency
codes and symbols. The original text is always kept and shown. No model retypes a number.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from clari5.gates.datementions import mask_dates

CURRENCY_SYMBOLS = {
    "₹": "INR", "Rs.": "INR", "Rs": "INR", "INR": "INR",
    "$": "USD", "US$": "USD", "USD": "USD",
    "€": "EUR", "EUR": "EUR", "£": "GBP", "GBP": "GBP",
    "S$": "SGD", "SGD": "SGD", "A$": "AUD", "AUD": "AUD",
    "AED": "AED", "SAR": "SAR", "QAR": "QAR", "KWD": "KWD", "BHD": "BHD", "OMR": "OMR",
    "EGP": "EGP", "JOD": "JOD", "MYR": "MYR", "RM": "MYR", "IDR": "IDR", "Rp": "IDR",
    "PHP": "PHP", "₱": "PHP", "VND": "VND", "₫": "VND", "THB": "THB", "฿": "THB",
    "¥": "JPY", "JPY": "JPY", "CNY": "CNY",
}
MULTIPLIERS = {
    "trillion": 1e12, "tn": 1e12, "trn": 1e12,
    "billion": 1e9, "bn": 1e9, "b": 1e9,
    "million": 1e6, "mn": 1e6, "mln": 1e6, "m": 1e6,
    "crore": 1e7, "crores": 1e7, "cr": 1e7,
    "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
    "thousand": 1e3, "k": 1e3,
}
_CUR_ALT = "|".join(sorted((re.escape(k) for k in CURRENCY_SYMBOLS), key=len, reverse=True))
_MUL_ALT = "|".join(sorted(MULTIPLIERS, key=len, reverse=True))
NUMBER_RE = re.compile(
    rf"(?P<cur>(?:{_CUR_ALT}))?\s?"
    rf"(?<![A-Za-z0-9_])(?P<num>\d{{1,3}}(?:,\d{{2,3}})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    rf"(?:\s?(?P<mul>(?:{_MUL_ALT}))\b\.?)?"
    rf"(?:\s?(?P<unit>%|per\s?cent|percent|bps|basis points))?"
    rf"(?:\s?(?P<cur2>(?:{_CUR_ALT}))\b)?",
    re.I,
)


@dataclass(frozen=True)
class ParsedNumber:
    text: str
    value: float
    unit: str = ""        # "%", "bps" or ""
    currency: str = ""    # ISO code or ""

    def key(self) -> tuple:
        return (round(self.value, 6), self.unit, self.currency)


def _clean(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in t)


def _cur_code(raw: str | None) -> str:
    if not raw:
        return ""
    for k, v in CURRENCY_SYMBOLS.items():
        if k.lower() == raw.lower():
            return v
    return ""


def parse_numbers(text: str) -> list[ParsedNumber]:
    """All numbers in a text. Plain years (1900-2100 with no unit or currency) are skipped."""
    # Dates (15/12/2026, 31 March 2027, March 2025) are not numbers: the Card date gate checks them.
    # Without this, "15/12/2026" in a quote would let a made-up "12" or "15" pass the number gate.
    t = mask_dates(_clean(text))
    out: list[ParsedNumber] = []
    for m in NUMBER_RE.finditer(t):
        if m.end() < len(t) and (t[m.end()].isalnum() or t[m.end()] == "_"):
            continue  # part of a word or code, e.g. "5G", "COVID19a"
        raw_num = m.group("num")
        mul_raw = (m.group("mul") or "").lower().rstrip(".")
        cur_raw = m.group("cur") or m.group("cur2")
        unit_raw = (m.group("unit") or "").lower()
        # single-letter multipliers only count after a currency ("$4m"), not in "5 m" of text
        if mul_raw in ("m", "b", "k") and not cur_raw:
            mul_raw = ""
        value = float(raw_num.replace(",", ""))
        if mul_raw:
            value *= MULTIPLIERS[mul_raw]
        unit = "%" if unit_raw in ("%", "per cent", "percent", "percent") or unit_raw.startswith("per") else ("bps" if unit_raw in ("bps", "basis points") else "")
        currency = _cur_code(cur_raw)
        if not unit and not currency and not mul_raw and "," not in raw_num and "." not in raw_num:
            n = int(raw_num)
            if 1900 <= n <= 2100 and len(raw_num) == 4:
                continue  # a year
        out.append(ParsedNumber(m.group(0).strip(), value, unit, currency))
    return out


def parse_number(text: str) -> ParsedNumber | None:
    nums = parse_numbers(text)
    return nums[0] if nums else None


def same_number(a: ParsedNumber, b: ParsedNumber) -> bool:
    """Equal value and unit; currency must agree when both state one."""
    if abs(a.value - b.value) > 1e-9 * max(1.0, abs(a.value)):
        return False
    if a.unit != b.unit:
        return False
    return not (a.currency and b.currency and a.currency != b.currency)
