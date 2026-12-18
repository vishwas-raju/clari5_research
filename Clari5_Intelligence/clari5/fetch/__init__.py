"""Fetcher: polite, safe fetching that saves snapshots and returns one result code per URL.

Transports:
- HttpTransport: live web (httpx), redirects followed by hand so every hop is checked.
- SavedWebTransport: a saved web from a fixture folder (manifest.json), for tests and replays.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import urljoin

import httpx

from clari5.fetch.safety import (
    HostLimiter, Resolver, RobotsCache, check_url, host_of, looks_like_teaser, page_refusal, same_site, system_resolver,
)
from clari5.rules import Rules, load_rules

MAX_REDIRECTS = 5
MAX_BYTES = 40 * 1024 * 1024


@dataclass
class RawResponse:
    status: int
    url: str
    headers: dict[str, str]
    content: bytes = b""

    def header(self, name: str) -> str:
        for k, v in self.headers.items():
            if k.lower() == name.lower():
                return v
        return ""


class Transport(Protocol):
    def get(self, url: str, headers: dict[str, str]) -> RawResponse: ...


class HttpTransport:
    def __init__(self, user_agent: str, timeout: float = 30.0):
        self.client = httpx.Client(follow_redirects=False, timeout=timeout,
                                   headers={"User-Agent": user_agent, "Accept-Language": "en"})

    def get(self, url: str, headers: dict[str, str]) -> RawResponse:
        with self.client.stream("GET", url, headers=headers) as r:
            chunks, size = [], 0
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    break
                chunks.append(chunk)
            return RawResponse(r.status_code, str(r.url), dict(r.headers), b"".join(chunks))


class SavedWebTransport:
    """``manifest.json``: {url: {"file": "a.html", "status": 200, "headers": {...}, "location": "..."}}.

    A URL that is not in the manifest answers 404. ``statuses`` lets a test script a sequence
    (e.g. [429, 429, 200]) for one URL.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        mf = self.root / "manifest.json"
        self.manifest: dict = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {}
        self.calls: list[str] = []
        self._seq: dict[str, int] = {}

    def get(self, url: str, headers: dict[str, str]) -> RawResponse:
        self.calls.append(url)
        e = self.manifest.get(url)
        if e is None:
            return RawResponse(404, url, {}, b"")
        if "statuses" in e:
            i = self._seq.get(url, 0)
            self._seq[url] = i + 1
            status = e["statuses"][min(i, len(e["statuses"]) - 1)]
        else:
            status = e.get("status", 200)
        hdrs = dict(e.get("headers", {}))
        if e.get("location"):
            hdrs["Location"] = e["location"]
        if status == 200 and e.get("etag") and headers.get("If-None-Match") == e["etag"]:
            return RawResponse(304, url, hdrs, b"")
        if e.get("etag"):
            hdrs["ETag"] = e["etag"]
        content = (self.root / e["file"]).read_bytes() if e.get("file") and status == 200 else b""
        return RawResponse(status, url, hdrs, content)


@dataclass
class FetchResult:
    url: str
    code: str
    final_url: str = ""
    snapshot_hash: str | None = None
    kind: str = ""
    content_type: str = ""
    preview_only: bool = False
    paid: bool = False
    detail: str = ""
    content: bytes = field(default=b"", repr=False)
    etag: str | None = None
    last_modified: str | None = None

    @property
    def ok(self) -> bool:
        return self.code in ("found", "paywall_teaser") and bool(self.snapshot_hash)


def kind_of(content_type: str, url: str, content: bytes) -> str:
    ct = content_type.lower()
    if "pdf" in ct or url.lower().endswith(".pdf") or content[:5] == b"%PDF-":
        return "pdf"
    if "json" in ct:
        return "json"
    if any(x in ct for x in ("rss", "atom", "xml")) and b"<html" not in content[:2000].lower():
        return "feed"
    return "html"


class CapReached(Exception):
    def __init__(self, kind: str):
        super().__init__(f"cap reached: {kind}")
        self.kind = kind


REMEMBERED_REFUSALS = ("sign_in", "captcha", "paywall_teaser")


