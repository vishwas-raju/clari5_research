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
