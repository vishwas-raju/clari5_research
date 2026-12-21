from clari5.gates.quotes import match_quote
from clari5.parse import parse_html, parse_metadata_text

PAGE = """<html><head><title>RBI issues directions on mule accounts</title></head><body>
<nav><a href="/">Home</a> | <a href="/about">About</a> | Menu item that should not appear</nav>
<article><h1>RBI issues directions on mule accounts</h1>
<p>The Reserve Bank of India today issued directions to all scheduled commercial banks on the
detection of mule accounts. Banks shall report suspected mule accounts to the FIU-IND within six hours.</p>
<p>The directions come into force on 1 April 2027. Non-compliance may attract a penalty of up to ₹1 crore.</p>
</article><footer>Copyright footer text</footer></body></html>"""


def test_main_text_and_title():
    d = parse_html(PAGE.encode(), "https://www.rbi.org.in/p/1")
    assert d.title == "RBI issues directions on mule accounts"
    assert "within six hours" in d.text
    assert "Menu item that should not appear" not in d.text
    assert d.kind == "html" and d.spans[0].end == len(d.text)


def test_quotes_match_parsed_text():
    d = parse_html(PAGE.encode())
    assert match_quote(d, "Banks shall report suspected mule accounts to the FIU-IND within six hours.").ok
    assert match_quote(d, "penalty of up to ₹1 crore").ok


def test_fallback_for_tiny_pages():
    d = parse_html(b"<html><head><title>T</title></head><body><p>Short note.</p></body></html>")
    assert "Short note." in d.text and d.title == "T"


def test_metadata_text():
    d = parse_metadata_text("Title\n\nAbstract text", "Title")
    assert d.text.startswith("Title") and d.kind == "json"


# ---- the published date a page claims -----------------------------------------------------------

DATED = ("<html><head><title>T</title><meta property=\"article:published_time\" content=\"2026-12-10\"></head>"
         "<body><p>A page long enough to keep, with plenty of words in it.</p></body></html>").encode()
UNDATED = ("<html><head><title>T</title></head><body><article>"
           "<p>State Bank of India on 17/12/2026 launched a real-time fraud shield for UPI payments.</p>"
           "<p>The shield checks each payment against known mule accounts before it is sent.</p>"
           "</article></body></html>").encode()


def test_the_date_a_page_states_in_its_metadata_is_used():
    assert parse_html(DATED, "https://example.org/a", max_date="2026-12-20").published == "2026-12-10"


def test_a_page_cannot_be_published_after_the_run_that_read_it():
    """The date reader falls back to dates printed in the page. One the page cannot have been published
    on is refused, so the same saved page parses the same way whenever it is replayed (2026-12-21)."""
    assert parse_html(UNDATED, max_date="2026-12-20").published == "2026-12-17"
    assert parse_html(UNDATED, max_date="2026-12-10").published == ""


def test_the_same_page_parses_the_same_way_however_long_ago_the_run_was():
    for later in ("2026-12-20", "2027-06-01", "2030-01-01"):
        assert parse_html(UNDATED, max_date=later).published == "2026-12-17"


def test_a_page_with_no_date_anywhere_claims_none():
    assert parse_html(b"<html><body><p>no date here at all, just text that is long enough to keep.</p></body></html>",
                      max_date="2026-12-20").published == ""
