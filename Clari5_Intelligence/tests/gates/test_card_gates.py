from datetime import date

from clari5.gates.cards import CardDraft, FindingView, check_card, fill_values

PAID = "Paid source: for internal purpose only"
BANKS = ["HDFC Bank", "SBI", "Axis Bank"]


def findings():
    return {
        "F1": FindingView(
            "F1",
            quotes=["The Reserve Bank imposed a monetary penalty of ₹75 lakh on HDFC Bank."],
            number_texts=["₹75 lakh"],
            date_texts=["16 December 2026"],
            url="https://www.rbi.org.in/press/1",
            published=date(2026, 12, 16),
            status="final",
        ),
        "F2": FindingView(
            "F2",
            quotes=["The draft directions propose that banks report mule accounts within 6 hours."],
            number_texts=["6 hours"],
            url="https://www.rbi.org.in/draft/2",
            published=date(2026, 12, 15),
            status="draft",
        ),
        "F3": FindingView(
            "F3",
            quotes=["Card fraud losses rose 47% in the region."],
            number_texts=["47%"],
            url="https://www.risk.net/a",
            published=date(2026, 12, 14),
            paid=True,
            preview_only=True,
        ),
    }


def test_good_card_passes_and_values_are_filled():
    card = CardDraft("C1", ["RBI fined HDFC Bank {{value:F1:0}} [F1]."], status_label="Final")
    rep = check_card(card, findings(), [], BANKS)
    assert rep.ok, rep.failures
    assert rep.filled == ["RBI fined HDFC Bank ₹75 lakh ."] or rep.filled[0].startswith("RBI fined HDFC Bank ₹75 lakh")


def test_fill_values_unknown_reference():
    text, errs = fill_values("x {{value:F9:0}}", findings())
    assert errs and "F9" in errs[0]


def test_draft_card_with_labels_passes():
    card = CardDraft("C2", ["RBI proposed in draft directions that banks report mule accounts within 6 hours [F2]."],
                     status_label="Draft")
    assert check_card(card, findings(), [], BANKS).ok


def test_paid_card_needs_labels():
    card = CardDraft("C3", ["Card fraud losses rose 47% [F3]."], labels=[PAID, "Preview only"])
    assert check_card(card, findings(), [], BANKS).ok


def test_allowed_customer_passes():
    card = CardDraft("C4", ["HDFC Bank, a Clari5 customer, was fined {{value:F1:0}} [F1]."])
    assert check_card(card, findings(), ["HDFC Bank"], BANKS).ok
