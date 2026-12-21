"""Parse snapshots into DocumentText (architecture spec §7 Extraction pipeline)."""

from __future__ import annotations

import html as html_lib
import re

import trafilatura

from clari5.doctext import DocumentText, TextSpan

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_DROP_RE = re.compile(r"<(script|style|nav|header|footer|noscript|form)\b.*?</\1>", re.I | re.S)


def _fallback_text(html: str) -> str:
    t = _DROP_RE.sub(" ", html)
    t = re.sub(r"<(br|/p|/div|/li|/h\d|/tr)[^>]*>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html_lib.unescape(t)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def parse_html(raw: bytes, url: str = "", max_date: str = "") -> DocumentText:
    """Main text and title of an HTML page. Navigation and boilerplate are left out.

    ``max_date`` (YYYY-MM-DD) is the latest date a page may claim to be published on: the run's own day.
    Pass it always. Without it the date reader uses the real clock of the machine, which makes the same
    saved page parse differently as the calendar moves and a replay drift from what it recorded.
    """
    html = raw.decode("utf-8", "replace")
    text = trafilatura.extract(html, url=url or None, include_comments=False, include_tables=True,
                               favor_precision=True, deduplicate=True) or ""
    title = published = ""
    try:
        # The publish date the page states in its metadata (meta tags, JSON-LD); with none, the date reader
        # falls back to dates printed in the page itself, so a date it cannot have been published on
        # (later than max_date) is refused rather than believed.
        config = {"max_date": max_date} if max_date else None
        meta = trafilatura.extract_metadata(html, extensive=False, date_config=config)
        title = (meta.title if meta else "") or ""
        published = (meta.date if meta else "") or ""
    except Exception:
        title = published = ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", published or ""):
        published = ""
    if not title:
        m = _TITLE_RE.search(html)
        title = " ".join(html_lib.unescape(m.group(1)).split()) if m else ""
    if not text.strip():
        text = _fallback_text(html)
    return DocumentText(text=text, title=title, kind="html", spans=[TextSpan(0, len(text), None)], published=published)


def parse_metadata_text(text: str, title: str, kind: str = "json") -> DocumentText:
    """Document text for metadata sources (journal abstracts, KEV records, feed summaries)."""
    return DocumentText(text=text, title=title, kind=kind, spans=[TextSpan(0, len(text), None)])
