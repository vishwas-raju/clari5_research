"""The run controller (architecture spec §6, §8).

Makes the run and its batches, holds the lock, calls every step, applies caps and the cut-off,
and resumes. No model plans the work: batches come from the register.
"""

from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from clari5.fetch import CapReached, Fetcher, FetchResult
from clari5.fetch.safety import host_of
from clari5.parse import parse_html, parse_metadata_text
from clari5.register import BATCH_SIZE, PASS_ORDER, RegisterEntry
from clari5.run.budget import Budget
from clari5.run.extract_step import ExtractContext, process_document
from clari5.run.lock import RunLock
from clari5.run.services import Services
from clari5.run.window import compute_window, cutoff_time, run_key_for
from clari5.search import Candidate, SearchError, SearchUnavailable

# After this many names in a row lose their search to SearchError, search is turned off for the run
# (the provider is down), so the rest of the run does not wait out retries for every name.
SEARCH_ERRORS_BEFORE_OFF = 5
from clari5.search.sources import (
    KEV_URL, crossref_url, listing_new_items, oldest_useful, openalex_url, read_crossref, read_feed, read_kev,
    read_openalex,
)

STOP_RESEARCH_CAPS = ("kimi_tokens", "fetches")


@dataclass
class StartResult:
    status: str                  # locked | done | stopped | draft_ready | waiting_for_writer | nothing_to_do
    run_key: str = ""
    detail: str = ""
    takeover: bool = False
    outputs: dict = field(default_factory=dict)


def lead_entry(topic: str) -> RegisterEntry:
    """Leads are topic-level, not about one named organisation."""
    slug = topic.lower().replace(" ", "_")
    return RegisterEntry(id=f"lead-{slug}", name=topic, group="leads", **{"pass": "A"}, kind="lead", type="source",
                         tier=1, regions=["Global"], locale="UNKNOWN", source_rank=3)


