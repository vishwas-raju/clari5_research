from pathlib import Path

import pytest

from clari5.fetch import CapReached, Fetcher, SavedWebTransport
from clari5.fetch.safety import HostLimiter

WEB = Path(__file__).parent / "web"


@pytest.fixture
def fetcher(store):
    slept = []
    f = Fetcher(SavedWebTransport(WEB), store, HostLimiter(delay=0), resolver=lambda h: ["93.184.216.34"],
                sleep=slept.append)
    f.slept = slept
    return f


def test_found_then_unchanged_by_etag(fetcher, store):
    r = fetcher.fetch("https://www.rbi.org.in/press/1")
    assert r.code == "found" and r.kind == "html" and len(r.snapshot_hash) == 64
    assert store.get_snapshot(r.snapshot_hash)["host"] == "rbi.org.in"
    r2 = fetcher.fetch("https://www.rbi.org.in/press/1")
    assert r2.code == "unchanged" and r2.snapshot_hash == r.snapshot_hash


def test_unchanged_by_hash_without_etag(store):
    t = SavedWebTransport(WEB)
    t.manifest["https://www.rbi.org.in/press/1"].pop("etag")
    f = Fetcher(t, store, HostLimiter(delay=0), resolver=lambda h: ["1.1.1.1"])
    assert f.fetch("https://www.rbi.org.in/press/1").code == "found"
    assert f.fetch("https://www.rbi.org.in/press/1").code == "unchanged"


def test_same_site_redirect_followed(fetcher):
    r = fetcher.fetch("https://www.rbi.org.in/old")
    assert r.code == "found" and r.final_url == "https://www.rbi.org.in/press/1"


def test_redirect_offsite(fetcher):
    r = fetcher.fetch("https://www.rbi.org.in/away")
    assert r.code == "redirect_offsite"


def test_rate_limited_after_two_retries_with_backoff(fetcher):
    r = fetcher.fetch("https://www.rbi.org.in/busy")
    assert r.code == "rate_limited"
    assert fetcher.slept == [2.0, 4.0]
    assert fetcher.transport.calls.count("https://www.rbi.org.in/busy") == 3


class _Scripted:
    """One URL, a fixed status, counts calls."""
    def __init__(self, status):
        self.status, self.calls = status, []

    def get(self, url, headers):
        from clari5.fetch import RawResponse
        self.calls.append(url)
        return RawResponse(self.status, url, {}, b"<p>x</p>")


@pytest.mark.parametrize("status,code", [(402, "paywall_teaser"), (401, "sign_in"), (403, "sign_in")])
def test_paywall_and_sign_in_are_never_retried_and_remembered(store, status, code):
    t = _Scripted(status)
    f = Fetcher(t, store, HostLimiter(delay=0), resolver=lambda h: ["93.184.216.34"], sleep=lambda s: None,
                respect_robots=False)
    url = "https://www.example-paper.com/story"
    assert f.fetch(url).code == code and len(t.calls) == 1          # no retry
    again = f.fetch(url)                                             # later in the run, or next week
    assert again.code == code and len(t.calls) == 1 and not again.ok and "not tried again" in again.detail


def test_server_error_recovers_on_retry(fetcher):
    assert fetcher.fetch("https://www.rbi.org.in/flaky").code == "found"


def test_robots_disallow(fetcher):
    r = fetcher.fetch("https://www.rbi.org.in/private/x")
    assert r.code == "robots"
    assert "https://www.rbi.org.in/private/x" not in fetcher.transport.calls


def test_sign_in_page(fetcher):
    assert fetcher.fetch("https://www.rbi.org.in/members").code == "sign_in"


def test_dead_link(fetcher):
    assert fetcher.fetch("https://www.rbi.org.in/missing").code == "dead_link"


def test_not_https_and_private(fetcher):
    assert fetcher.fetch("http://www.rbi.org.in/press/1").code == "refused_url"
    f2 = Fetcher(fetcher.transport, fetcher.store, resolver=lambda h: ["10.0.0.5"])
    assert f2.fetch("https://www.rbi.org.in/press/1").code == "refused_url"


def test_paid_domain_is_preview_only(fetcher):
    r = fetcher.fetch("https://www.risk.net/article")
    assert r.code == "paywall_teaser" and r.preview_only and r.paid


def test_pdf_kind(fetcher):
    assert fetcher.fetch("https://www.rbi.org.in/doc.pdf").kind == "pdf"


def test_fetch_cap(store):
    def spend():
        raise CapReached("fetches")

    f = Fetcher(SavedWebTransport(WEB), store, HostLimiter(delay=0), resolver=lambda h: ["1.1.1.1"], on_fetch=spend)
    with pytest.raises(CapReached):
        f.fetch("https://www.rbi.org.in/press/1")
