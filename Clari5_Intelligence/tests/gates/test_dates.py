from datetime import date

from clari5.gates.dates import (
    BACKGROUND, EDGE, IN_WINDOW, LATE, NO_DATE, classify, parse_date,
)

WS, WE = date(2026, 12, 13), date(2026, 12, 20)


def test_ddmm_trap_india_is_day_first():
    p = parse_date("03/04/2026", "IN")
    assert p.value == date(2026, 4, 3) and not p.uncertain


def test_us_source_is_month_first():
    p = parse_date("03/04/2026", "US")
    assert p.value == date(2026, 3, 4) and not p.uncertain


def test_ambiguous_without_locale_is_uncertain():
    p = parse_date("03/04/2026", None)
    assert p.uncertain and "order" in p.reason


def test_unambiguous_numeric_regardless_of_locale():
    assert parse_date("25/12/2026", "US").value == date(2026, 12, 25)
    assert parse_date("12/25/2026", "IN").value == date(2026, 12, 25)
    assert parse_date("05/05/2026", None).uncertain is False


def test_iso_and_named_month():
    assert parse_date("2026-12-15").value == date(2026, 12, 15)
    assert parse_date("2026/12/5").value == date(2026, 12, 5)
    assert parse_date("15 December 2026", "IN").value == date(2026, 12, 15)
    assert parse_date("December 15, 2026", "US").value == date(2026, 12, 15)
    assert parse_date("Dec 3rd, 2026", "UK").value == date(2026, 12, 3)


def test_month_only_is_uncertain():
    p = parse_date("December 2026", "IN")
    assert p.uncertain and p.reason == "month only"


def test_hijri_converted():
    p = parse_date("15 Ramadan 1447 AH", "MENA")
    assert p.value == date(2026, 3, 4) and not p.uncertain


def test_hijri_not_convertible_is_uncertain():
    p = parse_date("Ramadan 1447", "MENA")
    assert p.value is None and p.uncertain


def test_arabic_indic_digits_and_thai_year():
    assert parse_date("٠٣/٠٤/٢٠٢٦", "MENA").value == date(2026, 4, 3)
    assert parse_date("15/12/2569", "APAC").value == date(2026, 12, 15)


def test_no_date():
    p = parse_date(None)
    assert p.value is None and not p.uncertain and p.reason == "no date"
    assert parse_date("not a date at all", "IN").value is None


def test_window_classes():
    assert classify(date(2026, 12, 15), None, WS, WE).klass == IN_WINDOW
    assert classify(date(2026, 12, 12), None, WS, WE).klass == EDGE
    assert classify(date(2026, 12, 21), None, WS, WE).klass == EDGE
    assert classify(date(2026, 12, 1), None, WS, WE).klass == LATE
    assert classify(date(2026, 10, 1), None, WS, WE).klass == BACKGROUND
    assert classify(None, None, WS, WE).klass == NO_DATE


def test_old_news_with_new_date_is_background():
    c = classify(date(2026, 10, 21), date(2026, 12, 16), WS, WE)
    assert c.klass == BACKGROUND and c.age_days == 60


def test_future_effective_date_is_deadline_placed_by_publish_date():
    c = classify(date(2027, 4, 1), date(2026, 12, 16), WS, WE)
    assert c.klass == IN_WINDOW and c.deadline == date(2027, 4, 1)


def test_published_only():
    assert classify(None, date(2026, 12, 14), WS, WE).klass == IN_WINDOW