class RunController:
    def __init__(self, svc: Services, lock: RunLock | None = None):
        self.svc = svc
        self.store = svc.store
        self.rules = svc.rules
        self.clock = svc.clock
        self.lock = lock or RunLock(svc.settings.lock_path)
        self._stop = threading.Event()
        self._stop_why = ""
        self._search_off = False
        self._search_errors = 0  # names in a row whose search failed with SearchError

    # ---- entry points ------------------------------------------------------------
    def start(self, started_by: str = "scheduler", prerun: list | None = None, run_key: date | None = None,
              reread_failed: bool = False) -> StartResult:
        now = self.clock.now()
        rk = run_key or run_key_for(now, self.svc.settings.run.schedule.run_weekday)
        key = rk.isoformat()
        lk = self.lock.acquire(key, now.isoformat(timespec="seconds"))
        if not lk.acquired:
            self.store.log(key, f"live lock held by pid {lk.holder.get('pid')} since {lk.holder.get('started_at')}; exit")
            return StartResult("locked", key, f"live lock held by pid {lk.holder.get('pid')}")
        try:
            if lk.takeover:
                self.store.log(key, f"took over a stale lock from pid {lk.holder.get('pid')} "
                                    f"(started {lk.holder.get('started_at')})", "warning")
            run = self.store.get_run(key)
            if reread_failed and run and run["state"] != "draft_ready":
                self.reread_failed(key)
            res = self._run(rk, started_by, prerun or [])
            res.takeover = lk.takeover
            return res
        finally:
            self.lock.release()

    def resume(self, started_by: str = "resume", prerun: list | None = None, run_key: date | None = None,
               reread_failed: bool = False) -> StartResult:
        return self.start(started_by, prerun, run_key, reread_failed)

    # ---- the run -----------------------------------------------------------------------
    def _run(self, rk: date, started_by: str, prerun: list) -> StartResult:
        key = rk.isoformat()
        run = self.store.get_run(key)
        if run and run["state"] == "draft_ready":
            self.store.log(key, f"{started_by}: run is done; nothing to do")
            return StartResult("done", key, "run is done")

        effects = {getattr(c, "effect", "") for c in prerun if not getattr(c, "ok", True)}
        if "stop" in effects:
            if run:
                self.store.merge_run_json(key, "prerun", {"failed": [c.name for c in prerun if not c.ok]})
            self.store.log(key, "pre-run check failed: run stops before research", "error")
            return StartResult("stopped", key, "pre-run check failed")

        if run is None:
            last = self.store.last_successful_run(key)
            last_end = date.fromisoformat(last["window_end"]) if last else None
            w = self.rules.window
            ws, we = compute_window(rk, last_end, w.days, w.max_catchup_days)
            run = self.store.create_run(key, ws, we, started_by, self.svc.versions)
            self.store.log(key, f"run created by {started_by}; window {ws} to {we} frozen")
        else:
            self.store.log(key, f"{started_by}: resuming run in state {run['state']} with the frozen window")
        if prerun:
            self.store.update("runs", {"run_key": key}, {"prerun": [
                {"name": c.name, "ok": c.ok, "reason": c.reason, "effect": c.effect} for c in prerun]})
        if "no_search" in effects:
            self._search_off = True
            self.store.merge_run_json(key, "notes", {"search_unavailable": True})
        writer_waits = "writer_waits" in effects or self.svc.claude is None

        t0 = time.monotonic()
        if run["state"] in ("research", "stopped"):
            self.store.set_run_state(key, "research")
            self._research(run)
            self.store.set_run_state(key, "writing")
        self.store.add_usage(key, elapsed_seconds=int(time.monotonic() - t0))

        if writer_waits:
            self.store.set_run_state(key, "waiting_for_writer")
            self.store.merge_run_json(key, "notes", {"writer_waits": True})
            self.store.log(key, "writing waits for a person (Claude not available)", "warning")
            return StartResult("waiting_for_writer", key)

        return self.write_and_render(key)

    def write_and_render(self, key: str) -> StartResult:
        self.store.set_run_state(key, "writing")
        if self.svc.write_phase:
            self.svc.write_phase(self.svc, key)
        outputs = {}
        if self.svc.render_phase:
            outputs = self.svc.render_phase(self.svc, key) or {}
        self.store.set_run_state(key, "draft_ready", finished=True)
        self.store.log(key, "draft ready")
        return StartResult("draft_ready", key, outputs=outputs)

    # ---- research -------------------------------------------------------------------------
    def _research(self, run: dict) -> None:
        self._research_setup(run)
        self._research_batches(run)

    def _research_setup(self, run: dict) -> None:
        key = run["run_key"]
        ws, we = date.fromisoformat(run["window_start"]), date.fromisoformat(run["window_end"])
        budget = Budget(self.store, key, self.rules.caps)
        fetcher = Fetcher(self.svc.transport, self.store, self.svc.limiter, self.svc.resolver,
                          self.svc.settings.run.user_agent, self.rules, sleep=self.svc.sleep or time.sleep,
                          on_fetch=budget.fetch_hook(), retries=self.svc.settings.run.research.fetch_retries,
                          refused_skip_days=self.svc.settings.run.research.refused_skip_days)
        ctx = None
        if self.svc.extract_model is not None:
            from clari5.extraction import Extractor

            if hasattr(self.svc.extract_model, "log"):
                self.svc.extract_model.log = lambda msg: self.store.log(key, msg, "warning")
            if hasattr(self.svc.extract_model, "start_run"):
                self.svc.extract_model.start_run(self.store, key)
            tiers = getattr(self.svc.extract_model, "tiers", None)
            if tiers and all(t.budget_usd is None and t.model == "claude-haiku" for t in tiers):
                self.store.log(key, "no OpenRouter key or EXTRACT_PROVIDER=claude-haiku; Claude Haiku extracts", "warning")

            ctx = ExtractContext(self.store, Extractor(self.svc.extract_model, self.svc.prompt_text, self.svc.prompt_version,
                                                           self.store, budget, key, self.rules),
                                 key, ws, we, self.rules, self.svc.regulator_domains, self.svc.analyst_domains,
                                 uncertain_floor=date.fromisoformat(self.svc.settings.run.research.uncertain_date_floor))
        self._ctx = (budget, fetcher, ctx, ws, we)

    def _research_batches(self, run: dict) -> None:
        key = run["run_key"]
        budget, fetcher, ctx, ws, we = self._ctx
        cutoff = cutoff_time(date.fromisoformat(key), self.svc.settings.run.schedule.research_cutoff,
                             self.clock.now().tzinfo)
        self._cutoff = cutoff

        notes = run.get("notes") or {}
        if not notes.get("lead_done"):
            self._lead_step(key)
        self._ensure_batches(run)

        for p in PASS_ORDER:
            batches = [b for b in self.store.batches(key) if b["pass"] == p and b["state"] != "Done"]
            if p == "A":
                lead_names = [lead_entry(t) for t in self.rules.lead_topics]
                self._process_leads(key, lead_names)
            if self._stop.is_set():
                for b in batches:
                    self._stop_batch(key, b)
                continue
            if self.svc.batch_workers > 1:
                with cf.ThreadPoolExecutor(self.svc.batch_workers) as pool:
                    list(pool.map(lambda b: self._run_batch(key, b), batches))
            else:
                for b in batches:
                    self._run_batch(key, b)

        incomplete = [b["id"] for b in self.store.batches(key) if b["pass"] == "A" and b["state"] != "Done"]
        self.store.merge_run_json(key, "notes", {"incomplete_regulator_batches": incomplete,
                                                 "stopped_because": self._stop_why})

    def _ensure_batches(self, run: dict) -> None:
        key = run["run_key"]
        if self.store.batches(key):
            return
        due = self.svc.register.due(date.fromisoformat(key))
        groups: dict[tuple[str, str], list[RegisterEntry]] = {}
        for e in due:
            groups.setdefault((e.pass_, e.group), []).append(e)
        for (p, g), entries in sorted(groups.items()):
            for i in range(0, len(entries), BATCH_SIZE):
                chunk = entries[i:i + BATCH_SIZE]
                record = {
                    "window": [run["window_start"], run["window_end"]],
                    "names": {e.id: {"name": e.name, "aliases": e.aliases, "domains": e.domains, "feeds": e.feeds,
                                     "listing_pages": e.listing_pages,
                                     "queries": e.search_queries(self.svc.settings.run.search.queries_per_name)}
                              for e in chunk},
                    "limits": {"pages_per_name": self.rules.limits.pages_per_name},
                }
                self.store.add_batch({"id": f"{key}:{g}:{i // BATCH_SIZE + 1}", "run_key": key, "pass": p, "grp": g,
                                      "seq": i // BATCH_SIZE + 1, "names": [e.id for e in chunk], "record": record,
                                      "state": "Waiting"})
        self.store.log(key, f"{len(self.store.batches(key))} batches for {len(due)} due names")

    def _past_cutoff(self) -> bool:
        return self.clock.now() >= self._cutoff

    def _stop_batch(self, key: str, b: dict) -> None:
        for nid in b["names"]:
            if not self.store.coverage_for(key, nid):
                self.store.set_coverage(key, nid, "cap_reached", self.rules.coverage_for("cap_reached"),
                                        detail=self._stop_why)
        self.store.set_batch_state(b["id"], "Stopped", self._stop_why)

    def _run_batch(self, key: str, b: dict) -> None:
        self.store.set_batch_state(b["id"], "Running")
        for nid in b["names"]:
            if self.store.coverage_for(key, nid) and self.store.coverage_for(key, nid)["result_code"] != "cap_reached":
                continue  # this name already has a result
            if self._stop.is_set():
                break
            if self._past_cutoff():
                self._stop_why = f"research cut-off at {self._cutoff.strftime('%H:%M')}"
                self._stop.set()
                self.store.log(key, self._stop_why, "warning")
                break
            entry = self.svc.register.by_id(nid)
            try:
                self._process_name(key, b["id"], entry)
            except CapReached as e:
                self.store.set_coverage(key, nid, "cap_reached", self.rules.coverage_for("cap_reached"),
                                        detail=f"{e.kind} cap reached")
                if e.kind in STOP_RESEARCH_CAPS:
                    self._stop_why = f"{e.kind} cap reached"
                    self._stop.set()
                    self.store.log(key, self._stop_why, "warning")
                    break
        if self._stop.is_set() and any(not self.store.coverage_for(key, n) or
                                       self.store.coverage_for(key, n)["result_code"] == "cap_reached" for n in b["names"]):
            self._stop_batch(key, b)
        else:
            self.store.set_batch_state(b["id"], "Done")

    # ---- one name ------------------------------------------------------------------------------
    def _candidates(self, key: str, entry: RegisterEntry, fetcher: Fetcher, ws: date, we: date,
                    codes: list[str], queries: list[str]) -> tuple[list[Candidate], bool]:
        """Feeds first, then listing pages, then search. Returns (candidates, search_finished)."""
        oldest = oldest_useful(ws, self.rules.window.late_max_days)
        cands: list[Candidate] = []
        search_finished = False
        for feed in entry.feeds:
            r = fetcher.fetch(feed, conditional=False)
            if r.code in ("found", "paywall_teaser", "unchanged") and r.content:
                cands += read_feed(r.content, oldest)
                search_finished = True
            else:
                codes.append(r.code)
        for page in entry.listing_pages:
            r = fetcher.fetch(page, conditional=False)
            if r.ok and r.content:
                st = self.store.url_state(page) or {}
                new, seen = listing_new_items(r.content.decode("utf-8", "replace"), r.final_url or page,
                                              st.get("seen_items") or [])
                self.store.set_url_state(page, seen_items=seen)
                cands += new
                search_finished = True
            elif r.code == "unchanged":
                search_finished = True
            else:
                codes.append(r.code)
        if entry.issn:
            mailto = self.svc.settings.run.openalex.mailto
            r = fetcher.fetch(openalex_url(entry.issn, oldest, mailto), conditional=False)
            if r.ok and r.content:
                cands += read_openalex(r.content)
                search_finished = True
            else:
                r2 = fetcher.fetch(crossref_url(entry.issn, oldest, mailto), conditional=False)
                if r2.ok and r2.content:
                    cands += read_crossref(r2.content)
                    search_finished = True
        if entry.kev:
            r = fetcher.fetch(KEV_URL, conditional=True)
            if r.ok and r.content:
                cands += read_kev(r.content, oldest)
                search_finished = True
            elif r.code == "unchanged":
                search_finished = True
        if not cands and not search_finished:
            if self._search_off or self.svc.search is None:
                codes.append("search_unavailable")
            else:
                budget = self._ctx[0]
                try:
                    for q in entry.search_queries(self.svc.settings.run.search.queries_per_name):
                        budget.spend("search_calls")
                        queries.append(q)
                        cands += self.svc.search.search(q, ws - timedelta(days=self.rules.window.slack_days), we)
                    search_finished = True
                    self._search_errors = 0
                except SearchUnavailable:
                    self._search_off = True
                    self.store.merge_run_json(key, "notes", {"search_unavailable": True})
                    codes.append("search_unavailable")
                except SearchError as e:
                    # A passing failure (429, 5xx, timeout): this name loses its search, the run goes on.
                    codes.append("search_unavailable")
                    self._search_errors += 1
                    if self._search_errors >= SEARCH_ERRORS_BEFORE_OFF and not self._search_off:
                        self._search_off = True
                        self.store.merge_run_json(key, "notes", {"search_unavailable": True})
                        self.store.log(key, f"search turned off after {self._search_errors} names in a row "
                                            f"failed; last error: {e}", "warning")
                except CapReached:
                    codes.append("cap_reached")
        # one URL once
        seen, uniq = set(), []
        for c in cands:
            if c.url and c.url not in seen:
                seen.add(c.url)
                uniq.append(c)
        return uniq[: self.rules.limits.pages_per_name], search_finished

    def _process_name(self, key: str, batch_id: str, entry: RegisterEntry) -> None:
        budget, fetcher, ctx, ws, we = self._ctx
        codes: list[str] = []
        queries: list[str] = []
        cands, finished = self._candidates(key, entry, fetcher, ws, we, codes, queries)
        tried = read = 0
        for c in cands:
            tried += 1
            code = self._process_candidate(key, batch_id, entry, c, fetcher, ctx)
            codes.append(code)
            if code in ("found", "no_new_items", "unchanged", "paywall_teaser", "quote_not_found", "duplicate",
                        "too_large", "no_date"):
                read += 1
        if not cands and finished:
            codes.append("no_new_items")
        cov_values = [self.rules.coverage_for(c) for c in codes if self.rules.is_result_code(c)]
        coverage = self.rules.best_coverage(cov_values) if cov_values else "failed"
        best_code = next((c for c in codes if self.rules.is_result_code(c) and self.rules.coverage_for(c) == coverage),
                         codes[0] if codes else "no_new_items")
        detail = "; ".join(sorted({c for c in codes if c != best_code}))
        self.store.set_coverage(key, entry.id, best_code, coverage, tried, read, queries, detail)

    def _process_candidate(self, key: str, batch_id: str, entry: RegisterEntry, c: Candidate, fetcher: Fetcher,
                           ctx: ExtractContext | None) -> str:
        if c.doc_text is not None:  # metadata sources: journal abstracts, KEV records
            raw = json.dumps(c.raw or {"url": c.url, "text": c.doc_text}, sort_keys=True, ensure_ascii=False).encode()
            prev = (self.store.url_state(c.url) or {}).get("last_hash")
            h = self.store.put_snapshot(raw, c.url, c.url, "application/json", "json", host_of(c.url))
            if prev == h:
                self.store.log_page(key, entry.id, c.url, "unchanged", h)
                return "unchanged"
            doc = parse_metadata_text(c.doc_text, c.title)
            self.store.set_text(h, doc)
            res = FetchResult(c.url, "found", c.url, h, "json", paid=self.rules.is_paid_domain(host_of(c.url)))
        else:
            known = self._known_from_earlier_run(key, c)
            if known:
                self.store.log_page(key, entry.id, c.url, "unchanged", None, f"read in run {known}; not fetched again")
                return "unchanged"
            res = fetcher.fetch(c.url, conditional=c.source not in ("reviewer", "reread"), commit=False)
            if not res.ok:
                self.store.log_page(key, entry.id, c.url, res.code, res.snapshot_hash, res.detail)
                return res.code
            doc = self.store.get_text(res.snapshot_hash)
            code_after_parse = res.code
            if doc is None:
                if res.kind == "pdf":
                    if self.svc.pdf_queue is None:
                        self.store.log_page(key, entry.id, c.url, "parse_failed", res.snapshot_hash, "no PDF queue")
                        return "parse_failed"
                    pr = self.svc.pdf_queue.parse(self.store.snapshot_path(res.snapshot_hash, ".pdf"))
                    if pr.doc is None:
                        self.store.log_page(key, entry.id, c.url, pr.code, res.snapshot_hash, pr.detail)
                        return pr.code
                    doc = pr.doc
                    if pr.code == "too_large":
                        code_after_parse = "too_large"
                elif res.kind in ("html",):
                    # the run's own day, not the machine's: a saved page must parse the same way in a replay
                    doc = parse_html(self.store.read_snapshot(res.snapshot_hash), res.final_url,
                                     max_date=self.clock.now().date().isoformat())
                else:
                    self.store.log_page(key, entry.id, c.url, "parse_failed", res.snapshot_hash, f"kind {res.kind}")
                    return "parse_failed"
                self.store.set_text(res.snapshot_hash, doc)
            if doc.truncated:
                code_after_parse = "too_large"
            res.code = code_after_parse
        if ctx is None:
            self.store.log_page(key, entry.id, c.url, "kimi_error", res.snapshot_hash, "no Kimi client")
            return "kimi_error"
        if not doc.text.strip():
            self.store.log_page(key, entry.id, c.url, "parse_failed", res.snapshot_hash, "empty text")
            return "parse_failed"
        text_hash = hashlib.sha256(doc.text.encode("utf-8")).hexdigest()
        st = self.store.url_state(c.url) or {}
        if (c.source != "reviewer" and st.get("text_hash") == text_hash and st.get("processed_run")
                and st["processed_run"] != key):
            # the bytes changed (ads, timestamps) but the text did not: nothing new to extract
            self.store.log_page(key, entry.id, c.url, "unchanged", res.snapshot_hash, "same text as an earlier run")
            fetcher.commit(res)
            return "unchanged"
        ctx = replace(ctx, batch_id=batch_id)  # a copy: six threads share the one context
        out = process_document(ctx, entry, doc, res.snapshot_hash, res.final_url or c.url, paid=res.paid,
                               preview_only=res.preview_only, published_hint=c.published_text or doc.published or None,
                               source_kind=c.source)
        code = out.code
        if code == "found" and res.code in ("too_large", "paywall_teaser"):
            code = res.code
        self.store.log_page(key, entry.id, c.url, code, res.snapshot_hash, out.detail)
        if code not in ("kimi_error", "kimi_invalid_json", "kimi_refused"):
            fetcher.commit(res)  # processed: next time an unchanged page is skipped
            self.store.set_url_state(c.url, processed_run=key, text_hash=text_hash)
        return code

    def read_link(self, key: str, url: str) -> tuple[str, RegisterEntry]:
        """A link a reviewer added: fetch, parse, extract and gate it like any other page, in this run.
        Returns the page result code and the register entry it was read under."""
        run = self.store.get_run(key)
        if not run:
            raise ValueError(f"no run {key}")
        self._research_setup(run)
        budget, fetcher, ctx, ws, we = self._ctx
        host = host_of(url).removeprefix("www.")
        entry = next((e for e in self.svc.register.entries
                      if any(host == d.removeprefix("www.") or host.endswith("." + d.removeprefix("www."))
                             for d in e.domains + ([host_of(e.homepage)] if e.homepage else []) if d)), None)
        if entry is None:  # not a register name: read it like a topic lead (no name check)
            entry = RegisterEntry(id="reviewer-link", name=host, group="leads", **{"pass": "A"}, kind="lead",
                                  type="source", tier=1, regions=["Global"], locale="UNKNOWN", source_rank=3)
        code = self._process_candidate(key, "reviewer", entry, Candidate(url, source="reviewer"), fetcher, ctx)
        return code, entry

    EXTRACTION_FAILED = ("kimi_invalid_json", "kimi_error")

    def reread_failed(self, key: str) -> dict:
        """Read again the pages of this run whose extraction failed (empty or invalid answer, model error), through
        the current model chain. Coverage of a name improves if a page now gives Findings. Run before writing."""
        run = self.store.get_run(key)
        if not run:
            raise ValueError(f"no run {key}")
        if run["state"] == "draft_ready":
            raise ValueError(f"run {key} is already written; re-reading now would not reach the Report")
        self._research_setup(run)
        budget, fetcher, ctx, ws, we = self._ctx
        rows = self.store.all("SELECT name_id, url, result_code FROM pages WHERE run_key = ? ORDER BY id", [key])
        last = {}
        for r in rows:
            last[(r["name_id"], r["url"])] = r["result_code"]
        todo = [(n, u) for (n, u), code in last.items() if code in self.EXTRACTION_FAILED]
        out: dict[str, int] = {}
        leads = {e.id: e for e in (lead_entry(x) for x in self.rules.lead_topics)}
        for nid, url in todo:
            entry = leads.get(nid) or next((e for e in self.svc.register.entries if e.id == nid), None)
            if entry is None:
                continue
            try:
                code = self._process_candidate(key, "reread", entry, Candidate(url, source="reread"), fetcher, ctx)
            except CapReached as e:
                self.store.log(key, f"re-read stopped: {e.kind} cap reached", "warning")
                break
            out[code] = out.get(code, 0) + 1
            cov = self.store.coverage_for(key, nid)
            if cov and self.rules.is_result_code(code):
                new = self.rules.coverage_for(code)
                best = self.rules.best_coverage([cov["coverage"], new])
                if best != cov["coverage"]:
                    self.store.set_coverage(key, nid, code, best, cov["pages_tried"], cov["pages_read"] + 1,
                                            cov["queries"], "; ".join(x for x in (cov["detail"], "re-read") if x))
        self.store.log(key, f"re-read {len(todo)} pages whose extraction failed: {out}")
        return {"pages": len(todo), "codes": out}

    def _known_from_earlier_run(self, key: str, c) -> str | None:
        """Differential research: an article already extracted in an earlier run is not read again.
        Watched home pages are always re-checked (their own ETag and hash decide)."""
        if self.svc.settings.run.research.reread_known_urls or c.source in ("homepage", "reviewer", "reread"):
            return None
        done = (self.store.url_state(c.url) or {}).get("processed_run")
        return done if done and done != key else None

    # ---- lead step ------------------------------------------------------------------------------
    def _lead_step(self, key: str) -> None:
        if self.svc.claude is None or self.svc.lead_phase is None:
            self.store.merge_run_json(key, "notes", {"lead_done": True, "lead_failed": "Claude not available"})
            return
        try:
            self.svc.lead_phase(self.svc, key)
            self.store.merge_run_json(key, "notes", {"lead_done": True})
        except Exception as e:  # the run goes on without leads; the Report says so
            self.store.merge_run_json(key, "notes", {"lead_done": True, "lead_failed": f"{type(e).__name__}: {e}"[:300]})
            self.store.log(key, f"lead step failed: {e}", "warning")

    def _process_leads(self, key: str, lead_names: list[RegisterEntry]) -> None:
        budget, fetcher, ctx, ws, we = self._ctx
        topics = {e.name: e for e in lead_names}
        for lead in self.store.leads(key):
            if lead["state"] != "new" or self._stop.is_set():
                continue
            entry = topics.get(lead["topic"])
            if entry is None:
                continue
            try:
                code = self._process_candidate(key, "leads", entry, Candidate(lead["url"], source="lead"), fetcher, ctx)
            except CapReached as e:
                if e.kind in STOP_RESEARCH_CAPS:
                    self._stop_why = f"{e.kind} cap reached"
                    self._stop.set()
                break
            self.store.update("leads", {"id": lead["id"]}, {"state": "fetched" if code in ("found", "no_new_items") else "failed"})
