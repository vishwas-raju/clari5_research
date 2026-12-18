"""Search API clients (Brave or Tavily, one interface) and the Candidate record.

Queries hold only public terms: a name, alias or domain and dates. Never profile or customer data.
"""

from __future__ import annotations

import json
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


class SearchClient(Protocol):
    name: str

    def search(self, query: str, since: date, until: date, count: int = 10) -> list[Candidate]: ...

    def check(self) -> bool: ...


HttpGet = Callable[..., httpx.Response]


class BraveSearch:
    name = "brave"
    URL = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=20)

    def search(self, query: str, since: date, until: date, count: int = 10) -> list[Candidate]:
        r = self.client.get(self.URL, params={"q": query, "count": count, "freshness": f"{since.isoformat()}to{until.isoformat()}"},
                            headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"})
        if r.status_code in (401, 403, 422):
            raise SearchUnavailable(f"brave HTTP {r.status_code}")
        r.raise_for_status()
        out = []
        for item in (r.json().get("web") or {}).get("results", []):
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
    URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=30)

    def search(self, query: str, since: date, until: date, count: int = 10) -> list[Candidate]:
        r = self.client.post(self.URL, json={"query": query, "max_results": count, "start_date": since.isoformat(),
                                             "end_date": until.isoformat(), "search_depth": "basic"},
                             headers={"Authorization": f"Bearer {self.api_key}"})
        if r.status_code in (401, 403, 432):
            raise SearchUnavailable(f"tavily HTTP {r.status_code}")
        r.raise_for_status()
        return [Candidate(i.get("url", ""), i.get("title", ""), i.get("published_date"), "search", i.get("content", ""))
                for i in r.json().get("results", [])]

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
