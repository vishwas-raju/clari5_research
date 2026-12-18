from datetime import date

import pytest

from clari5.gates.cards import CardDraft, FindingView, check_card
from clari5.gates.datementions import date_mentions, reading_supported


def test_mentions_and_readings():
    ms = date_mentions("On 15/12/2026, and by 31 March 2027, after March 2025 and Dec 16.")
    assert [m.text.strip(" ,.") for m in ms] == ["15/12/2026", "31 March 2027", "March 2025", "Dec 16"]
    assert (2026, 12, 15) in ms[0].readings and (2027, 3, 31) in ms[1].readings
    assert ms[2].readings == {(2025, 3, None)}


def test_reading_supported_rules():
    allowed = {(2025, 3, 10)}
    assert reading_supported((2025, 3, None), allowed)       # "March 2025"
    assert reading_supported((None, 3, 10), allowed)         # "10 March"
    assert not reading_supported((2025, 3, 11), allowed)     # wrong day
    assert not reading_supported((2026, 3, None), allowed)   # wrong year
    assert not reading_supported((2025, 3, 10), {(2025, 3, None)})  # day invented


def F(**kw):
    base = dict(id="F1", quotes=["Banks must comply with the directions by 31/03/2027."], url="https://x.org/a",
                published=date(2026, 12, 15), event_date=date(2027, 3, 31), status="final")
    base.update(kw)
    return {"F1": FindingView(**base)}


@pytest.mark.parametrize("sentence,ok", [
    ("Banks must comply by 31 March 2027 [F1].", True),
    ("Banks must comply by March 2027 [F1].", True),
    ("The rules were issued on 15 December 2026 [F1].", True),      # published date
    ("Banks must comply by 30 March 2027 [F1].", False),            # invented day
    ("Banks must comply by 31 March 2028 [F1].", False),            # invented year
    ("Banks must comply by 31/03/2027 [F1].", True),
])
def test_card_date_gate(sentence, ok):
    rep = check_card(CardDraft("C1", [sentence], labels=["Final"], status_label="Final"), F(), [], [])
    assert (not [f for f in rep.failures if f.gate in ("date", "number")]) is ok, rep.failures
