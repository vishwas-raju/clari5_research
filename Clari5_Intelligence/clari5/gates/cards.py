"""Card gates (architecture spec §9 "Gates and judgment"). PROTECTED.

Run on every draft Card before the checker and again after every reviewer change:
- each factual sentence cites a Finding ID that exists                       (target 100%)
- value references are filled by code from the cited Finding                 (no model retypes a number)
- each number in a sentence is in a cited quote, date text or filled value   (0 false)
- link, dates, draft/final status, paid label, customer names                (0 failures)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from clari5.gates.datementions import date_mentions, reading_supported
from clari5.gates.names import _name_re
from clari5.gates.numbers import ParsedNumber, parse_numbers, same_number
from clari5.rules import Rules, load_rules

CITE_RE = re.compile(r"\[(F\d+)\]")
VALUE_RE = re.compile(r"\{\{\s*value\s*:\s*(F\d+)\s*:\s*(\d+)\s*\}\}")
CUSTOMER_RE = re.compile(
    r"(clari5('s)?\s+(customer|client)s?|(customer|client)s?\s+of\s+clari5|uses\s+clari5|our\s+(customer|client)s?)", re.I
)
FINAL_CLAIM_RE = re.compile(r"\b(final|issued|notified|in force|effective)\b\s*(rule|circular|direction|directions|regulation|guideline|guidelines|master direction)?", re.I)
DRAFT_CLAIM_RE = re.compile(r"\b(draft|consultation|proposed|proposal)\b", re.I)


@dataclass
class FindingView:
    """What the Card gates need to know about a Finding."""

    id: str
    quotes: list[str]
    number_texts: list[str] = field(default_factory=list)
    date_texts: list[str] = field(default_factory=list)
    url: str = ""
    published: date | None = None
    event_date: date | None = None
    status: str = "none"
    paid: bool = False
    preview_only: bool = False
    has_snapshot: bool = True
    deadline: date | None = None


@dataclass
class CardDraft:
    id: str
    sentences: list[str]               # factual sentences with [F#] citations and value references
    labels: list[str] = field(default_factory=list)
    status_label: str = ""             # "Draft", "Final" or ""
    actions: list[str] = field(default_factory=list)  # proposals; not checked as fact


@dataclass
class GateFailure:
    gate: str
    sentence: int | None
    reason: str


@dataclass
class GateReport:
    card_id: str
    filled: list[str]
    failures: list[GateFailure] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures

    def failed_sentences(self) -> set[int]:
        return {f.sentence for f in self.failures if f.sentence is not None}


def cited_ids(sentence: str) -> list[str]:
    ids = CITE_RE.findall(sentence)
    ids += [m.group(1) for m in VALUE_RE.finditer(sentence)]
    return list(dict.fromkeys(ids))


def fill_values(sentence: str, findings: dict[str, FindingView]) -> tuple[str, list[str]]:
    """Replace value references with the Finding's number text. Returns (text, errors)."""
    errors: list[str] = []

    def repl(m: re.Match) -> str:
        fid, idx = m.group(1), int(m.group(2))
        f = findings.get(fid)
        if f is None:
            errors.append(f"value reference to unknown Finding {fid}")
            return m.group(0)
        if idx >= len(f.number_texts):
            errors.append(f"value reference {fid}:{idx} out of range")
            return m.group(0)
        return f.number_texts[idx]

    return VALUE_RE.sub(repl, sentence), errors


def _allowed_numbers(fids: list[str], findings: dict[str, FindingView]) -> list[ParsedNumber]:
    allowed: list[ParsedNumber] = []
    for fid in fids:
        f = findings.get(fid)
        if not f:
            continue
        for t in [*f.quotes, *f.number_texts, *f.date_texts]:
            allowed.extend(parse_numbers(t))
    return allowed


