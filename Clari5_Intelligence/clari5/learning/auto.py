"""Apply a review as soon as the Report sends it, without the reviewer running a command.

The Send button saves a change list to ``data/inbox`` and then asks this runner to apply it. Applying runs
the code gates and the Claude checker, and a link added in the review is fetched and extracted: minutes,
not milliseconds. So the button never waits for it. The runner answers at once, works in the background,
and the Report page polls ``/review/status`` to show how it went.

Two deliberate choices:

* **A separate process, not this one.** ``clari5 ingest`` and ``clari5 learn`` run as the same commands a
  person would type, through ``python -m clari5``. The long-lived search server never opens the Store,
  never builds the extraction chain and cannot be brought down by a failure while applying.
* **One at a time.** Sending twice while the first is still running does not start a second run; the
  second review is picked up by the run that follows, and ``ingest`` takes everything waiting in the
  inbox anyway. A change list already applied is skipped, so nothing is applied twice.

Turning this off (``learning.auto_ingest: false`` in ``config/run.yaml``) puts the Send button back to
saving the file and leaving ``clari5 ingest`` to the reviewer.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

MAX_LINES = 40          # of a command's output, kept for the Report page
DEFAULT_TIMEOUT = 1800  # the checker is slow; 30 minutes is a stop, not a target


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _noise(line: str) -> bool:
    """A warning from a library the commands import. The reviewer reads this in the Report; it is not for them.
    The window running vault-serve is not filtered, so nothing is lost when something does go wrong."""
    s = line.strip()
    return ("site-packages" in s and "Warning" in s) or s.startswith("warnings.warn") or s.endswith("warnings.warn(")


def _tail(text: str) -> list[str]:
    lines = [ln.rstrip() for ln in (text or "").splitlines() if ln.strip() and not _noise(ln)]
    return lines[-MAX_LINES:]


def _outcomes(lines: list[str]) -> list[str]:
    """The ``applied`` / ``skipped`` / ``refused`` lines ``ingest`` prints, one per change list."""
    return [ln.strip() for ln in lines if ln.strip().startswith(("applied", "skipped", "refused"))]


def _ingest_ran(code: int, lines: list[str]) -> bool:
    """``ingest`` exits 1 when it refused a change list: it still ran, and the reviewer needs the reason.
    Only an exit with nothing to show for it is a failure of the command itself."""
    return code == 0 or bool(_outcomes(lines)) or any("inbox empty" in ln for ln in lines)


@dataclass
class StepResult:
    """One command: what it was, whether it worked, and the last of what it printed."""
    name: str
    ok: bool
    lines: list[str] = field(default_factory=list)
    error: str = ""

    def as_dict(self) -> dict:
        return {"name": self.name, "ok": self.ok, "lines": self.lines, "error": self.error}


def run_command(args: list[str], cwd: Path, timeout: int = DEFAULT_TIMEOUT) -> tuple[int, str]:
    """Run one ``clari5`` command and return its exit code and everything it printed."""
    try:
        p = subprocess.run([sys.executable, "-m", "clari5", *args], cwd=str(cwd), timeout=timeout,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout} seconds"
    except OSError as e:
        return 127, f"could not start: {e}"
    return p.returncode, f"{p.stdout or ''}{p.stderr or ''}"


class AutoRunner:
    """Applies what the Send button saved, in the background, one run at a time.

    ``options`` are the global options of the serving command (``--data-dir`` and the rest), so the
    background commands read the same data folder as the server. ``run`` is the command runner, which
    the tests replace.
    """

    def __init__(self, cwd: Path, options: list[str] | None = None, timeout: int = DEFAULT_TIMEOUT,
                 run=run_command, learn: bool = True):
        self.cwd = Path(cwd)
        self.options = list(options or [])
        self.timeout = timeout
        self._run = run
        self._learn = learn
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._waiting: list[str] = []   # files sent while a run was already going
        self._working = False
        self._last: dict | None = None
        self._done = threading.Event()  # the tests wait on this instead of sleeping

    # ---- what the server calls -------------------------------------------------------------------
    def submit(self, file_name: str = "") -> None:
        """Note that a review arrived and make sure a run happens after it."""
        with self._lock:
            self._waiting.append(file_name)
            if self._working:
                return   # the run in progress, or the one it will start, picks this up
            self._working = True
            self._done.clear()
            self._thread = threading.Thread(target=self._loop, name="clari5-auto-ingest", daemon=True)
            self._thread.start()

    def status(self) -> dict:
        """What the Report page polls: working or not, and how the last run went."""
        with self._lock:
            return {"state": "working" if self._working else "idle",
                    "waiting": len(self._waiting),
                    "last": dict(self._last) if self._last else None}

    def wait(self, timeout: float | None = None) -> bool:
        """Block until nothing is running. For the tests and an orderly shutdown."""
        return self._done.wait(timeout)

    # ---- the background run ----------------------------------------------------------------------
    def _loop(self) -> None:
        try:
            while True:
                with self._lock:
                    if not self._waiting:
                        self._working = False
                        self._done.set()
                        return
                    files, self._waiting = list(self._waiting), []
                result = self._once(files)
                with self._lock:
                    self._last = result
        except BaseException as e:   # a background thread must never take the server with it
            with self._lock:
                self._last = {"at": _now(), "ok": False, "files": [], "steps": [],
                              "detail": f"could not apply the review: {e!r}"}
                self._working = False
                self._done.set()

    def _once(self, files: list[str]) -> dict:
        steps: list[StepResult] = []
        self._say(f"review received ({', '.join(f for f in files if f) or 'no file name'}): applying ...")
        code, out = self._run([*self.options, "ingest"], self.cwd, self.timeout)
        self._echo(out)
        lines = _tail(out)
        ran = _ingest_ran(code, lines)
        steps.append(StepResult("ingest", ran, lines, "" if ran else f"exit code {code}"))
        # `learn` only reads what ingest wrote, so a refused change list is still worth learning from:
        # the changes that were accepted are already in the feedback log.
        if self._learn:
            code2, out2 = self._run([*self.options, "learn"], self.cwd, self.timeout)
            self._echo(out2)
            steps.append(StepResult("learn", code2 == 0, _tail(out2), "" if code2 == 0 else f"exit code {code2}"))
        ok = all(s.ok for s in steps)
        detail = _detail(steps, ok)
        self._say(f"review {'done' if ok else 'finished with a problem'}: {detail}")
        return {"at": _now(), "ok": ok, "files": [f for f in files if f], "steps": [s.as_dict() for s in steps],
                "detail": detail}

    @staticmethod
    def _say(line: str) -> None:
        """The window running vault-serve is where a person watches this happen."""
        try:
            print(line, flush=True)
        except Exception:
            pass

    def _echo(self, text: str) -> None:
        """Everything a command printed, unfiltered: the window keeps what the Report page is spared."""
        for ln in (text or "").splitlines():
            if ln.strip():
                self._say(f"  {ln.rstrip()}")


def _detail(steps: list[StepResult], ok: bool) -> str:
    """One line for the Report page, taken from what the commands printed."""
    by_name = {s.name: s for s in steps}
    ingest = by_name.get("ingest")
    if ingest and not ingest.ok:
        return f"could not apply the review ({ingest.error}); the window running vault-serve has the detail"
    applied = _outcomes(ingest.lines if ingest else [])
    if applied:
        head = "; ".join(applied[:3])
        return head if ok else f"{head} (learn did not finish)"
    if ingest and any("inbox empty" in ln for ln in ingest.lines):
        return "nothing waiting in the inbox"
    return "applied" if ok else "finished with a problem; the window running vault-serve has the detail"
