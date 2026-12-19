"""Search API clients (Brave or Tavily, one interface) and the Candidate record.

Queries hold only public terms: a name, alias or domain and dates. Never profile or customer data.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Protocol

import httpx


@dataclass
class Candidate:
    url: str
    title: str = ""
    published_text: str | None = None
    source: str = "search"  # feed | listing | search | openalex | crossref | kev | lead | homepage
    snippet: str = ""
    doc_text: str | None = None  # for metadata sources: the text the extraction model reads and quotes are matched against
    raw: dict = field(default_factory=dict)


class SearchUnavailable(Exception):
    """The search key does not work. The run uses feeds and listing pages only."""


class SearchError(Exception):
    """One search call failed for a passing reason (rate limit, server error, timeout, bad answer).

    Only that query is lost; the key still works, so search stays on for the run.
    """


# Waits in seconds before each retry of a rate-limited (429), 5xx or timed-out call.
RETRY_WAITS: tuple[float, ...] = (2.0, 5.0)


def _send(provider: str, request: Callable[[], httpx.Response], bad_key: tuple[int, ...],
          waits: tuple[float, ...] | None = None) -> dict:
    """Make one search call with short retries; return the JSON answer.

    Raises SearchUnavailable when the key is refused and SearchError for everything else.
    """
    waits = RETRY_WAITS if waits is None else waits
    why = ""
    for attempt in range(len(waits) + 1):
        if attempt:
            time.sleep(waits[attempt - 1])
        try:
            r = request()
        except httpx.HTTPError as e:  # timeouts, connection and protocol errors
            why = f"{type(e).__name__}"
            continue
        if r.status_code in bad_key:
            raise SearchUnavailable(f"{provider} HTTP {r.status_code}")
        if r.status_code == 429 or r.status_code >= 500:
            why = f"HTTP {r.status_code}"
            continue
        if r.is_error:
            raise SearchError(f"{provider} HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as e:
            raise SearchError(f"{provider} answer is not JSON") from e
    raise SearchError(f"{provider} {why} after {len(waits) + 1} tries")


class SearchClient(Protocol):
    name: str

    def search(self, query: str, since: date, until: date, count: int = 10) -> list[Candidate]: ...

    def check(self) -> bool: ...


HttpGet = Callable[..., httpx.Response]


class BraveSearch:
    name = "brave"
    retry_waits: tuple[float, ...] | None = None  # None: RETRY_WAITS
    URL = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=20)

    def search(self, query: str, since: date, until: date, count: int = 10) -> list[Candidate]:
        data = _send("brave", lambda: self.client.get(
            self.URL, params={"q": query, "count": count, "freshness": f"{since.isoformat()}to{until.isoformat()}"},
            headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"}), (401, 403, 422), self.retry_waits)
        out = []
        for item in (data.get("web") or {}).get("results", []):
            out.append(Candidate(item.get("url", ""), item.get("title", ""), item.get("page_age") or item.get("age"),
                                 "search", item.get("description", "")))
        return out

    def check(self) -> bool:
        try:
            self.search("RBI circular", date.today(), date.today(), 1)
            return True
        except SearchUnavailable:
            return False


class TavilySearch:
    name = "tavily"
    retry_waits: tuple[float, ...] | None = None  # None: RETRY_WAITS
    URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=30)

    def search(self, query: str, since: date, until: date, count: int = 10) -> list[Candidate]:
        data = _send("tavily", lambda: self.client.post(
            self.URL, json={"query": query, "max_results": count, "start_date": since.isoformat(),
                            "end_date": until.isoformat(), "search_depth": "basic"},
            headers={"Authorization": f"Bearer {self.api_key}"}), (401, 403, 432), self.retry_waits)
        return [Candidate(i.get("url", ""), i.get("title", ""), i.get("published_date"), "search", i.get("content", ""))
                for i in data.get("results", [])]

    def check(self) -> bool:
        try:
            self.search("RBI circular", date.today(), date.today(), 1)
            return True
        except SearchUnavailable:
            return False


class FakeSearch:
    """Saved search answers: ``{query: [{url, title, published}]}``; ``"*bad_key*": true`` raises SearchUnavailable."""

    name = "fake"

    def __init__(self, answers: dict | Path | None = None):
        if isinstance(answers, Path):
            answers = json.loads(answers.read_text(encoding="utf-8")) if answers.exists() else {}
        self.answers = answers or {}
        self.queries: list[str] = []

    def search(self, query: str, since: date, until: date, count: int = 10) -> list[Candidate]:
        if self.answers.get("*bad_key*"):
            raise SearchUnavailable("fake bad key")
        self.queries.append(query)
        return [Candidate(a["url"], a.get("title", ""), a.get("published"), "search", a.get("snippet", ""))
                for a in self.answers.get(query, [])][:count]

    def check(self) -> bool:
        return not self.answers.get("*bad_key*")


def make_search(provider: str, api_key: str) -> SearchClient | None:
    if not api_key:
        return None
    if provider == "tavily":
        return TavilySearch(api_key)
    return BraveSearch(api_key)
