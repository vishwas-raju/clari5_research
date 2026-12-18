import pytest

from clari5.gates.numbers import parse_number, parse_numbers, same_number


@pytest.mark.parametrize("text,value,unit,cur", [
    ("₹2.5 crore", 25_000_000, "", "INR"),
    ("Rs 40 lakh", 4_000_000, "", "INR"),
    ("₹1,00,000", 100_000, "", "INR"),
    ("USD 4 mn", 4_000_000, "", "USD"),
    ("$1.2 billion", 1_200_000_000, "", "USD"),
    ("US$3bn", 3_000_000_000, "", "USD"),
    ("AED 50 million", 50_000_000, "", "AED"),
    ("25 bps", 25, "bps", ""),
    ("47%", 47, "%", ""),
    ("12.5 per cent", 12.5, "%", ""),
    ("€300m", 300_000_000, "", "EUR"),
    ("1,234,567", 1_234_567, "", ""),
    ("10 million AED", 10_000_000, "", "AED"),
])
def test_parse(text, value, unit, cur):
    n = parse_number(text)
    assert n is not None
    assert n.value == pytest.approx(value)
    assert n.unit == unit and n.currency == cur
    assert n.text  # original text kept


def test_original_text_kept():
    n = parse_number("a fine of ₹2.5 crore was imposed")
    assert n.text == "₹2.5 crore"


def test_years_skipped_and_multiple_numbers():
    nums = parse_numbers("In 2026 fraud rose 47% to ₹1,200 crore across 12 banks")
    assert [n.text for n in nums] == ["47%", "₹1,200 crore", "12"]


def test_same_number():
    a, b = parse_number("₹1,200 crore"), parse_number("INR 12 billion")
    assert same_number(a, b)
    assert not same_number(parse_number("47%"), parse_number("47 bps"))
    assert not same_number(parse_number("$5 million"), parse_number("€5 million"))


@pytest.mark.parametrize("text", ["on 15/12/2026 issued", "dated 2026-12-15.", "on 15.12.2026", "on 12/15/26"])
def test_numeric_dates_are_not_numbers(text):
    assert parse_numbers(text) == []


def test_date_in_quote_does_not_allow_its_parts():
    quote = parse_numbers("The Reserve Bank of India on 15/12/2026 issued directions.")
    assert not any(same_number(parse_numbers("fined 12 banks")[0], q) for q in quote)
    assert [n.value for n in parse_numbers("1.5% of 2,000 accounts")] == [1.5, 2000.0]


@pytest.mark.parametrize("text", ["by 31 March 2027", "on March 31, 2027", "in March 2025", "on 16 Dec"])
def test_text_dates_are_not_numbers(text):
    assert parse_numbers(text) == []


def test_words_may_and_mar_alone_are_not_dates():
    assert [n.value for n in parse_numbers("Banks may report 5 cases")] == [5.0]
