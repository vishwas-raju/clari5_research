"""Reader panel: several models read every page; their Findings are merged (decision of the project owner, 2026-12-14).

Each reader reads the page on its own, with one JSON retry. The Findings of all readers are merged:
- a Finding that shares a quote with one already kept is a duplicate and is dropped;
- the rest are ranked: all quotes found in the page, then a date given, then relevance, then reader order;
- the best ``max_findings_per_page`` (rules) are kept.
A reader that hits a rate or daily limit, is refused, or reaches its paid budget is closed for the run.
When no reader answers, the fallback (Claude Haiku) reads the page.
Quote retries go to the first open reader that answers, then to the fallback.
"""
from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from clari5.extraction import ModelClient, ModelRequest, ModelResponse
from clari5.extraction.tiers import CLOSING_ERROR, Tier


def quote_key(q: str) -> str:
    return re.sub(r"\W+", " ", q.lower()).strip()[:80]


class ReaderPanel:
    """Implements the ModelClient protocol (for retries); ``Extractor`` calls each reader for the main read."""

    def __init__(self, readers: list[Tier], fallback: Tier | None = None, log: Callable[[str], None] | None = None):
        if not readers and fallback is None:
            raise ValueError("at least one reader")
        self.readers = readers
        self.fallback = fallback
        self.log = log or (lambda msg: None)
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max(1, len(readers)))

    @property
    def tiers(self) -> list[Tier]:  # same shape as TieredClient for the pre-run check and the run log
        return self.readers + ([self.fallback] if self.fallback else [])

    @property
    def model(self) -> str:
        open_ = [t.model for t in self.readers if not t.closed]
        return "+".join(open_) if open_ else (self.fallback.model if self.fallback else "")

    def start_run(self, store, run_key: str) -> None:
        from clari5.extraction.tiers import TieredClient

        TieredClient(self.tiers).start_run(store, run_key)  # reopens tiers and restores paid spend (no chain log)
        self.log(f"extraction panel: {' + '.join(t.label for t in self.readers)} read every page; "
                 f"fallback {self.fallback.label if self.fallback else 'none'}")

    def open_readers(self) -> list[Tier]:
        return [t for t in self.readers if not t.closed]

    def close(self, t: Tier, why: str) -> None:
        with self._lock:
            if t.closed:
                return
            t.closed = why[:200]
        self.log(f"extraction: reader {t.label} closed for this run ({t.closed})")

    def call(self, t: Tier, req: ModelRequest) -> ModelResponse:
        """One call to one reader, with the closing rules and the paid budget."""
        r = t.client.complete(req)
        t.calls += 1
        if t.budget_usd is not None:
            with self._lock:
                t.spent_usd += t.cost(r)
                over = t.spent_usd >= t.budget_usd
            if over:
                self.close(t, f"budget {t.budget_usd:.2f} USD reached ({t.spent_usd:.2f} USD spent)")
        if r.error and CLOSING_ERROR.search(r.error):
            self.close(t, r.error)
        if not r.model:
            r.model = t.model
        return r

    def map_readers(self, fn: Callable[[Tier], object]) -> list:
        """Run ``fn`` for every open reader in parallel; results in reader order."""
        open_ = self.open_readers()
        return list(self._pool.map(fn, open_)) if open_ else []

    def complete(self, req: ModelRequest) -> ModelResponse:
        """Retries (JSON, quote): the first open reader that answers, then the fallback."""
        last = None
        for t in self.open_readers():
            r = self.call(t, req)
            if not r.error and (r.text or "").strip():
                return r
            last = r
        if self.fallback and not self.fallback.closed:
            return self.call(self.fallback, req)
        return last or ModelResponse("", error="no reader open")

    def summary(self) -> str:
        return "; ".join(f"{t.label}: {t.calls} calls" + (f", {t.spent_usd:.2f} USD" if t.budget_usd is not None else "")
                         + (f" (closed: {t.closed})" if t.closed else "") for t in self.tiers)
