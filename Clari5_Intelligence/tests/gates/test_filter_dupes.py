from datetime import date

from clari5.gates.filter import (
    DUPLICATE, NEAR_MISS, RELATED, DupKey, FilterInput, background_over_limit, compare, find_duplicate,
    writer_filter,
)
from clari5.gates.numbers import parse_numbers


def ok(**kw):
    base = dict(quotes_ok=True, name_ok=True, instruction_flag=False, window_class="in_window", relevance=4)
    base.update(kw)
    return FilterInput(**base)


def test_passes_when_all_rules_hold():
    assert writer_filter(ok()).passed


def test_each_rule_blocks_with_reason():
    assert writer_filter(ok(quotes_ok=False)).reasons == ["quote not found"]
    assert writer_filter(ok(name_ok=False)).reasons == ["name not found"]
    assert writer_filter(ok(instruction_flag=True)).reasons == ["instruction flag"]
    assert writer_filter(ok(window_class="no_date")).reasons == ["no date"]
    assert writer_filter(ok(relevance=2)).reasons == ["low relevance"]
    assert writer_filter(ok(duplicate_of="F1")).reasons == ["duplicate"]
    assert writer_filter(ok(window_class="late", shown_before=True)).reasons == ["late item already shown"]


def test_late_and_background_may_pass():
    assert writer_filter(ok(window_class="late")).passed
    assert writer_filter(ok(window_class="background")).passed
    assert background_over_limit(["background"] * 7 + ["in_window"]) == [5, 6]


def figs(t):
    return frozenset(n.key() for n in parse_numbers(t))


def key(i, text, fig="", d=date(2026, 12, 15), name="rbi"):
    return DupKey(i, name, text, figs(fig), d)


def test_story_copied_by_three_outlets_is_one():
    a = key("F1", "RBI fines HDFC Bank ₹75 lakh for KYC lapses", "₹75 lakh")
    b = key("F2", "HDFC Bank fined ₹75 lakh by RBI for KYC lapses", "₹75 lakh")
    c = key("F3", "RBI fines HDFC Bank Rs 75 lakh for KYC lapses", "Rs 75 lakh")
    dup, _ = find_duplicate(b, [a])
    assert dup and dup.kind == DUPLICATE and dup.other_id == "F1"
    dup, _ = find_duplicate(c, [a, b])
    assert dup and dup.other_id == "F1"


def test_different_figures_are_related_not_duplicate():
    a = key("F1", "RBI fines HDFC Bank ₹75 lakh for KYC lapses", "₹75 lakh")
    b = key("F2", "RBI fines HDFC Bank ₹80 lakh for KYC lapses", "₹80 lakh")
    assert compare(b, a).kind == RELATED
    dup, log = find_duplicate(b, [a])
    assert dup is None and log[0].kind == RELATED


def test_different_name_never_duplicate():
    a = key("F1", "Bank fined for KYC lapses", name="rbi")
    b = key("F2", "Bank fined for KYC lapses", name="mas")
    assert find_duplicate(b, [a])[0] is None


def test_draft_and_final_never_merge():
    a = DupKey("F1", "rbi", "RBI issues draft directions on mule account detection for banks", frozenset(), date(2026, 12, 15), "draft")
    b = DupKey("F2", "rbi", "RBI issues final directions on mule account detection", frozenset(), date(2026, 12, 15), "final")
    assert compare(b, a).kind == RELATED


def test_near_miss_logged():
    a = key("F1", "RBI fines HDFC Bank for KYC lapses in card issuance")
    b = key("F2", "RBI penalises HDFC Bank over KYC lapses in card issuance")
    res = compare(b, a)
    assert 82 <= res.score < 90 and res.kind == NEAR_MISS
    dup, log = find_duplicate(b, [a])
    assert dup is None and log == [res]