def _allowed_dates(fids: list[str], findings: dict[str, FindingView]) -> set:
    allowed: set = set()
    for fid in fids:
        f = findings.get(fid)
        if not f:
            continue
        for t in [*f.quotes, *f.date_texts]:
            for dm in date_mentions(t):
                allowed |= set(dm.readings)
        for d in (f.published, f.event_date, f.deadline):
            if d:
                allowed.add((d.year, d.month, d.day))
    return allowed


def check_card(
    card: CardDraft,
    findings: dict[str, FindingView],
    customer_allow: list[str],
    bank_names: list[str],
    rules: Rules | None = None,
) -> GateReport:
    r = rules or load_rules()
    report = GateReport(card.id, [])
    all_cited: list[str] = []

    for i, sentence in enumerate(card.sentences):
        ids = cited_ids(sentence)
        filled, errs = fill_values(sentence, findings)
        report.filled.append(CITE_RE.sub("", filled).replace("  ", " ").strip())
        for e in errs:
            report.failures.append(GateFailure("value", i, e))
        if not ids:
            report.failures.append(GateFailure("citation", i, "factual sentence has no Finding ID"))
            continue
        missing = [x for x in ids if x not in findings]
        for x in missing:
            report.failures.append(GateFailure("citation", i, f"Finding {x} does not exist or did not pass the filter"))
        for vm in VALUE_RE.finditer(sentence):
            if vm.group(1) not in CITE_RE.findall(sentence):
                report.failures.append(GateFailure("value", i, f"value from {vm.group(1)} which the sentence does not cite"))
        all_cited.extend(x for x in ids if x in findings)

        # numbers: every number in the filled sentence must be in a cited quote, date or value
        allowed = _allowed_numbers(ids, findings)
        for n in parse_numbers(CITE_RE.sub("", filled)):
            if not any(same_number(n, a) for a in allowed):
                report.failures.append(GateFailure("number", i, f"number {n.text!r} is not in a cited quote or value"))

        # dates: every date in the sentence must agree with a date in a cited quote or Finding
        allowed_dates = _allowed_dates(ids, findings)
        for dm in date_mentions(CITE_RE.sub("", filled)):
            if not any(reading_supported(rd, allowed_dates) for rd in dm.readings):
                report.failures.append(GateFailure("date", i, f"date {dm.text!r} is not in a cited quote or Finding"))

        # draft shown as final
        statuses = {findings[x].status for x in ids if x in findings}
        if statuses == {"draft"} and FINAL_CLAIM_RE.search(filled) and not DRAFT_CLAIM_RE.search(filled):
            report.failures.append(GateFailure("status", i, "sentence presents a draft as final"))

        # customer names (R14)
        if CUSTOMER_RE.search(filled):
            allow = {a.lower() for a in customer_allow}
            for bank in bank_names:
                if _name_re(bank).search(filled) and bank.lower() not in allow:
                    report.failures.append(GateFailure("customer", i, f"{bank} is not on the customer allow-list"))

    # Card-level checks over every cited Finding
    for fid in dict.fromkeys(all_cited):
        f = findings[fid]
        if not f.url or not f.url.lower().startswith("https://") or not f.has_snapshot:
            report.failures.append(GateFailure("link", None, f"{fid}: no working HTTPS link with a stored snapshot"))
        if f.published is None and f.event_date is None:
            report.failures.append(GateFailure("date", None, f"{fid}: no publish or event date"))
        if f.paid and r.labels.paid not in card.labels:
            report.failures.append(GateFailure("paid", None, f"{fid}: paid source without the label"))
        if f.preview_only and r.labels.preview_only not in card.labels:
            report.failures.append(GateFailure("paid", None, f"{fid}: preview-only source without the label"))
    cited_status = {findings[x].status for x in all_cited}
    if card.status_label:
        want = card.status_label.lower()
        if want in ("draft", "final") and cited_status and want not in cited_status:
            report.failures.append(GateFailure("status", None, f"Card says {card.status_label} but sources say {sorted(cited_status)}"))
    return report
