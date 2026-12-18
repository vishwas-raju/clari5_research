"""Writer filter and duplicate check (architecture spec §7). PROTECTED.

A Finding goes to the writer only when: every quote matches; the name or an alias is in a quote
or the page title; it has a usable date inside the window rules; relevance is at or above the limit;
it is not a duplicate; and it is not instruction-flagged. Others stay in the Store with the reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from rapidfuzz import fuzz

from clari5.gates.dates import BACKGROUND, LATE, NO_DATE
from clari5.rules import Rules, load_rules

# reasons, in the order they are checked
R_QUOTE = "quote not found"
R_NAME = "name not found"
R_INSTRUCTION = "instruction flag"
R_NO_DATE = "no date"
R_LATE_SHOWN = "late item already shown"
R_RELEVANCE = "low relevance"
R_DUPLICATE = "duplicate"


@dataclass
class FilterInput:
    quotes_ok: bool
    name_ok: bool
    instruction_flag: bool
    window_class: str
    relevance: int
    duplicate_of: str | None = None
    shown_before: bool = False


@dataclass
class FilterResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)

    @property
    def reason(self) -> str:
        return "; ".join(self.reasons)


def writer_filter(f: FilterInput, rules: Rules | None = None) -> FilterResult:
    r = rules or load_rules()
    reasons = []
    if not f.quotes_ok:
        reasons.append(R_QUOTE)
    if not f.name_ok:
        reasons.append(R_NAME)
    if f.instruction_flag:
        reasons.append(R_INSTRUCTION)
    if f.window_class == NO_DATE:
        reasons.append(R_NO_DATE)
    if f.window_class == LATE and f.shown_before:
        reasons.append(R_LATE_SHOWN)
    if f.relevance < r.limits.relevance_limit:
        reasons.append(R_RELEVANCE)
    if f.duplicate_of:
        reasons.append(R_DUPLICATE)
    return FilterResult(not reasons, reasons)


# ---- duplicates --------------------------------------------------------------

DUPLICATE = "duplicate"
NEAR_MISS = "near_miss"
RELATED = "related"
DISTINCT = "distinct"


@dataclass(frozen=True)
class DupKey:
    """What the duplicate check compares."""

    id: str
    name_id: str
    text: str                    # title + claim
    figures: frozenset = frozenset()  # ParsedNumber.key() values
    event_date: date | None = None
    status: str = "none"         # draft and final of one rule are different events


@dataclass(frozen=True)
class DupResult:
    kind: str
    score: float
    other_id: str | None = None


def compare(a: DupKey, b: DupKey, rules: Rules | None = None) -> DupResult:
    r = rules or load_rules()
    score = fuzz.token_set_ratio(a.text.lower(), b.text.lower())
    limit = r.duplicate.similarity_limit
    if a.name_id != b.name_id:
        return DupResult(DISTINCT, score, b.id)
    agree = a.figures == b.figures and a.event_date == b.event_date and a.status == b.status
    if score >= limit:
        return DupResult(DUPLICATE if agree else RELATED, score, b.id)
    if score >= limit - r.duplicate.near_miss_margin:
        return DupResult(NEAR_MISS, score, b.id)
    return DupResult(DISTINCT, score, b.id)


def find_duplicate(candidate: DupKey, earlier: list[DupKey], rules: Rules | None = None) -> tuple[DupResult | None, list[DupResult]]:
    """Return (first duplicate or None, near misses and related pairs for the log)."""
    log: list[DupResult] = []
    for other in earlier:
        if other.id == candidate.id:
            continue
        res = compare(candidate, other, rules)
        if res.kind == DUPLICATE:
            return res, log
        if res.kind in (NEAR_MISS, RELATED):
            log.append(res)
    return None, log


def background_over_limit(window_classes: list[str], rules: Rules | None = None) -> list[int]:
    """Indexes of Background items beyond the per-Report maximum (product spec: at most 5)."""
    r = rules or load_rules()
    idx = [i for i, k in enumerate(window_classes) if k == BACKGROUND]
    return idx[r.window.background_max:]
