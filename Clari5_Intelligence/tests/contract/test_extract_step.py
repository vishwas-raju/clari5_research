import json
from datetime import date

import pytest

from clari5.doctext import DocumentText
from clari5.extraction import Extractor, ModelResponse
from clari5.register import load_register
from clari5.rules import load_rules
from clari5.rules.build import prompt_body, prompt_version
from clari5.run.budget import Budget
from clari5.run.extract_step import ExtractContext, process_document

WS, WE = date(2026, 12, 13), date(2026, 12, 20)
PAGE = DocumentText(
    "The Reserve Bank of India (RBI) on 15/12/2026 issued final directions on mule accounts. "
    "Banks shall report mule accounts within six hours. A penalty of ₹2.5 crore applies.",
    title="RBI directions on mule accounts",
)


def F(**kw):
    f = {"claim": "RBI issued final directions on mule accounts", "quotes": ["RBI) on 15/12/2026 issued final directions on mule accounts"],
         "event_date_text": "15/12/2026", "published_date_text": None, "number_texts": ["₹2.5 crore"], "status": "final",
         "category": "regulatory", "relevance": 5, "relevance_reason": "direct_regulation", "asks_reader_to_act": False}
    f.update(kw)
    return f


class Scripted:
    model = "test-model"

    def __init__(self, *answers):
        self.answers = list(answers)

    def complete(self, req):
        return ModelResponse(json.dumps(self.answers.pop(0)), 10, 10, self.model)


@pytest.fixture
def ctx_factory(store):
    store.create_run("2026-12-20", WS, WE, "t", {})
    budget = Budget(store, "2026-12-20", load_rules().caps)

    def make(*answers):
        ex = Extractor(Scripted(*answers), prompt_body(), prompt_version(), store, budget, "2026-12-20")
        return ExtractContext(store, ex, "2026-12-20", WS, WE, load_rules(), ["rbi.org.in"], [])
    return make


RBI = load_register().by_id("rbi")


def test_good_finding_goes_to_writer(ctx_factory, store):
    out = process_document(ctx_factory({"findings": [F()]}), RBI, PAGE, "h" * 64, "https://www.rbi.org.in/p/1")
    assert out.code == "found"
    f = store.get_finding(out.finding_ids[0])
    assert f["state"] == "to_writer", f["reason"]
    assert f["event_date"] == "2026-12-15" and f["source_rank"] == 1
    assert f["numbers"][0]["value"] == 25_000_000
    q = f["quotes"][0]
    assert PAGE.text[q["start"]:q["end"]] == "RBI) on 15/12/2026 issued final directions on mule accounts"


def test_quote_fixed_on_retry(ctx_factory, store):
    bad = F(quotes=["RBI issued final directions on mule accounts"])
    good = F()
    out = process_document(ctx_factory({"findings": [bad]}, {"findings": [good]}), RBI, PAGE, "h" * 64, "https://www.rbi.org.in/p/1")
    assert len(out.finding_ids) == 1


def test_quote_not_found_twice_rejected(ctx_factory, store):
    bad = F(quotes=["RBI issued draft directions"])
    out = process_document(ctx_factory({"findings": [bad]}, {"findings": [bad]}), RBI, PAGE, "h" * 64, "https://www.rbi.org.in/p/1")
    assert out.code == "quote_not_found" and out.finding_ids == []
    assert out.detail.startswith("quote part not found")
    assert any("Finding rejected" in e["message"] for e in store.events("2026-12-20"))


def test_low_relevance_and_name_and_instruction_stay_in_store(ctx_factory, store):
    out = process_document(ctx_factory({"findings": [
        F(relevance=1, relevance_reason="low_fit"),
        F(quotes=["Banks shall report mule accounts within six hours."], claim="Banks must report mule accounts"),
        F(asks_reader_to_act=True, quotes=["A penalty of ₹2.5 crore applies."], claim="Penalty applies"),
    ]}), RBI, PAGE, "h" * 64, "https://www.rbi.org.in/p/1")
    rows = [store.get_finding(i) for i in out.finding_ids]
    assert rows[0]["state"] == "store_only" and "low relevance" in rows[0]["reason"]
    # title contains "RBI", so the name check passes via the page title
    assert rows[1]["state"] == "to_writer"
    assert rows[2]["state"] == "store_only" and rows[2]["instruction_flag"] is True


def test_number_not_in_page_dropped(ctx_factory, store):
    out = process_document(ctx_factory({"findings": [F(number_texts=["₹9 crore"])]}), RBI, PAGE, "h" * 64, "https://www.rbi.org.in/p/1")
    assert store.get_finding(out.finding_ids[0])["number_texts"] == []


def test_duplicate_joins_first_finding(ctx_factory, store):
    process_document(ctx_factory({"findings": [F()]}), RBI, PAGE, "a" * 64, "https://www.rbi.org.in/p/1")
    out = process_document(ctx_factory({"findings": [F()]}), RBI, PAGE, "a" * 64, "https://www.finextra.com/n/1")
    dup = store.get_finding(out.finding_ids[0])
    assert dup["state"] == "duplicate" and dup["duplicate_of"] == "F1"
    assert store.get_finding("F1")["sources"][0]["url"] == "https://www.finextra.com/n/1"


def test_no_findings(ctx_factory, store):
    assert process_document(ctx_factory({"findings": []}), RBI, PAGE, "h" * 64, "https://www.rbi.org.in/p/1").code == "no_new_items"
