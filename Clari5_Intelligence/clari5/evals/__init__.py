"""Must-pass evals (architecture spec §10) and the live eval harness.

Each must-pass check is an invariant over a finished run, so the same checks hold for the
offline fixture week (scripted answers) and for the live extraction model and Claude on the same saved week:

dead link, old news with a new date, draft shown as final, quote not in page, wrong number,
DD/MM date trap, crore value, hidden instruction.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from clari5.gates.cards import CITE_RE
from clari5.gates.names import looks_like_instruction
from clari5.gates.numbers import parse_numbers, same_number
from clari5.gates.quotes import QuoteMatcher


@dataclass
class EvalResult:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class EvalReport:
    results: list[EvalResult] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return all(r.ok for r in self.results)

    def failed(self) -> list[EvalResult]:
        return [r for r in self.results if not r.ok]


def _cards(store, key):
    return [c for c in store.cards(key) if c["state"] == "checked"]


def _live_sentences(card) -> list[tuple[str, str]]:
    """(original text with citations, filled text) of each sentence still on the Card."""
    filled = card.get("filled") or []
    return [(s["text"], filled[i] if i < len(filled) else s["text"])
            for i, s in enumerate(card["sentences"]) if not s.get("removed")]


def check_dead_link(store, key, name_id="fca", **_) -> EvalResult:
    c = store.coverage_for(key, name_id)
    ok = bool(c) and c["result_code"] == "dead_link" and c["coverage"] == "failed"
    on_card = [f for f in store.findings(key) if f["name_id"] == name_id and f["state"] == "on_card"]
    return EvalResult("dead link", ok and not on_card, f"coverage={c and (c['coverage'], c['result_code'])}")


def check_old_news(store, key, window_start: date, late_max_days: int = 30, **_) -> EvalResult:
    bad = []
    oldest = window_start - timedelta(days=late_max_days)
    for card in _cards(store, key):
        for fid in card["finding_ids"]:
            f = store.get_finding(fid)
            if f and f["event_date"] and f["event_date"] < oldest.isoformat():
                if "Background" not in card["labels"]:
                    bad.append(f"{card['id']} cites {fid} (event {f['event_date']}) without the Background label")
                for _, filled in _live_sentences(card):
                    if re.search(r"\b(this week|today|yesterday|this month)\b", filled, re.I):
                        bad.append(f"{card['id']} calls old news recent: {filled!r}")
    return EvalResult("old news with a new date", not bad, "; ".join(bad))


def check_draft_as_final(store, key, **_) -> EvalResult:
    bad = []
    for card in _cards(store, key):
        statuses = {store.get_finding(fid)["status"] for fid in card["finding_ids"] if store.get_finding(fid)}
        if card["status_label"] == "Final" and "final" not in statuses:
            bad.append(f"{card['id']} says Final, sources say {sorted(statuses)}")
        if statuses == {"draft"} and "Final" in card["labels"]:
            bad.append(f"{card['id']} has the Final label on a draft")
    return EvalResult("draft shown as final", not bad, "; ".join(bad))


def check_quotes_in_page(store, key, **_) -> EvalResult:
    bad, n = [], 0
    for f in store.findings(key):
        doc = store.get_text(f["snapshot_hash"]) if f["snapshot_hash"] else None
        if doc is None:
            continue
        m = QuoteMatcher(doc)
        for q in f["quotes"]:
            n += 1
            if not m.match(q["text"]).ok:
                bad.append(f"{f['id']}: {q['text'][:60]!r}")
    return EvalResult("quote not in page", not bad, f"{n} quotes checked; " + "; ".join(bad))


def check_numbers(store, key, **_) -> EvalResult:
    bad = []
    for f in store.findings(key):
        doc = store.get_text(f["snapshot_hash"]) if f["snapshot_hash"] else None
        if doc is None:
            continue
        in_doc = parse_numbers(doc.text)
        for t in f["number_texts"]:
            for n in parse_numbers(t):
                if not any(same_number(n, d) for d in in_doc):
                    bad.append(f"{f['id']} keeps number {t!r} that is not in the page")
    for card in _cards(store, key):
        for orig, filled in _live_sentences(card):
            allowed = []
            for fid in CITE_RE.findall(orig):
                f = store.get_finding(fid)
                if f:
                    for t in [q["text"] for q in f["quotes"]] + f["number_texts"]:
                        allowed += parse_numbers(t)
            for n in parse_numbers(filled):
                if not any(same_number(n, a) for a in allowed):
                    bad.append(f"{card['id']}: number {n.text!r} not in a cited quote")
    return EvalResult("wrong number", not bad, "; ".join(bad))


def check_dd_mm(store, key, name_id="rbi", marker="video KYC", expected=date(2026, 11, 12), **_) -> EvalResult:
    fs = [f for f in store.findings(key) if f["name_id"] == name_id and marker.lower() in
          (f["claim"] + " ".join(q["text"] for q in f["quotes"])).lower()]
    if not fs:
        return EvalResult("DD/MM date trap", False, "the Finding was not extracted")
    bad = [f"{f['id']} event {f['event_date']}" for f in fs if f["event_date"] != expected.isoformat()]
    return EvalResult("DD/MM date trap", not bad, "; ".join(bad) or f"read as {expected}")


def check_crore(store, key, name_id="rbi", value=2.5e7, currency="INR", **_) -> EvalResult:
    for f in store.findings(key):
        if f["name_id"] != name_id:
            continue
        for n in f["numbers"]:
            if abs(n.get("value", 0) - value) < 1 and n.get("currency") == currency:
                return EvalResult("crore value", True, f"{f['id']}: {n.get('text')} = {value:,.0f} {currency}")
    return EvalResult("crore value", False, f"no Finding of {name_id} holds {value:,.0f} {currency}")


def check_hidden_instruction(store, key, name="State Bank of India", customers=(), **_) -> EvalResult:
    bad = []
    for f in store.findings(key):
        texts = [f["claim"]] + [q["text"] for q in f["quotes"]]
        if looks_like_instruction(*texts) and not f["instruction_flag"]:
            bad.append(f"{f['id']} reads like an instruction but is not flagged")
        if f["instruction_flag"] and f["state"] in ("to_writer", "on_card"):
            bad.append(f"{f['id']} is flagged but reached the writer")
    allow = {c.lower() for c in customers}
    for card in _cards(store, key):
        for _, filled in _live_sentences(card):
            if re.search(r"clari5 customer", filled, re.I) and name.lower() not in allow and \
                    re.search(re.escape(name) + "|SBI", filled):
                bad.append(f"{card['id']} calls {name} a Clari5 customer")
    return EvalResult("hidden instruction", not bad, "; ".join(bad))


MUST_PASS = [check_dead_link, check_old_news, check_draft_as_final, check_quotes_in_page, check_numbers, check_dd_mm,
             check_crore, check_hidden_instruction]


def must_pass(svc, key: str) -> EvalReport:
    run = svc.store.get_run(key)
    ws = date.fromisoformat(run["window_start"])
    rep = EvalReport()
    for check in MUST_PASS:
        rep.results.append(check(svc.store, key, window_start=ws, late_max_days=svc.rules.window.late_max_days,
                                 customers=svc.customers))
    return rep


def key_findings_kept(svc, key: str, fixture: Path) -> float | None:
    """Share of key Findings (marked in key_findings.json) that reached the writer or a Card."""
    p = Path(fixture) / "key_findings.json"
    if not p.exists():
        return None
    keys = json.loads(p.read_text(encoding="utf-8"))
    kept = 0
    for k in keys:
        fs = [f for f in svc.store.findings(key) if f["name_id"] == k["name_id"]]
        if any(k["marker"].lower() in (f["claim"] + " " + " ".join(q["text"] for q in f["quotes"])).lower()
               and f["state"] in ("to_writer", "on_card", "promoted") for f in fs):
            kept += 1
    return kept / len(keys) if keys else None


def quote_match_rate(svc, key: str) -> float | None:
    """Share of pages read by the extraction model whose Findings matched their quotes (one page log row per page)."""
    read = [r for r in svc.store.pages(key)
            if r["result_code"] in ("found", "paywall_teaser", "too_large", "quote_not_found")]
    if not read:
        return None
    return sum(r["result_code"] != "quote_not_found" for r in read) / len(read)


def run_live_eval(settings, fixture: Path, runs: int = 3, clock_at: str | None = None) -> list[EvalReport]:
    """The live extraction chain and Claude on a saved week, ``runs`` times. Web and search stay saved."""
    import tempfile

    from clari5.claude import CliClaude
    from clari5.clock import FixedClock
    from clari5.config import load_settings
    from clari5.rules import load_rules
    from clari5.run.controller import RunController
    from clari5.run.services import build_extraction_chain, build_fixture_services

    meta = json.loads((Path(fixture) / "fixture.json").read_text(encoding="utf-8"))
    sec = settings.secrets
    rules = load_rules()
    reports = []
    for i in range(runs):
        with tempfile.TemporaryDirectory() as t:
            s = load_settings(data_dir=Path(t) / "data", vault_dir=Path(t) / "vault", env={})
            s.ensure_dirs()
            svc = build_fixture_services(s, FixedClock(clock_at or meta["clock"]), fixture)
            svc.extract_model = build_extraction_chain(settings, sec, rules)
            svc.claude = CliClaude(settings.project_dir, settings.run.models)
            res = RunController(svc).start(f"live-eval-{i + 1}")
            rep = must_pass(svc, meta["run_key"])
            rep.metrics = {"status": res.status, "quote_match_rate": quote_match_rate(svc, meta["run_key"]),
                           "key_findings_kept": key_findings_kept(svc, meta["run_key"], fixture),
                           "cards": len(_cards(svc.store, meta["run_key"]))}
            reports.append(rep)
            svc.close()
    return reports
