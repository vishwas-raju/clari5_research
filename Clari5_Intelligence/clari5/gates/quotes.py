"""Quote matching (architecture spec §7, Q2). PROTECTED.

Rules:
1. Match against the full document text, not chunks.
2. Normalise both sides the same way: Unicode NFKC, one form for quote marks and dashes,
   no soft hyphens, one space for any run of spaces and line breaks, words split by a hyphen
   at a line end joined.
3. A quote with "…", "..." or "[...]" is split into parts. Each part must match, in order.
4. No fuzzy match. A changed letter or digit fails.
5. Keep start and end in the ORIGINAL text, and the page ("unknown" allows no page citation).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from clari5.doctext import PAGE_UNKNOWN, DocumentText

_QUOTE_FOLD = {c: "'" for c in "‘’‚‛′`´"} | {c: '"' for c in "“”„‟″«»"}
_DASH_FOLD = {c: "-" for c in "‐‑‒–—―−﹘﹣－"}
_DROP = {"­", "​", "﻿", "⁠"}
_ELLIPSIS_RE = re.compile(r"\s*(?:\[\s*(?:\.\.\.|…)\s*\]|…|\.\.\.)\s*")


@dataclass
class Normalised:
    text: str
    index: list[int]  # index[i] = position in the original text of normalised char i


def _segments(text: str):
    """Yield (start, segment) where a segment is a base char plus its combining marks."""
    i, n = 0, len(text)
    while i < n:
        j = i + 1
        while j < n and unicodedata.combining(text[j]):
            j += 1
        yield i, text[i:j]
        i = j


def normalise(text: str) -> Normalised:
    # Step 1: NFKC per segment, fold quotes and dashes, drop soft hyphens; keep an index map.
    chars: list[str] = []
    idx: list[int] = []
    for start, seg in _segments(text):
        for c in unicodedata.normalize("NFKC", seg):
            if c in _DROP:
                continue
            c = _QUOTE_FOLD.get(c, _DASH_FOLD.get(c, c))
            chars.append(c)
            idx.append(start)

    # Step 2: join words split by a hyphen at a line end: letter - [spaces] newline [spaces] letter.
    out_c: list[str] = []
    out_i: list[int] = []
    k, n = 0, len(chars)
    while k < n:
        c = chars[k]
        if c == "-" and out_c and out_c[-1].isalpha():
            j = k + 1
            while j < n and chars[j] in " \t":
                j += 1
            if j < n and chars[j] in "\n\r  \x0b\x0c\x85":
                while j < n and chars[j].isspace():
                    j += 1
                if j < n and chars[j].isalpha():
                    k = j
                    continue
        out_c.append(c)
        out_i.append(idx[k])
        k += 1

    # Step 3: collapse whitespace to one space, strip the ends.
    res_c: list[str] = []
    res_i: list[int] = []
    for c, i in zip(out_c, out_i):
        if c.isspace():
            if res_c and res_c[-1] != " ":
                res_c.append(" ")
                res_i.append(i)
            continue
        res_c.append(c)
        res_i.append(i)
    if res_c and res_c[-1] == " ":
        res_c.pop()
        res_i.pop()
    return Normalised("".join(res_c), res_i)


def normalise_text(text: str) -> str:
    return normalise(text).text


def split_quote(quote: str) -> list[str]:
    parts = [p.strip() for p in _ELLIPSIS_RE.split(quote)]
    return [p for p in parts if p]


@dataclass
class QuotePart:
    text: str
    start: int  # in original document text
    end: int
    page: int | str


@dataclass
class QuoteMatch:
    ok: bool
    quote: str
    parts: list[QuotePart] = field(default_factory=list)
    reason: str = ""

    @property
    def start(self) -> int:
        return self.parts[0].start

    @property
    def end(self) -> int:
        return self.parts[-1].end

    @property
    def page(self) -> int | str:
        pages = {p.page for p in self.parts}
        if len(pages) == 1:
            return pages.pop()
        return PAGE_UNKNOWN if PAGE_UNKNOWN in pages else min(pages)  # type: ignore[type-var]


class QuoteMatcher:
    """Normalises a document once; matches many quotes against it."""

    def __init__(self, doc: DocumentText):
        self.doc = doc
        self.norm = normalise(doc.text)

    def match(self, quote: str) -> QuoteMatch:
        parts = split_quote(quote)
        if not parts:
            return QuoteMatch(False, quote, reason="empty quote")
        found: list[QuotePart] = []
        pos = 0
        for part in parts:
            np_ = normalise_text(part)
            if not np_:
                return QuoteMatch(False, quote, reason="empty quote part")
            at = self.norm.text.find(np_, pos)
            if at < 0:
                return QuoteMatch(False, quote, reason=f"quote part not found: {part[:80]!r}")
            end_norm = at + len(np_)
            o_start = self.norm.index[at]
            o_end = self.norm.index[end_norm - 1] + 1
            # extend to the end of a multi-codepoint source segment (e.g. a combining mark)
            while o_end < len(self.doc.text) and unicodedata.combining(self.doc.text[o_end]):
                o_end += 1
            found.append(QuotePart(part, o_start, o_end, self.doc.page_at(o_start)))
            pos = end_norm
        return QuoteMatch(True, quote, found)


def match_quote(doc: DocumentText, quote: str) -> QuoteMatch:
    return QuoteMatcher(doc).match(quote)