class Fetcher:
    def __init__(
        self,
        transport: Transport,
        store,
        limiter: HostLimiter | None = None,
        resolver: Resolver | None = system_resolver,
        user_agent: str = "Clari5-Intelligence/0.1",
        rules: Rules | None = None,
        sleep: Callable[[float], None] = time.sleep,
        on_fetch: Callable[[], None] | None = None,
        respect_robots: bool = True,
        retries: int = 2,
        refused_skip_days: int = 30,
    ):
        self.retries = max(0, retries)
        self.refused_skip_days = refused_skip_days
        self.transport = transport
        self.store = store
        self.limiter = limiter or HostLimiter()
        self.resolver = resolver
        self.rules = rules or load_rules()
        self.sleep = sleep
        self.on_fetch = on_fetch
        self.robots = RobotsCache(self._robots_text, user_agent) if respect_robots else None

    def _robots_text(self, url: str) -> str | None:
        r = self.transport.get(url, {})
        return r.content.decode("utf-8", "replace") if r.status == 200 else None

    def _get_with_retries(self, url: str, headers: dict) -> RawResponse | str:
        delay = 2.0
        last = None
        for attempt in range(self.retries + 1):  # first try + retries (429 and 5xx only)
            if self.on_fetch:
                self.on_fetch()
            with self.limiter(host_of(url)):
                try:
                    r = self.transport.get(url, headers)
                except httpx.HTTPError:
                    last = "server_error"
                    r = None
            if r is not None:
                if r.status == 429:
                    last = "rate_limited"
                elif r.status >= 500:
                    last = "server_error"
                else:
                    return r  # includes 401/402/403: a sign-in or paywall answer is never retried
            if attempt < self.retries:
                self.sleep(delay)
                delay *= 2
        return last or "server_error"

    def commit(self, res: FetchResult) -> None:
        """Remember the page's hash and validators, so next week an unchanged page is skipped.

        Called only after the page was fully processed: a page fetched just before a cap stops the
        run must not count as "unchanged" on resume.
        """
        if res.snapshot_hash:
            self.store.set_url_state(res.url, last_hash=res.snapshot_hash, etag=res.etag,
                                     last_modified=res.last_modified, last_fetched=self.store.now())

    def recently_refused(self, url: str) -> str | None:
        """A sign-in, CAPTCHA or paywall answer from the last ``refused_skip_days`` days: do not ask again."""
        st = self.store.url_state(url) or {}
        code, at = st.get("refused_code"), st.get("refused_at")
        if not code or not at:
            return None
        from datetime import datetime, timedelta

        try:
            when = datetime.fromisoformat(at)
            now = datetime.fromisoformat(self.store.now())
        except ValueError:
            return None
        return code if now - when < timedelta(days=self.refused_skip_days) else None

    def remember_refusal(self, url: str, code: str) -> None:
        if code in REMEMBERED_REFUSALS:
            self.store.set_url_state(url, refused_code=code, refused_at=self.store.now())

    def fetch(self, url: str, conditional: bool = True, commit: bool = True) -> FetchResult:
        skip = self.recently_refused(url)
        if skip:
            return FetchResult(url, skip, detail="refused on an earlier visit; not tried again")
        res = self._fetch(url, conditional, commit)
        self.remember_refusal(url, res.code)
        return res

    def _fetch(self, url: str, conditional: bool = True, commit: bool = True) -> FetchResult:
        chk = check_url(url, self.resolver)
        if not chk.ok:
            return FetchResult(url, chk.code, detail=chk.reason)
        if self.robots and not self.robots.allowed(url):
            return FetchResult(url, "robots", detail="disallowed by robots rules")

        state = self.store.url_state(url) if conditional else None
        headers = {}
        if state:
            if state.get("etag"):
                headers["If-None-Match"] = state["etag"]
            if state.get("last_modified"):
                headers["If-Modified-Since"] = state["last_modified"]

        current = url
        for _hop in range(MAX_REDIRECTS + 1):
            r = self._get_with_retries(current, headers)
            if isinstance(r, str):
                return FetchResult(url, r, final_url=current, detail="retries exhausted")
            if r.status in (301, 302, 303, 307, 308):
                nxt = urljoin(current, r.header("Location"))
                if not same_site(url, nxt):
                    return FetchResult(url, "redirect_offsite", final_url=nxt, detail=f"redirect to {host_of(nxt)}")
                c2 = check_url(nxt, self.resolver)
                if not c2.ok:
                    return FetchResult(url, c2.code, final_url=nxt, detail=c2.reason)
                current = nxt
                headers = {}
                continue
            break
        else:
            return FetchResult(url, "server_error", final_url=current, detail="too many redirects")

        if r.status == 304:
            return FetchResult(url, "unchanged", final_url=current, snapshot_hash=(state or {}).get("last_hash"))
        if r.status == 402:  # Payment Required: a paywall, never retried
            return FetchResult(url, "paywall_teaser", final_url=current, detail="HTTP 402", preview_only=True)
        if r.status in (401, 403):
            return FetchResult(url, "sign_in", final_url=current, detail=f"HTTP {r.status}")
        if r.status in (404, 410):
            return FetchResult(url, "dead_link", final_url=current, detail=f"HTTP {r.status}")
        if r.status != 200:
            return FetchResult(url, "server_error", final_url=current, detail=f"HTTP {r.status}")

        content_type = r.header("Content-Type")
        kind = kind_of(content_type, current, r.content)
        if kind == "html":
            html = r.content.decode("utf-8", "replace")
            refusal = page_refusal(current, html)
            if refusal:
                return FetchResult(url, refusal, final_url=current, detail="page asks for sign-in or a CAPTCHA")
        host = host_of(current).removeprefix("www.")
        h = self.store.put_snapshot(r.content, url, current, content_type, kind, host)
        unchanged = bool(state and state.get("last_hash") == h)
        etag, lm = r.header("ETag") or None, r.header("Last-Modified") or None
        if unchanged:
            return FetchResult(url, "unchanged", current, h, kind, content_type, etag=etag, last_modified=lm)
        paid = self.rules.is_paid_domain(host)
        teaser = paid or (kind == "html" and looks_like_teaser(r.content.decode("utf-8", "replace")))
        code = "paywall_teaser" if teaser else "found"
        res = FetchResult(url, code, current, h, kind, content_type, preview_only=teaser, paid=paid, content=r.content,
                          etag=etag, last_modified=lm)
        if commit:
            self.commit(res)
        return res
