import json
from datetime import date

import httpx
import pytest

from clari5.search import BraveSearch, FakeSearch, SearchError, SearchUnavailable, TavilySearch
from clari5.search.sources import listing_new_items, read_crossref, read_feed, read_kev, read_openalex

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>RBI</title>
<item><title>Directions on mule accounts</title><link>https://www.rbi.org.in/p/1</link><pubDate>Tue, 15 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Old circular</title><link>https://www.rbi.org.in/p/0</link><pubDate>Mon, 01 Jun 2026 10:00:00 GMT</pubDate></item>
<item><title>No date</title><link>https://www.rbi.org.in/p/2</link></item>
</channel></rss>"""


def test_feed_items_and_old_ones_dropped():
    items = read_feed(RSS, oldest=date(2026, 11, 13))
    assert [i.url for i in items] == ["https://www.rbi.org.in/p/1", "https://www.rbi.org.in/p/2"]
    assert items[0].source == "feed" and "15 Dec 2026" in items[0].published_text


def test_listing_only_new_same_site_items():
    html = """<a href="/news/2026/fraud-rule-for-banks-announced-today">Fraud rule for banks announced today</a>
    <a href="https://evil.example.com/x">A long title that goes off the site entirely</a>
    <a href="/about">About us</a>
    <a href="/news/2026/older-story-about-payments-fraud">Older story about payments fraud trends</a>"""
    new, seen = listing_new_items(html, "https://www.feedzai.com/press", [
        "https://www.feedzai.com/news/2026/older-story-about-payments-fraud"])
    assert [c.url for c in new] == ["https://www.feedzai.com/news/2026/fraud-rule-for-banks-announced-today"]
    new2, _ = listing_new_items(html, "https://www.feedzai.com/press", seen)
    assert new2 == []


def test_openalex_abstract_rebuilt():
    data = {"results": [{"title": "Mule detection", "publication_date": "2026-12-14", "doi": "https://doi.org/10.1/x",
                         "abstract_inverted_index": {"Mule": [0], "accounts": [1], "rise": [2]}}]}
    c = read_openalex(json.dumps(data).encode())[0]
    assert c.url == "https://doi.org/10.1/x" and "Mule accounts rise" in c.doc_text


def test_crossref():
    data = {"message": {"items": [{"title": ["AML study"], "DOI": "10.2/y", "published": {"date-parts": [[2026, 12, 3]]},
                                   "abstract": "<jats:p>Money laundering grew.</jats:p>"}]}}
    c = read_crossref(json.dumps(data).encode())[0]
    assert c.url == "https://doi.org/10.2/y" and c.published_text == "2026-12-03" and "Money laundering grew." in c.doc_text


def test_kev_items_in_window():
    data = {"vulnerabilities": [
        {"cveID": "CVE-2026-1", "vendorProject": "Acme", "product": "Gateway", "vulnerabilityName": "RCE",
         "dateAdded": "2026-12-15", "shortDescription": "Acme Gateway has a flaw.", "requiredAction": "Patch."},
        {"cveID": "CVE-2025-9", "dateAdded": "2025-01-01"},
    ]}
    items = read_kev(json.dumps(data).encode(), date(2026, 11, 13))
    assert len(items) == 1 and items[0].url.endswith("CVE-2026-1") and "Patch." in items[0].doc_text


def mock_client(status, payload):
    return httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status, json=payload)))


def test_brave_and_tavily_parse_and_bad_key():
    b = BraveSearch("k", mock_client(200, {"web": {"results": [{"url": "https://a.org/x", "title": "T", "page_age": "2026-12-15"}]}}))
    assert b.search("q", date(2026, 12, 13), date(2026, 12, 20))[0].url == "https://a.org/x"
    with pytest.raises(SearchUnavailable):
        BraveSearch("bad", mock_client(401, {})).search("q", date(2026, 12, 13), date(2026, 12, 20))
    t = TavilySearch("k", mock_client(200, {"results": [{"url": "https://b.org/y", "title": "U"}]}))
    assert t.search("q", date(2026, 12, 13), date(2026, 12, 20))[0].title == "U"
    assert not TavilySearch("bad", mock_client(401, {})).check()


def scripted_client(*answers):
    """Answer each request with the next item: an int status (JSON {}), a (status, payload) pair, or an exception."""
    calls = []

    def handler(req):
        a = answers[len(calls)]
        calls.append(req)
        if isinstance(a, Exception):
            raise a
        status, payload = a if isinstance(a, tuple) else (a, {})
        return httpx.Response(status, json=payload)

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


@pytest.mark.parametrize("cls", [BraveSearch, TavilySearch])
def test_search_retries_429_then_succeeds(cls):
    ok = {"web": {"results": [{"url": "https://a.org/x"}]}, "results": [{"url": "https://a.org/x"}]}
    client, calls = scripted_client(429, 503, (200, ok))
    s = cls("k", client)
    s.retry_waits = (0, 0)
    assert s.search("q", date(2026, 12, 13), date(2026, 12, 20))[0].url == "https://a.org/x"
    assert len(calls) == 3


@pytest.mark.parametrize("answers", [
    (429, 429, 429),
    (500, 502, 503),
    (httpx.ReadTimeout("slow"), httpx.ConnectError("down"), httpx.ReadTimeout("slow")),
    (400,),
])
def test_search_passing_failures_raise_search_error(answers):
    client, calls = scripted_client(*answers)
    s = BraveSearch("k", client)
    s.retry_waits = (0, 0)
    with pytest.raises(SearchError):
        s.search("q", date(2026, 12, 13), date(2026, 12, 20))
    assert len(calls) == len(answers)


def test_search_bad_key_is_not_retried():
    client, calls = scripted_client(401)
    s = BraveSearch("bad", client)
    s.retry_waits = (0, 0)
    with pytest.raises(SearchUnavailable):
        s.search("q", date(2026, 12, 13), date(2026, 12, 20))
    assert len(calls) == 1


def test_search_check_keeps_search_on_when_provider_is_down():
    from types import SimpleNamespace

    from clari5.check import search_check

    client, _ = scripted_client(503, 503, 503)
    s = BraveSearch("k", client)
    s.retry_waits = (0, 0)
    ok, reason = search_check(SimpleNamespace(search=s))
    assert ok and "did not answer" in reason


def test_fake_search():
    f = FakeSearch({"q": [{"url": "https://a.org/1"}]})
    assert f.search("q", date.today(), date.today())[0].url == "https://a.org/1" and f.queries == ["q"]
    assert not FakeSearch({"*bad_key*": True}).check()
