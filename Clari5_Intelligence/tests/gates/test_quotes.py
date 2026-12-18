"""One test for each quote-matching rule (Q2)."""

from clari5.doctext import DocumentText, TextSpan
from clari5.gates.quotes import QuoteMatcher, match_quote, normalise_text, split_quote


def doc(text, **kw):
    return DocumentText(text=text, **kw)


def test_exact_match_keeps_original_positions():
    d = doc("Intro.  The RBI issued a\n  draft circular on mule accounts.")
    m = match_quote(d, "The RBI issued a draft circular")
    assert m.ok
    assert d.text[m.start:m.end] == "The RBI issued a\n  draft circular"


def test_rule_nfkc():
    # full-width digits and ligatures fold under NFKC
    d = doc("Losses rose to ＄１２ million in the ﬁrst quarter.")
    assert match_quote(d, "$12 million in the first quarter").ok


def test_rule_quote_marks_and_dashes_one_form():
    d = doc("The bank said “fraud\n  losses” fell — sharply – in 2026.")
    assert match_quote(d, '"fraud losses" fell - sharply - in 2026').ok


def test_rule_soft_hyphen_removed():
    d = doc("anti­money laundering")
    assert match_quote(d, "antimoney laundering").ok


def test_rule_whitespace_runs_collapse():
    d = doc("must\t\treport\n\n\nwithin   six hours")
    assert match_quote(d, "must report within six hours").ok


def test_rule_line_end_hyphen_joined():
    d = doc("The new regu-\nlation applies to banks.")
    m = match_quote(d, "The new regulation applies")
    assert m.ok
    assert "regu-\nlation" in d.text[m.start:m.end]


def test_rule_ellipsis_parts_each_match_in_order():
    d = doc("Banks must, from 1 April, report all mule accounts within 6 hours.")
    m = match_quote(d, "Banks must … report all mule accounts within 6 hours")
    assert m.ok and len(m.parts) == 2
    assert match_quote(d, "Banks must [...] within 6 hours").ok
    assert match_quote(d, "Banks must ... within 6 hours").ok
    # parts out of order fail
    assert not match_quote(d, "within 6 hours … Banks must").ok
    assert split_quote("a … b [...] c") == ["a", "b", "c"]


def test_rule_no_fuzzy_changed_digit_fails():
    d = doc("The penalty was ₹1,200 crore.")
    assert match_quote(d, "₹1,200 crore").ok
    m = match_quote(d, "₹1,300 crore")
    assert not m.ok and "not found" in m.reason


def test_rule_no_fuzzy_changed_letter_fails():
    d = doc("The regulator fined the bank.")
    assert not match_quote(d, "The regulator fined the banks.").ok


def test_rule_case_is_not_ignored():
    assert not match_quote(doc("Reserve Bank of India"), "reserve bank of india").ok


def test_rule_match_across_chunks_full_text():
    long = "x " * 5000 + "start of quote " + "\n" * 3 + "end of quote"
    assert match_quote(doc(long), "start of quote end of quote").ok


def test_rule_pdf_page_recorded_and_unknown():
    text = "Page one text. Page two has the key sentence here."
    d = doc(text, kind="pdf", spans=[TextSpan(0, 15, 1), TextSpan(15, len(text), 2)])
    m = match_quote(d, "the key sentence")
    assert m.ok and m.page == 2
    d2 = doc(text, kind="pdf", spans=[TextSpan(0, len(text), None)])
    assert match_quote(d2, "the key sentence").page == "unknown"
    d3 = doc(text, kind="pdf", spans=[])
    assert match_quote(d3, "the key sentence").page == "unknown"


def test_rule_arabic_text():
    d = doc("أصدر   المصرف المركزي\nتعميماً جديداً")
    assert match_quote(d, "أصدر المصرف المركزي تعميماً جديداً").ok


def test_rule_thai_text_with_combining_marks():
    d = doc("ธนาคารแห่งประเทศไทย ออกประกาศ\nใหม่")
    m = match_quote(d, "ธนาคารแห่งประเทศไทย ออกประกาศ ใหม่")
    assert m.ok
    assert d.text[m.start:m.end].endswith("ใหม่")


def test_decomposed_and_precomposed_accents_match():
    d = doc("Société Générale")
    assert match_quote(d, "Société Générale").ok


def test_empty_quote_fails():
    assert not match_quote(doc("abc"), "  ").ok


def test_matcher_reuse():
    m = QuoteMatcher(doc("alpha beta gamma"))
    assert m.match("beta").ok and m.match("gamma").ok and not m.match("delta").ok
    assert normalise_text("  a \n b  ") == "a b"
