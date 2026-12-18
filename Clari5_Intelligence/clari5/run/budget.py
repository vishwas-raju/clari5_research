"""Usage caps (architecture spec §4 "Budget controller in code"). Counts are stored on the run record."""

from __future__ import annotations

import threading

from clari5.fetch import CapReached
from clari5.rules import Caps

CAP_FIELDS = {"kimi_tokens": "kimi_tokens", "search_calls": "search_calls", "fetches": "fetches",
              "claude_steps": "claude_steps"}


class Budget:
    def __init__(self, store, run_key: str, caps: Caps):
        self.store = store
        self.run_key = run_key
        self.caps = caps
        self._lock = threading.Lock()

    def used(self, kind: str) -> int:
        return int((self.store.get_run(self.run_key)["usage"] or {}).get(kind, 0))

    def limit(self, kind: str) -> int:
        return int(getattr(self.caps, CAP_FIELDS[kind]))

    def remaining(self, kind: str) -> int:
        return self.limit(kind) - self.used(kind)

    def check(self, kind: str) -> None:
        """Raise CapReached when no budget is left for ``kind``."""
        if self.remaining(kind) <= 0:
            raise CapReached(kind)

    def spend(self, kind: str, n: int = 1, check_first: bool = True) -> None:
        with self._lock:
            if check_first:
                self.check(kind)
            self.store.add_usage(self.run_key, **{kind: n})

    def fetch_hook(self):
        return lambda: self.spend("fetches")
