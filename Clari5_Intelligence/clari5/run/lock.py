"""Run lock (architecture spec §8 A1).

data/run.lock holds the process ID, start time and run key. A start that finds a live lock logs it
and exits. A lock whose process is gone is taken over, and the takeover is logged.
"""

from __future__ import annotations

import json
import os
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import psutil


@dataclass
class LockResult:
    acquired: bool
    takeover: bool = False
    holder: dict | None = None


class RunLock:
    def __init__(self, path: Path, pid: int | None = None, pid_alive: Callable[[int], bool] = psutil.pid_exists):
        self.path = Path(path)
        self.pid = pid or os.getpid()
        self.pid_alive = pid_alive
        self.held = False

    def read(self) -> dict | None:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def acquire(self, run_key: str, started_at: str) -> LockResult:
        holder = self.read()
        takeover = False
        if holder is not None:
            if holder.get("pid") != self.pid and self.pid_alive(int(holder.get("pid", 0))):
                return LockResult(False, holder=holder)
            takeover = holder.get("pid") != self.pid
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pid": self.pid, "started_at": started_at, "run_key": run_key,
                                   "host": socket.gethostname()}), encoding="utf-8")
        os.replace(tmp, self.path)
        self.held = True
        return LockResult(True, takeover, holder)

    def release(self) -> None:
        if self.held:
            h = self.read()
            if h and h.get("pid") == self.pid:
                self.path.unlink(missing_ok=True)
            self.held = False

    def is_live(self) -> bool:
        h = self.read()
        return bool(h and self.pid_alive(int(h.get("pid", 0))))
