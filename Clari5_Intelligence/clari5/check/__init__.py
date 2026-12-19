"""Pre-run check at 20:30 (architecture spec §8 A3) and the 07:00 late-draft check.

Check                                   If it fails (effect)
Claude sign-in works                    alert; research still runs; writing waits for a person  (writer_waits)
OpenRouter key works (or Claude Haiku)  alert; run stops before research                         (stop)
Search API key works                    alert; feeds and listing pages only                       (no_search)
Disk >= 5 GB, Store opens, no live lock alert; run stops                                          (stop)
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from clari5.search import SearchError

MIN_DISK_BYTES = 5 * 1024**3


@dataclass
class CheckResult:
    name: str
    ok: bool
    reason: str = ""
    effect: str = ""  # writer_waits | stop | no_search


def _ping(exe, project_dir, model: str) -> tuple[bool, str]:
    try:
        r = subprocess.run([exe, "-p", "Reply with the single word OK.", "--output-format", "json", "--model", model,
                            "--permission-mode", "dontAsk", "--max-turns", "1"],
                           cwd=project_dir, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"{type(e).__name__}"
    if r.returncode != 0:
        return False, (r.stderr or r.stdout or "non-zero exit")[:200]
    return True, ""


def claude_ping(project_dir, models=None, ping=None) -> tuple[bool, str]:
    """A short ``claude -p`` call on the steps model, then on its fallback. Uses the signed-in account; no key."""
    from clari5.config import ModelsCfg

    models = models or ModelsCfg()
    exe = shutil.which("claude")
    if not exe and ping is None:
        return False, "claude CLI not found"
    ping = ping or (lambda m: _ping(exe, project_dir, m))
    ok, why = ping(models.steps)
    if ok:
        return True, ""
    ok2, why2 = ping(models.steps_fallback)
    if ok2:
        return True, f"Claude {models.steps} did not answer ({why[:120]}); the steps will use Claude {models.steps_fallback}"
    return False, why2 or why


def extract_check(svc, client=None) -> tuple[bool, str]:
    """OpenRouter key, the listed models and credit. ``EXTRACT_PROVIDER=claude-haiku`` needs no key."""
    from clari5.config import DEFAULT_PAID_BUDGET_USD, extract_endpoint

    sec = svc.settings.secrets
    try:
        ep = extract_endpoint(sec)
    except ValueError as e:
        return False, str(e)
    if ep.provider == "claude-haiku":
        # Claude Haiku through the signed-in claude CLI: the Claude sign-in check covers it.
        return True, "EXTRACT_PROVIDER=claude-haiku: Claude Haiku extracts (no OpenRouter key needed)"
    if not ep.api_key:
        return False, f"{ep.key_name} missing in data/.env"
    try:
        import httpx

        headers = {"Authorization": f"Bearer {ep.api_key}"}
        with (client or httpx.Client(timeout=60)) as c:
            m = c.get(f"{ep.base_url}/models", headers=headers)
            if m.status_code != 200:
                return False, f"openrouter: models list HTTP {m.status_code}"
            ids = {x.get("id") for x in m.json().get("data", [])}
            offered = [x for x in ep.models if x in ids]
            missing = [x for x in ep.models if x not in ids]
            if not offered:
                return False, "openrouter: none of OPENROUTER_MODELS is offered now: " + ", ".join(ep.models)
            k = c.get(f"{ep.base_url}/key", headers=headers)
            if k.status_code != 200:
                return False, f"openrouter: key check HTTP {k.status_code}"
            left = (k.json().get("data") or {}).get("limit_remaining")
            notes = []
            if missing:
                notes.append("not offered now: " + ", ".join(missing))
            cr = c.get(f"{ep.base_url}/credits", headers=headers)
            paid = [x for x in offered if not x.endswith(":free")]
            if cr.status_code == 200:
                d = cr.json().get("data") or {}
                bal = float(d.get("total_credits") or 0) - float(d.get("total_usage") or 0)
                if left is not None:
                    bal = min(bal, float(left))
                need = float(sec.get("OPENROUTER_MIN_BALANCE", "0") or 0)
                if paid and len(paid) == len(offered) and bal <= need:
                    return False, f"OpenRouter credit {bal:.2f} USD is not above the weekly need {need}"
                budget = float(sec.get("OPENROUTER_PAID_BUDGET_USD", "") or DEFAULT_PAID_BUDGET_USD)
                if paid and bal < budget:
                    notes.append(f"credit {bal:.2f} USD is below the {budget:.2f} USD budget for paid models")
            if notes:
                return True, "chain " + " -> ".join(offered) + " -> Claude Haiku; " + "; ".join(notes)
    except Exception as e:
        return False, sec.redact(f"{type(e).__name__}: {e}")[:200]
    return True, ""


def search_check(svc) -> tuple[bool, str]:
    if svc.search is None:
        return False, "SEARCH_API_KEY missing in data/.env"
    try:
        ok = svc.search.check()
    except SearchError as e:  # rate limit, server error or timeout: the key was not refused
        return True, f"search API did not answer ({e}); search stays on and each query is retried in the run"
    return (True, "") if ok else (False, "search API refused the key")


def run_prerun(
    svc,
    claude: Callable[[], tuple[bool, str]] | None = None,
    extract_model: Callable[[], tuple[bool, str]] | None = None,
    search: Callable[[], tuple[bool, str]] | None = None,
    disk_free: Callable[[], int] | None = None,
    lock_live: Callable[[], bool] | None = None,
    alert: bool = True,
    run_key: str = "",
) -> list[CheckResult]:
    claude = claude or (lambda: claude_ping(svc.settings.project_dir, svc.settings.run.models))
    extract_model = extract_model or (lambda: extract_check(svc))
    search = search or (lambda: search_check(svc))
    disk_free = disk_free or (lambda: shutil.disk_usage(svc.settings.data_dir).free)
    if lock_live is None:
        from clari5.run.lock import RunLock

        lock_live = RunLock(svc.settings.lock_path).is_live

    results: list[CheckResult] = []
    ok, why = claude()
    results.append(CheckResult("Claude sign-in", ok, why, "" if ok else "writer_waits"))
    claude_ok = ok
    ok, why = extract_model()
    if not ok and claude_ok and fallback_enabled(svc):
        ok, why = True, f"{why}; Claude Haiku will extract instead (fallback)"
    results.append(CheckResult("Extraction model key and credit", ok, why, "" if ok else "stop"))
    ok, why = search()
    results.append(CheckResult("Search API key", ok, why, "" if ok else "no_search"))
    free = disk_free()
    results.append(CheckResult("Disk space", free >= MIN_DISK_BYTES,
                               "" if free >= MIN_DISK_BYTES else f"only {free / 1024**3:.1f} GB free",
                               "" if free >= MIN_DISK_BYTES else "stop"))
    try:
        svc.store.one("SELECT count(*) AS n FROM runs")
        results.append(CheckResult("Store opens", True))
    except Exception as e:
        results.append(CheckResult("Store opens", False, str(e)[:200], "stop"))
    live = lock_live()
    results.append(CheckResult("No live lock", not live, "another run holds the lock" if live else "",
                               "stop" if live else ""))

    if alert and svc.alerter is not None:
        failed = [r for r in results if not r.ok]
        if failed:
            lines = [f"- {r.name}: {r.reason} -> {describe_effect(r.effect)}" for r in failed]
            svc.alerter.send("pre-run check failed", "The Sunday pre-run check failed:\n" + "\n".join(lines), run_key)
    return results


def fallback_enabled(svc) -> bool:
    """This run can fall back to Claude Haiku (EXTRACT_FALLBACK=claude-haiku and the claude CLI is installed)."""
    tiers = getattr(getattr(svc, "extract_model", None), "tiers", None) or []
    return any(t.model == "claude-haiku" for t in tiers)


def describe_effect(effect: str) -> str:
    return {"writer_waits": "research runs; writing waits for a person",
            "stop": "the run stops before research",
            "no_search": "the run uses feeds and listing pages only"}.get(effect, "")


def check_draft_late(svc, run_key: str, now: datetime, due: datetime) -> bool:
    """At 07:00: alert if the draft is not ready. Returns True if an alert was sent."""
    run = svc.store.get_run(run_key)
    if now >= due and (run is None or run["state"] != "draft_ready"):
        state = run["state"] if run else "not started"
        svc.alerter.send("draft late", f"The draft Report for {run_key} is not ready at {due:%H:%M}. Run state: {state}.",
                         run_key)
        return True
    return False
