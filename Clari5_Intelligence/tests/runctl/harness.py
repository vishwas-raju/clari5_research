"""A small saved world for run-control tests: 3 names, a saved web, scripted extraction answers."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from clari5.clock import FixedClock
from clari5.config import load_settings
from clari5.fetch import SavedWebTransport
from clari5.fetch.safety import HostLimiter
from clari5.extraction import ModelResponse
from clari5.register import load_customers, load_profile, load_register
from clari5.rules import load_rules
from clari5.rules.build import prompt_body, prompt_version
from clari5.run.services import Services
from clari5.search import FakeSearch
from clari5.store import Store

ENTRIES = [
    {"id": "rbi", "name": "RBI", "group": "regulators", "pass": "A", "kind": "regulator", "type": "both", "tier": 1,
     "regions": ["India"], "locale": "IN", "source_rank": 1, "aliases": ["Reserve Bank of India"],
     "domains": ["rbi.org.in"], "feeds": ["https://www.rbi.org.in/rss.xml"]},
    {"id": "mas", "name": "MAS", "group": "regulators", "pass": "A", "kind": "regulator", "type": "both", "tier": 1,
     "regions": ["APAC"], "locale": "APAC", "source_rank": 1, "aliases": ["Monetary Authority of Singapore"],
     "domains": ["mas.gov.sg"], "queries": ["MAS fraud"]},
    {"id": "sbi", "name": "SBI", "group": "banks_india_mena", "pass": "B", "kind": "bank", "type": "watchlist", "tier": 1,
     "regions": ["India"], "locale": "IN", "source_rank": 2, "aliases": ["State Bank of India"], "domains": ["sbi.bank.in"],
     "queries": ["SBI fraud"]},
]

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>RBI</title>
<item><title>Directions on mule accounts</title><link>https://www.rbi.org.in/p/1</link><pubDate>Tue, 15 Dec 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""
RBI_PAGE = """<html><head><title>RBI issues directions on mule accounts</title></head><body><article>
<p>The Reserve Bank of India on 15/12/2026 issued final directions on mule accounts to all banks.</p>
<p>Banks shall report suspected mule accounts within six hours. A penalty of up to ₹2.5 crore applies.</p>
</article></body></html>"""
MAS_PAGE = """<html><head><title>MAS consults on scam controls</title></head><body><article>
<p>The Monetary Authority of Singapore on 16 December 2026 issued a consultation paper on shared responsibility for scams.</p>
</article></body></html>"""
SBI_PAGE = """<html><head><title>SBI launches fraud shield</title></head><body><article>
<p>State Bank of India on 17/12/2026 launched a real-time fraud shield for UPI payments.</p>
</article></body></html>"""


def model_answer(claim, quote, date_text, status, category, reason, numbers=()):
    return {"findings": [{"claim": claim, "quotes": [quote], "event_date_text": date_text, "published_date_text": None,
                          "number_texts": list(numbers), "status": status, "category": category, "relevance": 5,
                          "relevance_reason": reason, "asks_reader_to_act": False}]}


ANSWERS = {
    "rbi": model_answer("RBI issued final directions on mule accounts",
                       "The Reserve Bank of India on 15/12/2026 issued final directions on mule accounts to all banks.",
                       "15/12/2026", "final", "regulatory", "direct_regulation", ["₹2.5 crore"]),
    "mas": model_answer("MAS issued a consultation paper on shared responsibility for scams",
                       "The Monetary Authority of Singapore on 16 December 2026 issued a consultation paper on shared responsibility for scams.",
                       "16 December 2026", "draft", "regulatory", "direct_regulation"),
    "sbi": model_answer("SBI launched a real-time fraud shield for UPI payments",
                       "State Bank of India on 17/12/2026 launched a real-time fraud shield for UPI payments.",
                       "17/12/2026", "reported", "top_banks", "bank_initiative"),
}


class ScriptedModel:
    model = "test-model"

    def __init__(self, answers=None, tokens=1000):
        self.answers = answers or ANSWERS
        self.tokens = tokens
        self.calls = []

    def complete(self, req):
        self.calls.append(req)
        a = self.answers.get(req.name_id, {"findings": []})
        return ModelResponse(json.dumps(a), self.tokens, 100, self.model)


def write_world(root: Path) -> Path:
    web = root / "web"
    web.mkdir(parents=True, exist_ok=True)
    (web / "rss.xml").write_text(RSS, encoding="utf-8")
    (web / "rbi.html").write_text(RBI_PAGE, encoding="utf-8")
    (web / "mas.html").write_text(MAS_PAGE, encoding="utf-8")
    (web / "sbi.html").write_text(SBI_PAGE, encoding="utf-8")
    html = {"Content-Type": "text/html"}
    (web / "manifest.json").write_text(json.dumps({
        "https://www.rbi.org.in/rss.xml": {"file": "rss.xml", "headers": {"Content-Type": "application/rss+xml"}},
        "https://www.rbi.org.in/p/1": {"file": "rbi.html", "headers": html},
        "https://www.mas.gov.sg/news/1": {"file": "mas.html", "headers": html},
        "https://sbi.bank.in/news/1": {"file": "sbi.html", "headers": html},
    }), encoding="utf-8")
    (root / "register.yaml").write_text(yaml.safe_dump({"entries": ENTRIES}), encoding="utf-8")
    return root


SEARCH = {
    "MAS fraud": [{"url": "https://www.mas.gov.sg/news/1", "title": "MAS consults"}],
    "SBI fraud": [{"url": "https://sbi.bank.in/news/1", "title": "SBI shield"}],
}


def make_services(tmp_path: Path, clock: FixedClock, extract_model=None, search=None, claude=None, write_phase=None,
                  render_phase=None, store: Store | None = None, lead_phase=None) -> Services:
    world = write_world(tmp_path / "world")
    settings = load_settings(data_dir=tmp_path / "data", vault_dir=tmp_path / "vault", env={})
    settings.ensure_dirs()
    st = store or Store.open(settings, clock)
    return Services(
        settings=settings, clock=clock, store=st, rules=load_rules(), register=load_register(world / "register.yaml"),
        profile=load_profile(), customers=load_customers(), transport=SavedWebTransport(world / "web"),
        limiter=HostLimiter(4, 1, 0), resolver=lambda h: ["93.184.216.34"],
        search=search if search is not None else FakeSearch(SEARCH), extract_model=extract_model or ScriptedModel(), claude=claude,
        prompt_text=prompt_body(), prompt_version=prompt_version(), batch_workers=1, sleep=lambda s: None,
        lead_phase=lead_phase or (lambda svc, key: None), write_phase=write_phase or (lambda svc, key: None), render_phase=render_phase or (lambda svc, key: {}),
        versions={"rules": "test"},
    )


def card_call(title, sentences, fids, **kw):
    a = {"category": "regulatory", "title": title, "what_happened": sentences, "finding_ids": fids,
         "tag": "Pitch-Ready", "confidence": "High"}
    a.update(kw)
    return {"tool": "write_draft_card", "args": a}


def supported(cid, i=0):
    return {"tool": "record_check", "args": {"card_id": cid, "sentence_index": i, "verdict": "supported"}}


def run_week(tmp_path: Path, script: dict, at: str = "2026-12-20T21:00:00", clock: FixedClock | None = None):
    """Run a full scripted week (research, writing, draft render) and return the services."""
    from clari5.claude import ScriptedClaude
    from clari5.claude.steps import run_lead_step, run_writing
    from clari5.render import render_draft
    from clari5.run.controller import RunController
    from clari5.run.lock import RunLock

    clock = clock or FixedClock(at)
    svc = make_services(tmp_path, clock, claude=ScriptedClaude(dict(script)), lead_phase=run_lead_step,
                        write_phase=run_writing, render_phase=render_draft)
    res = RunController(svc, RunLock(svc.settings.lock_path, pid=1, pid_alive=lambda p: False)).start()
    assert res.status == "draft_ready", res
    return svc
