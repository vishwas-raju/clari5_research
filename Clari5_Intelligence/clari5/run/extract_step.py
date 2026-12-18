"""One document -> Findings in the Store (architecture spec §7 Extraction pipeline).

The extraction model extracts -> quote match (one retry, then reject) -> name, date, number, instruction,
duplicate and relevance checks -> Finding stored as ``to_writer`` or ``store_only`` with the reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from clari5.doctext import DocumentText
from clari5.gates.dates import classify, parse_date
from clari5.gates.filter import DupKey, FilterInput, find_duplicate, writer_filter
from clari5.gates.names import looks_like_instruction, name_found, source_info
from clari5.gates.numbers import parse_numbers
from clari5.gates.quotes import QuoteMatcher, normalise_text
from clari5.extraction import Extractor, ExtractedFinding
from clari5.register import RegisterEntry
from clari5.rules import Rules


@dataclass
class ExtractContext:
    store: object
    extractor: Extractor
    run_key: str
    window_start: date
    window_end: date
    rules: Rules
    regulator_domains: list[str]
    analyst_domains: list[str]
    batch_id: str = ""
    uncertain_floor: date | None = None  # a Finding with an uncertain date before this is ignored


@dataclass
class PageOutcome:
    code: str
    finding_ids: list[str] = field(default_factory=list)
    rejected: int = 0
    detail: str = ""


def _match_all(matcher: QuoteMatcher, f: ExtractedFinding):
    matches = [matcher.match(q) for q in f.quotes]
    bad = [m for m in matches if not m.ok]
    return matches, bad


def _dup_key(fid: str, name_id: str, title: str, claim: str, numbers: list[dict], event: str | None,
             status: str) -> DupKey:
    figs = frozenset((round(n["value"], 6), n["unit"], n["currency"]) for n in numbers)
    return DupKey(fid, name_id, f"{title} {claim}", figs, date.fromisoformat(event) if event else None, status)


def process_document(
    ctx: ExtractContext,
    entry: RegisterEntry,
    doc: DocumentText,
    snapshot_hash: str,
    url: str,
    *,
    paid: bool = False,
    preview_only: bool = False,
    published_hint: str | None = None,
    source_kind: str = "page",
) -> PageOutcome:
    store, r = ctx.store, ctx.rules
    out = ctx.extractor.extract(doc, entry.id, entry.name, entry.aliases, ctx.window_start, ctx.window_end)
    if out.code != "found":
        return PageOutcome(out.code, detail=out.detail)

    matcher = QuoteMatcher(doc)
    outcome = PageOutcome("found")
    since = (ctx.window_end - timedelta(days=r.duplicate.lookback_days)).isoformat()
    for n, f in enumerate(out.findings):
        matches, bad = _match_all(matcher, f)
        if bad:
            fixed = ctx.extractor.retry_quote(out.messages, doc, entry.id, f, bad[0].quote, n)
            if fixed is not None:
                f = fixed
                matches, bad = _match_all(matcher, f)
        if bad:
            outcome.rejected += 1
            outcome.detail = bad[0].reason
            store.log(ctx.run_key, f"{entry.id}: Finding rejected, {bad[0].reason} ({url})", "warning")
            continue

        quotes = [{"text": m.quote, "snapshot": snapshot_hash, "start": m.start, "end": m.end, "page": m.page,
                   "parts": [[p.start, p.end] for p in m.parts]} for m in matches]

        # dates: the model copied the text; code parses it with the source's locale
        ev = parse_date(f.event_date_text, entry.locale, r)
        pub = parse_date(f.published_date_text or published_hint, entry.locale, r)
        wc = classify(ev.value, pub.value, ctx.window_start, ctx.window_end, r)

        # numbers: keep only number texts that are really in the page
        norm_doc = matcher.norm.text
        number_texts = [t for t in f.number_texts if t.strip() and normalise_text(t) in norm_doc]
        numbers = [{"text": p.text, "value": p.value, "unit": p.unit, "currency": p.currency}
                   for t in number_texts for p in parse_numbers(t)]

        info = source_info(url, entry.kind, entry.domains, ctx.regulator_domains, ctx.analyst_domains, r)
        category, reason = f.category, f.relevance_reason
        if source_kind == "kev" or entry.kev:
            category, reason = "fraud_trends", "vulnerability"

        # topic leads have no named organisation to pin; every other name must be in a quote or the title
        name_ok = entry.kind == "lead" or name_found(entry.all_names, f.quotes, doc.title)
        flagged = f.asks_reader_to_act or looks_like_instruction(f.claim, *f.quotes, rules=r)

        # duplicates: this run and the last 31 days
        status = f.status
        cand = _dup_key("new", entry.id, doc.title, f.claim, numbers, ev.value.isoformat() if ev.value else None, status)
        earlier = [_dup_key(e["id"], e["name_id"], e["title"], e["claim"], e["numbers"], e["event_date"], e["status"])
                   for e in store.findings_for_dupes(entry.id, since)]
        dup, near = find_duplicate(cand, earlier, r)

        if ctx.uncertain_floor and (ev.uncertain or pub.uncertain) and any(
                d and d < ctx.uncertain_floor for d in (ev.value, pub.value)):
            store.log(ctx.run_key, f"{entry.id}: Finding ignored, uncertain date before "
                                   f"{ctx.uncertain_floor.isoformat()}: {(f.event_date_text or f.published_date_text or '')[:60]!r} ({url})")
            outcome.rejected += 1
            continue

        flt = writer_filter(FilterInput(True, name_ok, flagged, wc.klass, f.relevance,
                                        dup.other_id if dup else None), r)
        state = "duplicate" if dup else ("to_writer" if flt.passed else "store_only")
        fid = store.add_finding({
            "run_key": ctx.run_key, "batch_id": ctx.batch_id, "name_id": entry.id, "name": entry.name,
            "category": category, "regions": entry.regions, "vertical": "Banking", "title": doc.title,
            "claim": f.claim, "quotes": quotes, "url": url, "snapshot_hash": snapshot_hash,
            "event_date_text": f.event_date_text, "published_text": f.published_date_text or published_hint,
            "event_date": ev.value, "published_date": pub.value,
            "date_uncertain": ev.uncertain or pub.uncertain, "window_class": wc.klass, "deadline": wc.deadline,
            "number_texts": number_texts, "numbers": numbers, "status": status, "source_rank": info.rank,
            "vendor_claim": info.vendor_claim, "analyst_view": info.analyst_view, "paid": paid or info.paid,
            "preview_only": preview_only, "relevance": f.relevance, "relevance_reason": reason,
            "instruction_flag": flagged, "result_code": "duplicate" if dup else ("no_date" if wc.klass == "no_date" else "found"),
            "extracted_by": out.sources[n] if n < len(out.sources) else ctx.extractor.client.model, "prompt_version": ctx.extractor.prompt_version,
            "state": state, "reason": flt.reason, "duplicate_of": dup.other_id if dup else None,
        })
        if dup:
            other = store.get_finding(dup.other_id)
            store.update_finding(dup.other_id, sources=[*other["sources"], {"url": url, "finding": fid}])
            store.add_dup_log(ctx.run_key, fid, dup.other_id, "duplicate", dup.score)
        for nm in near:
            store.add_dup_log(ctx.run_key, fid, nm.other_id, nm.kind, nm.score)
        outcome.finding_ids.append(fid)
    if not outcome.finding_ids:
        outcome.code = "quote_not_found" if outcome.rejected else "no_new_items"
    return outcome
