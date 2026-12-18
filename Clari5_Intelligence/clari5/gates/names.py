"""Name check, instruction flag, source rank and labels. PROTECTED."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from clari5.gates.quotes import normalise_text
from clari5.rules import Rules, load_rules


# ---- name check (pin company identity) -----------------------------------

def _name_re(name: str) -> re.Pattern:
    n = re.escape(normalise_text(name))
    n = n.replace(r"\ ", r"\s+")
    # word boundary that also works for names ending in punctuation, e.g. "FCA (UK)"
    return re.compile(rf"(?<![\w]){n}(?![\w])", re.I)


def name_found(names: list[str], quotes: list[str], title: str = "") -> bool:
    """True when the name or an alias is in a quote or the page title."""
    hay = [normalise_text(q) for q in quotes] + [normalise_text(title or "")]
    for name in names:
        if not name or not name.strip():
            continue
        rx = _name_re(name)
        if any(rx.search(h) for h in hay):
            return True
    return False


# ---- instruction flag (A4) -----------------------------------------------

def instruction_hits(text: str, rules: Rules | None = None) -> list[str]:
    r = rules or load_rules()
    t = normalise_text(text or "")
    return [p for p in r.instruction_patterns if re.search(p, t, re.I)]


def looks_like_instruction(*texts: str, rules: Rules | None = None) -> bool:
    return any(instruction_hits(t, rules) for t in texts if t)


# ---- source rank and labels ------------------------------------------------

def host_of(url: str) -> str:
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def host_matches(host: str, domains: list[str]) -> bool:
    host = host.lower()
    return any(host == d.lower() or host.endswith("." + d.lower()) for d in domains if d)


_GOV_RE = re.compile(r"(\.gov(\.[a-z]{2})?|\.gob\.[a-z]{2}|\.go\.[a-z]{2}|\.europa\.eu|\.int)$")


@dataclass(frozen=True)
class SourceInfo:
    rank: int
    vendor_claim: bool
    analyst_view: bool
    paid: bool


def source_info(
    url: str,
    entry_kind: str,
    entry_domains: list[str],
    regulator_domains: list[str],
    analyst_domains: list[str],
    rules: Rules | None = None,
) -> SourceInfo:
    """1: regulator or official filing. 2: the named organisation itself. 3: news and web."""
    r = rules or load_rules()
    host = host_of(url)
    if host_matches(host, regulator_domains) or _GOV_RE.search(host):
        rank = 1
    elif host_matches(host, entry_domains):
        rank = 2
    else:
        rank = 3
    vendor = rank == 2 and entry_kind in ("competitor", "emerging")
    analyst = host_matches(host, analyst_domains) or entry_kind == "analyst"
    return SourceInfo(rank, vendor, analyst, r.is_paid_domain(host))


def card_labels(
    *,
    rules: Rules | None = None,
    vendor_claim: bool = False,
    analyst_view: bool = False,
    paid: bool = False,
    preview_only: bool = False,
    window_class: str = "in_window",
    date_uncertain: bool = False,
    status: str = "none",
) -> list[str]:
    r = rules or load_rules()
    L = r.labels
    out = []
    if status in ("draft", "final"):
        out.append(status.capitalize())
    if vendor_claim:
        out.append(L.vendor_claim)
    if analyst_view:
        out.append(L.analyst_view)
    if window_class == "late":
        out.append(L.late)
    elif window_class == "background":
        out.append(L.background)
    elif window_class == "edge_of_window":
        out.append(L.edge_of_window)
    if date_uncertain:
        out.append(L.date_uncertain)
    if preview_only:
        out.append(L.preview_only)
    if paid:
        out.append(L.paid)
    return out
