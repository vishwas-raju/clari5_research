"""Feeds, listing pages, journal indexes (OpenAlex, Crossref) and vulnerability feeds (CISA KEV)."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urldefrag

import feedparser

from clari5.fetch.safety import same_site
from clari5.search import Candidate

LISTING_MAX_NEW = 20


# ---- feeds -----------------------------------------------------------------------

def read_feed(content: bytes, oldest: date | None = None) -> list[Candidate]:
    """Items of an RSS or Atom feed. Items dated before ``oldest`` are dropped; undated items stay."""
    parsed = feedparser.parse(content)
    out = []
    for e in parsed.entries:
        link = e.get("link") or ""
        if not link:
            continue
        pub_text = e.get("published") or e.get("updated") or None
        st = e.get("published_parsed") or e.get("updated_parsed")
        if st and oldest:
            d = date(st.tm_year, st.tm_mon, st.tm_mday)
            if d < oldest:
                continue
        out.append(Candidate(link, e.get("title", ""), pub_text, "feed", re.sub(r"<[^>]+>", " ", e.get("summary", ""))[:500]))
    return out


# ---- listing pages -------------------------------------------------------------------

class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


_SKIP = re.compile(r"(^#|^mailto:|^javascript:|/tag/|/category/|/author/|/login|/contact|/about|/careers|\.(css|js|png|jpg|svg)$)", re.I)


def listing_new_items(html: str, base_url: str, seen: list[str]) -> tuple[list[Candidate], list[str]]:
    """New same-site article links since the last visit. Returns (new items, updated seen list)."""
    p = _Links()
    p.feed(html)
    new: list[Candidate] = []
    seen_set = set(seen)
    for href, text in p.links:
        if not href or _SKIP.search(href) or len(text) < 25:
            continue
        url = urldefrag(urljoin(base_url, href))[0]
        if not url.startswith("https://") or not same_site(base_url, url) or url.rstrip("/") == base_url.rstrip("/"):
            continue
        if url in seen_set:
            continue
        seen_set.add(url)
        new.append(Candidate(url, text, None, "listing"))
    new = new[:LISTING_MAX_NEW]
    return new, sorted(seen_set)


# ---- OpenAlex and Crossref ---------------------------------------------------------------

def openalex_url(issn: str, since: date, mailto: str = "") -> str:
    u = (f"https://api.openalex.org/works?filter=primary_location.source.issn:{quote(issn)},"
         f"from_publication_date:{since.isoformat()}&per-page=25&sort=publication_date:desc")
    return u + (f"&mailto={quote(mailto)}" if mailto else "")


def crossref_url(issn: str, since: date, mailto: str = "") -> str:
    u = f"https://api.crossref.org/journals/{quote(issn)}/works?filter=from-pub-date:{since.isoformat()}&rows=25&sort=published&order=desc"
    return u + (f"&mailto={quote(mailto)}" if mailto else "")


def _abstract_from_inverted(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = sorted((p, w) for w, ps in inv.items() for p in ps)
    return " ".join(w for _, w in pos)


def read_openalex(content: bytes) -> list[Candidate]:
    data = json.loads(content)
    out = []
    for w in data.get("results", []):
        title = w.get("title") or w.get("display_name") or ""
        abstract = _abstract_from_inverted(w.get("abstract_inverted_index"))
        doi = w.get("doi") or ""
        url = doi if doi.startswith("https://") else (w.get("primary_location") or {}).get("landing_page_url") or w.get("id", "")
        text = f"{title}\n\nPublished: {w.get('publication_date', '')}\n\n{abstract}".strip()
        out.append(Candidate(url, title, w.get("publication_date"), "openalex", abstract[:300], doc_text=text,
                             raw={"id": w.get("id"), "doi": doi, "open_access": (w.get("open_access") or {}).get("is_oa", False)}))
    return out


def read_crossref(content: bytes) -> list[Candidate]:
    data = json.loads(content)
    out = []
    for it in (data.get("message") or {}).get("items", []):
        title = (it.get("title") or [""])[0]
        parts = ((it.get("published") or it.get("issued") or {}).get("date-parts") or [[None]])[0]
        pub = "-".join(f"{p:02d}" if i else str(p) for i, p in enumerate(parts) if p) if parts and parts[0] else None
        abstract = re.sub(r"<[^>]+>", " ", it.get("abstract", "") or "")
        abstract = " ".join(abstract.split())
        doi = it.get("DOI", "")
        url = f"https://doi.org/{doi}" if doi else it.get("URL", "")
        text = f"{title}\n\nPublished: {pub or ''}\n\n{abstract}".strip()
        out.append(Candidate(url, title, pub, "crossref", abstract[:300], doc_text=text, raw={"doi": doi}))
    return out


# ---- CISA Known Exploited Vulnerabilities ---------------------------------------------------

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"


def read_kev(content: bytes, oldest: date) -> list[Candidate]:
    data = json.loads(content)
    out = []
    for v in data.get("vulnerabilities", []):
        added = v.get("dateAdded", "")
        try:
            if datetime.strptime(added, "%Y-%m-%d").date() < oldest:
                continue
        except ValueError:
            continue
        cve = v.get("cveID", "")
        title = f"{cve}: {v.get('vendorProject', '')} {v.get('product', '')} {v.get('vulnerabilityName', '')}".strip()
        text = (f"{title}\n\nDate added: {added}\nDue date: {v.get('dueDate', '')}\n"
                f"Known ransomware campaign use: {v.get('knownRansomwareCampaignUse', '')}\n\n"
                f"{v.get('shortDescription', '')}\n\nRequired action: {v.get('requiredAction', '')}")
        out.append(Candidate(f"https://nvd.nist.gov/vuln/detail/{cve}", title, added, "kev",
                             v.get("shortDescription", "")[:300], doc_text=text, raw=v))
    return out


def oldest_useful(window_start: date, late_max_days: int) -> date:
    return window_start - timedelta(days=late_max_days)
