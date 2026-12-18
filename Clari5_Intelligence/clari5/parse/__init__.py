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


def parse_html(raw: bytes, url: str = "") -> DocumentText:
    """Main text and title of an HTML page. Navigation and boilerplate are left out."""
    html = raw.decode("utf-8", "replace")
    text = trafilatura.extract(html, url=url or None, include_comments=False, include_tables=True,
                               favor_precision=True, deduplicate=True) or ""
    title = published = ""
    try:
        # the publish date the page itself states in its metadata (meta tags, JSON-LD); no guessing from the text
        meta = trafilatura.extract_metadata(html, extensive=False)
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
