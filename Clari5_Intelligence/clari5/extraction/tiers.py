"""Research extraction chain: the OpenRouter models in ``OPENROUTER_MODELS`` in order, then Claude Haiku.

Each page goes to the first tier that is still open. A tier closes for the rest of the run when:
- a model hits its rate or daily limit, or the account refuses it (429, 402, quota, no endpoints);
- a paid model's spend in this run reaches its budget (default 2 USD, ``OPENROUTER_PAID_BUDGET_USD``).
A passing error (timeout, 5xx) or an empty answer (a thinking model that used its whole output limit on thinking)
sends only that page to the next tier. Spend is counted from the tokens in the
usage log and the model's OpenRouter prices, so a resumed run keeps counting from where it stopped.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Callable

from clari5.extraction import ModelClient, ModelRequest, ModelResponse

CLOSING_ERROR = re.compile(r"429|402|401|403|rate.?limit|quota|insufficient|credit|balance|free-models-per|"
                           r"no endpoints|not a valid model|NotFound|404|PermissionDenied|Authentication", re.I)


@dataclass
class Tier:
    client: ModelClient
    label: str
    budget_usd: float | None = None      # None: no budget (free models, Claude Haiku)
    price_in: float = 0.0                # USD per input token
    price_out: float = 0.0               # USD per output token
    spent_usd: float = 0.0
    closed: str = ""                     # why the tier is closed for this run
    calls: int = field(default=0)

    @property
    def model(self) -> str:
        return self.client.model

    def cost(self, r: ModelResponse) -> float:
        return r.tokens_in * self.price_in + r.tokens_out * self.price_out


class TieredClient:
    """Implements the ModelClient protocol over several tiers."""

    def __init__(self, tiers: list[Tier], log: Callable[[str], None] | None = None):
        if not tiers:
            raise ValueError("at least one tier")
        self.tiers = tiers
        self.log = log or (lambda msg: None)
        self._lock = threading.Lock()

    @property
    def model(self) -> str:
        t = self._open()
        return t.model if t else self.tiers[-1].model

    def _open(self) -> Tier | None:
        return next((t for t in self.tiers if not t.closed), None)

    def start_run(self, store, run_key: str) -> None:
        """Count this run's spend so far (a resumed run keeps its budget) and reopen tiers for a new run."""
        for t in self.tiers:
            t.closed = ""
            if t.budget_usd is None:
                continue
            row = store.one("SELECT COALESCE(SUM(tokens_in),0) AS i, COALESCE(SUM(tokens_out),0) AS o FROM usage_log "
                            "WHERE run_key = ? AND model = ?", [run_key, t.model]) or {"i": 0, "o": 0}
            t.spent_usd = row["i"] * t.price_in + row["o"] * t.price_out
            if t.spent_usd >= t.budget_usd:
                t.closed = f"budget {t.budget_usd:.2f} USD reached ({t.spent_usd:.2f} USD spent)"
        open_ = self._open()
        self.log(f"extraction chain: {' -> '.join(t.label for t in self.tiers)}; starting with "
                 f"{open_.label if open_ else 'none'}")

    def close(self, t: Tier, why: str) -> None:
        with self._lock:
            if t.closed:
                return
            t.closed = why[:200]
        nxt = self._open()
        self.log(f"extraction: {t.label} closed for this run ({t.closed}); next: {nxt.label if nxt else 'none'}")

    def complete(self, req: ModelRequest) -> ModelResponse:
        last = None
        for t in self.tiers:
            if t.closed:
                continue
            r = t.client.complete(req)
            t.calls += 1
            if not r.error and not r.refused and not (r.text or "").strip():
                # an empty answer: this page tries the next tier; the tier stays open
                last = ModelResponse("", r.tokens_in, r.tokens_out, r.model or t.model, error=f"{t.model}: empty answer")
                self._count(t, r)
                continue
            if not r.error:
                self._count(t, r)
                return r
            last = r
            if CLOSING_ERROR.search(r.error):
                self.close(t, r.error)
            # a passing error: this page tries the next tier; the tier stays open for later pages
        return last or ModelResponse("", model=self.tiers[-1].model, error="every extraction tier is closed")

    def _count(self, t: Tier, r: ModelResponse) -> None:
        """Add the cost of an answer (also an empty one: the tokens were used) and close the tier at its budget."""
        if t.budget_usd is None:
            return
        with self._lock:
            t.spent_usd += t.cost(r)
            over = t.spent_usd >= t.budget_usd
        if over:
            self.close(t, f"budget {t.budget_usd:.2f} USD reached ({t.spent_usd:.2f} USD spent)")

    def summary(self) -> str:
        return "; ".join(f"{t.label}: {t.calls} calls" + (f", {t.spent_usd:.2f} USD" if t.budget_usd is not None else "")
                         + (f" (closed: {t.closed})" if t.closed else "") for t in self.tiers)


def openrouter_catalog(fetch: Callable[[], list[dict]] | None = None) -> dict[str, dict]:
    """The public OpenRouter model list by id ({} when it cannot be read)."""
    if fetch is None:
        import httpx

        def fetch():
            return httpx.get("https://openrouter.ai/api/v1/models", timeout=30).json()["data"]
    try:
        return {m["id"]: m for m in fetch()}
    except Exception:
        return {}


def openrouter_prices(models: list[str], fetch: Callable[[], list[dict]] | None = None) -> dict[str, tuple[float, float]]:
    """USD per token (input, output) from the public OpenRouter model list. Missing models get (0, 0)."""
    if fetch is None:
        import httpx

        def fetch():
            return httpx.get("https://openrouter.ai/api/v1/models", timeout=30).json()["data"]
    try:
        data = {m["id"]: m.get("pricing") or {} for m in fetch()}
    except Exception:
        data = {}
    return {m: (float(data.get(m, {}).get("prompt") or 0), float(data.get(m, {}).get("completion") or 0)) for m in models}
