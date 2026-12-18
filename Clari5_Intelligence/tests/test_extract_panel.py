"""Reader panel: every model reads every page; Findings merged, best kept (2026-12-14)."""
import json
from datetime import date

from clari5.doctext import DocumentText, TextSpan
from clari5.extraction import Extractor, ModelResponse
from clari5.extraction.panel import ReaderPanel
from clari5.extraction.tiers import Tier

PAGE = ("On 10 December 2026 the regulator fined Bank A for weak mule-account controls. "
        "Bank B launched a new real-time fraud screen. The agency also opened a consultation on scam refunds. "
        "Officials said losses rose sharply this year.")
DOC = DocumentText(PAGE, "News", spans=[TextSpan(0, len(PAGE), None)])


def f(claim, quote, dated=True, rel=4):
    return {"claim": claim, "quotes": [quote], "event_date_text": "10 December 2026" if dated else None,
            "published_date_text": None, "number_texts": [], "status": "final", "category": "regulatory",
            "relevance": rel, "relevance_reason": "direct_fraud_aml", "asks_reader_to_act": False}


class Reader:
    def __init__(self, model, answer, error=""):
        self.model, self.answer, self.error, self.calls = model, answer, error, 0

    def complete(self, req):
        self.calls += 1
        if self.error:
            return ModelResponse("", model=self.model, error=self.error)
        return ModelResponse(json.dumps({"findings": self.answer}), 100, 50, self.model)


class Budget:
    def check(self, kind): pass
    def spend(self, kind, n, check_first=True): pass


class Store:
    def __init__(self): self.logs = []
    def add_usage(self, *a, **k): pass
    def log_usage(self, *a, **k): pass
    def log(self, key, msg, level="info"): self.logs.append(msg)


def extractor(panel):
    from clari5.rules import load_rules
    return Extractor(panel, "PROMPT", "p-1", Store(), Budget(), "2026-12-13", load_rules())


def _reason():
    from clari5.rules import load_rules
    return load_rules().relevance_reasons[0]


def F(*a, **k):
    x = f(*a, **k); x["relevance_reason"] = _reason(); return x


def test_merge_drops_duplicates_ranks_and_records_reader():
    a = Reader("muse", [F("Regulator fined Bank A", "the regulator fined Bank A for weak mule-account controls"),
                        F("Losses rose", "Officials said losses rose sharply this year", dated=False)])
    b = Reader("glm", [F("Bank A fined", "the regulator fined Bank A for weak mule-account controls"),    # duplicate
                       F("Bank B screen", "Bank B launched a new real-time fraud screen"),
                       F("Made up", "this sentence is not on the page")])
    panel = ReaderPanel([Tier(a, "muse"), Tier(b, "glm")])
    out = extractor(panel).extract(DOC, "rbi", "RBI", [], date(2026, 12, 6), date(2026, 12, 13))
    claims = [x.claim for x in out.findings]
    assert out.code == "found" and a.calls == 1 and b.calls == 1
    assert claims == ["Regulator fined Bank A", "Bank B screen", "Losses rose", "Made up"]  # exact+dated first
    assert out.sources == ["muse", "glm", "muse", "glm"]


def test_keeps_the_best_five():
    quotes = [s.strip() for s in PAGE.split(".") if s.strip()]
    many = [F(f"claim {i}", quotes[i % len(quotes)][:20 + i]) for i in range(4)]
    more = [F(f"other {i}", q, dated=False) for i, q in enumerate(["Bank B launched", "The agency also opened",
                                                                  "Officials said losses"])]
    panel = ReaderPanel([Tier(Reader("a", many), "a"), Tier(Reader("b", more), "b")])
    ex = extractor(panel)
    out = ex.extract(DOC, "rbi", "RBI", [], date(2026, 12, 6), date(2026, 12, 13))
    assert len(out.findings) == 5 and out.trimmed >= 1 and any("kept the best 5" in m for m in ex.store.logs)


def test_rate_limited_reader_closes_and_haiku_reads_when_all_fail():
    a = Reader("muse:free", [], error="RateLimitError: 429 free-models-per-day")
    b = Reader("glm", [], error="APIConnectionError: reset")
    h = Reader("claude-haiku", [F("Bank B screen", "Bank B launched a new real-time fraud screen")])
    panel = ReaderPanel([Tier(a, "muse"), Tier(b, "glm")], Tier(h, "haiku"))
    out = extractor(panel).extract(DOC, "rbi", "RBI", [], date(2026, 12, 6), date(2026, 12, 13))
    assert out.code == "found" and out.sources == ["claude-haiku"]
    assert panel.readers[0].closed and not panel.readers[1].closed
    extractor(panel).extract(DOC, "rbi", "RBI", [], date(2026, 12, 6), date(2026, 12, 13))
    assert a.calls == 1                      # closed for the rest of the run


def test_paid_reader_stops_at_budget():
    paid = Reader("muse", [F("Bank B screen", "Bank B launched a new real-time fraud screen")])
    panel = ReaderPanel([Tier(paid, "muse paid", budget_usd=0.0001, price_in=1e-6, price_out=1e-6)])
    ex = extractor(panel)
    ex.extract(DOC, "rbi", "RBI", [], date(2026, 12, 6), date(2026, 12, 13))
    assert panel.readers[0].closed.startswith("budget")


def test_page_metadata_date_is_read():
    from clari5.parse import parse_html
    html = ('<html><head><title>T</title><meta property="article:published_time" content="2026-12-10T08:00:00Z">'
            '</head><body><article><p>' + PAGE + ' ' * 10 + PAGE + '</p></article></body></html>').encode()
    assert parse_html(html, "https://example.org/a").published == "2026-12-10"
    assert parse_html(b"<html><body><p>no date here at all, just text that is long enough to keep.</p></body></html>").published == ""
