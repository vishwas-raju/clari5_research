"""`clari5` command line (architecture spec §8, setup guide §8).

Weekly schedule (scripts/run_weekly.ps1): 20:30 `check`, 21:00 `run`, 04:00 `resume`,
07:00 `late-check`. Review: `review`, `apply-changes`, `approve`, `publish`, `reissue`.
Use `--fixture <folder>` and `--clock <ISO time>` for an offline run on saved data.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import typer

app = typer.Typer(help="Clari5 Weekly Intelligence", no_args_is_help=True, add_completion=False)


class Ctx:
    def __init__(self, data_dir: Optional[Path], vault_dir: Optional[Path], fixture: Optional[Path], clock: Optional[str]):
        self.data_dir = data_dir
        self.vault_dir = vault_dir
        self.fixture = fixture
        self.clock_at = clock
        self._svc = None

    def clock(self):
        from clari5.clock import FixedClock, SystemClock

        return FixedClock(self.clock_at) if self.clock_at else SystemClock()

    def settings(self):
        from clari5.config import load_settings

        s = load_settings(data_dir=self.data_dir, vault_dir=self.vault_dir)
        s.ensure_dirs()
        return s

    def services(self):
        if self._svc is None:
            from clari5.run.services import build_fixture_services, build_live_services

            if self.fixture:
                self._svc = build_fixture_services(self.settings(), self.clock(), self.fixture)
            else:
                self._svc = build_live_services(self.settings(), self.clock())
        return self._svc

    def store(self):
        from clari5.store import Store

        return Store.open(self.settings(), self.clock())


def _ctx(ctx: typer.Context) -> Ctx:
    return ctx.obj


def _run_key(c: Ctx, run_key: Optional[str]) -> str:
    if run_key:
        date.fromisoformat(run_key)
        return run_key
    from clari5.run.window import run_key_for

    s = c.settings()
    return run_key_for(c.clock().now(), s.run.schedule.run_weekday).isoformat()


def _fail(msg: str, code: int = 1) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    raise typer.Exit(code)


@app.callback()
def main(
    ctx: typer.Context,
    data_dir: Optional[Path] = typer.Option(None, "--data-dir", help="Data folder (default from config/run.yaml)."),
    vault_dir: Optional[Path] = typer.Option(None, "--vault-dir", help="Obsidian vault folder."),
    fixture: Optional[Path] = typer.Option(None, "--fixture", help="Offline run on a saved week folder."),
    clock: Optional[str] = typer.Option(None, "--clock", help="Fixed time, e.g. 2026-12-20T21:00+05:30."),
) -> None:
    """Clari5 Weekly Intelligence."""
    ctx.obj = Ctx(data_dir, vault_dir, fixture, clock)


# ---- weekly run ---------------------------------------------------------------------------

def _prerun_path(settings, run_key: str) -> Path:
    return settings.runs_dir / f"prerun-{run_key}.json"


@app.command()
def check(ctx: typer.Context, run_key: Optional[str] = typer.Option(None, help="Run key (Sunday date).")) -> None:
    """Pre-run check (20:30): Claude sign-in, OpenRouter key and credit, search key, disk, Store, lock."""
    from clari5.check import describe_effect, run_prerun

    c = _ctx(ctx)
    svc = c.services()
    key = _run_key(c, run_key)
    if c.fixture:
        ok = lambda: (True, "")  # noqa: E731
        results = run_prerun(svc, claude=ok, extract_model=ok, search=ok, run_key=key)
    else:
        results = run_prerun(svc, run_key=key)
    _prerun_path(svc.settings, key).write_text(json.dumps([asdict(r) for r in results], indent=1), encoding="utf-8")
    for r in results:
        mark = typer.style("ok  ", fg=typer.colors.GREEN) if r.ok else typer.style("FAIL", fg=typer.colors.RED)
        if r.ok:
            typer.echo(f"{mark} {r.name}" + (f": {r.reason}" if r.reason else ""))
        else:
            typer.echo(f"{mark} {r.name}: {r.reason} -> {describe_effect(r.effect)}")
    if any(not r.ok and r.effect == "stop" for r in results):
        raise typer.Exit(2)


def _load_prerun(svc, key: str) -> list:
    from clari5.check import CheckResult

    p = _prerun_path(svc.settings, key)
    if not p.exists():
        return []
    return [CheckResult(**x) for x in json.loads(p.read_text(encoding="utf-8"))]


def _start(ctx: typer.Context, by: str, resume: bool, run_key: Optional[str], reread_failed: bool = False) -> None:
    from clari5.run.controller import RunController

    c = _ctx(ctx)
    svc = c.services()
    key = _run_key(c, run_key)
    rc = RunController(svc)
    rk = date.fromisoformat(key)
    res = rc.resume(by, _load_prerun(svc, key), rk, reread_failed) if resume else rc.start(by, _load_prerun(svc, key), rk)
    typer.echo(f"{res.status} {res.run_key} {res.detail}".strip())
    for k, v in (res.outputs or {}).items():
        typer.echo(f"  {k}: {v}")
    if res.status in ("locked", "stopped"):
        raise typer.Exit(3)


@app.command()
def run(ctx: typer.Context, by: str = typer.Option("scheduler", help="Who started the run."),
        run_key: Optional[str] = typer.Option(None, help="Run key (Sunday date).")) -> None:
    """Start the weekly run (21:00). Exits at once if another run holds the lock."""
    _start(ctx, by, False, run_key)


@app.command()
def resume(ctx: typer.Context, by: str = typer.Option("resume", help="Who resumed the run."),
           run_key: Optional[str] = typer.Option(None, help="Run key (Sunday date)."),
           reread_failed: bool = typer.Option(False, help="First read again the pages whose extraction failed.")) -> None:
    """Resume an unfinished run (04:00): only names with no result; window stays frozen."""
    _start(ctx, by, True, run_key, reread_failed)


@app.command("late-check")
def late_check(ctx: typer.Context, run_key: Optional[str] = typer.Option(None)) -> None:
    """At 07:00: alert the reviewer and backup person if the draft is not ready."""
    from clari5.check import check_draft_late
    from clari5.run.window import draft_due_time

    c = _ctx(ctx)
    svc = c.services()
    key = _run_key(c, run_key)
    due = draft_due_time(date.fromisoformat(key), svc.settings.run.schedule.draft_due, svc.clock.now().tzinfo)
    late = check_draft_late(svc, key, svc.clock.now(), due)
    typer.echo("draft late: alert sent" if late else "draft ready or not yet due")


@app.command()
def status(ctx: typer.Context, run_key: Optional[str] = typer.Option(None)) -> None:
    """Run state, batches, coverage, usage and edition state."""
    c = _ctx(ctx)
    store = c.store()
    key = _run_key(c, run_key)
    run = store.get_run(key)
    if not run:
        typer.echo(f"no run {key}")
        raise typer.Exit(0)
    typer.echo(f"run {key}: {run['state']}  window {run['window_start']}..{run['window_end']}  by {run['started_by']}")
    typer.echo("usage: " + ", ".join(f"{k}={v}" for k, v in (run["usage"] or {}).items()))
    for k, v in (run["notes"] or {}).items():
        typer.echo(f"note {k}: {v}")
    for b in store.batches(key):
        typer.echo(f"batch {b['id']}: {b['state']} {b.get('reason') or ''}".rstrip())
    counts: dict[str, int] = {}
    for cv in store.coverage(key):
        counts[cv["coverage"]] = counts.get(cv["coverage"], 0) + 1
    typer.echo("coverage: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    ed = store.get_edition(key)
    if ed:
        typer.echo(f"edition: {ed['state']} v{ed['version']}" + (" (archived)" if ed["archived"] else ""))


# ---- review -----------------------------------------------------------------------------------

def _review_call(fn, *a, **kw):
    from clari5.review import ReviewError

    try:
        return fn(*a, **kw)
    except ReviewError as e:
        _fail(str(e))


@app.command()
def review(ctx: typer.Context, run_key: Optional[str] = typer.Option(None)) -> None:
    """Move the Draft edition to InReview."""
    from clari5.review import start_review

    c = _ctx(ctx)
    ed = _review_call(start_review, c.services(), _run_key(c, run_key))
    typer.echo(f"edition {ed['run_key']}: {ed['state']}")


@app.command("apply-changes")
def apply_changes_cmd(ctx: typer.Context, change_list: Path = typer.Argument(..., exists=True, dir_okay=False)) -> None:
    """Apply a change list from the Report page. Edited or promoted text re-runs gates and the checker."""
    from clari5.review import apply_changes, load_change_list

    c = _ctx(ctx)
    data = _review_call(load_change_list, change_list)
    res = _review_call(apply_changes, c.services(), data)
    for a in res.accepted:
        typer.echo(f"accepted     {a}")
    for r in res.rejected:
        typer.secho(f"not accepted {r}", fg=typer.colors.YELLOW)
    typer.echo(f"new Draft version {res.version}: {res.paths.get('html')}")


@app.command()
def ingest(ctx: typer.Context) -> None:
    """Apply the change lists the Report's Send button left in data/inbox, oldest first.

    A file already applied is skipped, so sending twice changes nothing. Each list that applies makes a new
    Draft version, exactly as `apply-changes` does.
    """
    from clari5.learning import ingest as do

    c = _ctx(ctx)
    results = do(c.services())
    if not results:
        typer.echo("inbox empty")
        return
    for r in results:
        colour = {"applied": typer.colors.GREEN, "skipped": typer.colors.BLUE}.get(r.status, typer.colors.YELLOW)
        typer.secho(f"{r.status:8} {r.path.name}: {r.detail}", fg=colour)
        for a in r.accepted:
            typer.echo(f"    accepted     {a}")
        for x in r.rejected:
            typer.secho(f"    not accepted {x}", fg=typer.colors.YELLOW)
        if r.html:
            typer.echo(f"    report       {r.html}")
    if any(r.status == "refused" for r in results):
        raise typer.Exit(1)


@app.command()
def learn(ctx: typer.Context, show: bool = typer.Option(False, "--show", help="Print the digest as well.")) -> None:
    """Build what the reviews have taught, from the reviewer's accepted changes only.

    Reads the feedback log of the recent editions and writes data/learning/preferences.json (read by the
    writer step and the Finding order), preferences.md and proposals.md. Code gates and config/rules.yaml
    are never changed by this.
    """
    from clari5.learning.digest import build, write as write_digest

    c = _ctx(ctx)
    svc = c.services()
    if not svc.settings.run.learning.enabled:
        _fail("learning from reviews is off (learning.enabled in config/run.yaml)")
    digest = build(svc)
    paths = write_digest(svc, digest)
    editions = digest.get("editions") or []
    typer.echo(f"read {sum(digest.get('counts', {}).values())} changes from {len(editions)} "
               f"{'edition' if len(editions) == 1 else 'editions'}: {', '.join(editions) or 'none yet'}")
    for note in digest.get("notes", []):
        typer.echo(f"  - {note}")
    if not digest.get("notes"):
        typer.echo(f"  nothing to teach yet ({digest.get('rule', '')})")
    for k, v in paths.items():
        typer.echo(f"  {k}: {v}")
    if show:
        typer.echo(json.dumps(digest, indent=1, ensure_ascii=False))


@app.command()
def approve(ctx: typer.Context, reviewer: str = typer.Option(..., "--reviewer", help="Name of the approver."),
            run_key: Optional[str] = typer.Option(None),
            accept_incomplete: bool = typer.Option(False, "--accept-incomplete",
                                                   help="Approve with the red banner when regulator batches did not finish.")) -> None:
    """Approve the edition (needs the reviewer's name)."""
    from clari5.review import approve as do

    c = _ctx(ctx)
    ed = _review_call(do, c.services(), _run_key(c, run_key), reviewer, accept_incomplete)
    typer.echo(f"edition {ed['run_key']}: {ed['state']} by {ed['approved_by']}")


@app.command()
def publish(ctx: typer.Context, run_key: Optional[str] = typer.Option(None), by: str = typer.Option("")) -> None:
    """Publish an Approved edition: final Report, deck and vault notes. Sharing stays internal."""
    from clari5.review import publish as do

    c = _ctx(ctx)
    out = _review_call(do, c.services(), _run_key(c, run_key), by)
    typer.echo(f"edition {out['edition']['run_key']}: {out['edition']['state']}")
    for k, v in out["paths"].items():
        typer.echo(f"  {k}: {v}")


@app.command()
def reissue(ctx: typer.Context, note: str = typer.Option(..., "--note", help="One line: what changed."),
            run_key: Optional[str] = typer.Option(None), by: str = typer.Option("")) -> None:
    """Reopen a Published edition as a new Draft version for a reissue."""
    from clari5.review import reopen

    c = _ctx(ctx)
    ed = _review_call(reopen, c.services(), _run_key(c, run_key), note, by)
    typer.echo(f"edition {ed['run_key']}: {ed['state']} v{ed['version']}")


# ---- archive, search, takedown ------------------------------------------------------------------

@app.command()
def search(ctx: typer.Context, query: str = typer.Argument(...),
           include_archive: bool = typer.Option(False, "--include-archive", help="Also search archived editions.")) -> None:
    """Key-word search over Findings. Active month by default."""
    from clari5.archive import search as do

    c = _ctx(ctx)
    rows = do(c.services(), query, include_archive)
    if not rows:
        typer.echo("no results")
    for r in rows:
        flag = " [archive]" if r["archived"] else ""
        label = f" ({r['label']})" if r["label"] else ""
        typer.echo(f"{r['edition_date']}{flag} {r['finding_id']} {r['name']}: {r['title']}{label}\n    {r['url']}")


@app.command("vault-serve")
def vault_serve(ctx: typer.Context, port: int = typer.Option(8765, "--port", help="Local port (127.0.0.1 only)."),
                auto_ingest: Optional[bool] = typer.Option(
                    None, "--auto-ingest/--no-auto-ingest",
                    help="Apply a sent review at once. Default: learning.auto_ingest.")) -> None:
    """Local plain-language search over the Obsidian vault, used by the report's Search tab.

    Search is read-only. The Report's Send button also posts a review here; unless auto-ingest is off, it is
    applied in the background (`ingest`, then `learn`) and this window shows how it went.
    """
    from clari5.vaultsearch import serve

    c = _ctx(ctx)
    s = c.settings()
    lc = s.run.learning
    on = lc.auto_ingest if auto_ingest is None else auto_ingest
    runner = _auto_runner(c, s) if (on and lc.enabled) else None
    serve(s.vault_dir, s.data_dir / "vault_index", port, settings=s, runner=runner)


def _auto_runner(c: Ctx, s):
    """The background runner for a sent review, told the same data folder this command was given."""
    from clari5.learning.auto import AutoRunner

    options: list[str] = []
    for flag, value in (("--data-dir", c.data_dir), ("--vault-dir", c.vault_dir), ("--fixture", c.fixture),
                        ("--clock", c.clock_at)):
        if value:
            options += [flag, str(value)]
    return AutoRunner(s.project_dir, options, timeout=s.run.learning.auto_timeout_seconds)


@app.command()
def headlines(
    ctx: typer.Context,
    run_key: Optional[str] = typer.Option(None, help="Run key (Sunday date). Default: the current week."),
    all_runs: bool = typer.Option(False, "--all", help="Every edition in the Store."),
    category: Optional[str] = typer.Option(None, "--category", help="Category id, e.g. regulatory or top_banks."),
    out: Optional[Path] = typer.Option(None, "--out", help="Write to a .md or .csv file instead of the screen."),
) -> None:
    """Headlines of an edition: number, category, topic, one-line headline, link."""
    from clari5 import headlines as hl
    from clari5.rules import load_rules

    c = _ctx(ctx)
    labels = {x.id: x.label for x in load_rules().categories}
    if category and category not in labels:
        _fail(f"--category must be one of: {', '.join(labels)}")
    store = c.store()
    if all_runs:
        keys = [r["run_key"] for r in store.all("SELECT run_key FROM headlines GROUP BY run_key ORDER BY run_key")]
    else:
        keys = [_run_key(c, run_key)]
    items = [r for k in keys for r in hl.rows(store, k, category)]
    csv_out = bool(out) and out.suffix.lower() == ".csv"
    text = hl.to_csv(items, labels) if csv_out else hl.to_markdown(items, labels)
    if out:
        out.write_text(text, encoding="utf-8-sig" if csv_out else "utf-8")
        typer.echo(f"{len(items)} headlines written to {out}")
    else:
        typer.echo(text or "no headlines (they are saved when an edition is written)")


@app.command()
def rerender(
    ctx: typer.Context,
    run_key: Optional[str] = typer.Option(None, help="Run key (Sunday date). Default: the current week."),
    all_active: bool = typer.Option(False, "--all", help="Every active edition."),
) -> None:
    """Write the HTML Report again from its data file with the current template. No research, no Claude."""
    from clari5.render import _store_numbers, edition_dir, rerender_html, send_config

    c = _ctx(ctx)
    s = c.settings()
    if all_active:
        dirs = sorted(p for p in (s.editions_dir / "active").iterdir() if p.is_dir()) if (s.editions_dir / "active").exists() else []
    else:
        dirs = [edition_dir(s, _run_key(c, run_key))]
    numbers = _store_numbers(c.store())
    send = send_config(SimpleNamespace(settings=s))
    done = 0
    for d in dirs:
        for data_path in sorted(d.glob("clari5-weekly-*-v*.json")):
            typer.echo(f"written: {rerender_html(data_path, numbers, send)}")
            done += 1
    if not done:
        _fail("no edition data file found" + ("" if all_active else f" in {dirs[0]}"))


@app.command()
def vault(ctx: typer.Context) -> None:
    """Export every edition, Finding and name in the Store to the Obsidian vault (no duplicates)."""
    from clari5.vault import export_vault

    c = _ctx(ctx)
    root = export_vault(c.services())
    n = sum(1 for _ in (root / "Findings").rglob("*.md")) if (root / "Findings").exists() else 0
    typer.echo(f"vault: {n} Findings written to {root}")


@app.command()
def archive(ctx: typer.Context) -> None:
    """Move editions older than 31 days to the archive (read-only, nothing deleted)."""
    from clari5.archive import archive_old

    c = _ctx(ctx)
    moved = archive_old(c.services())
    typer.echo("archived: " + (", ".join(moved) if moved else "nothing"))


@app.command()
def restore(ctx: typer.Context, run_key: str = typer.Argument(...), by: str = typer.Option("")) -> None:
    """Restore an archived edition to the active view."""
    from clari5.archive import ArchiveError, restore as do

    c = _ctx(ctx)
    try:
        do(c.services(), run_key, by)
    except ArchiveError as e:
        _fail(str(e))
    typer.echo(f"restored {run_key}")


@app.command("delete-source")
def delete_source(ctx: typer.Context, domain: str = typer.Argument(..., help="Domain to remove, e.g. example.com."),
                  by: str = typer.Option(..., "--by", help="Who asked (legal takedown)."),
                  yes: bool = typer.Option(False, "--yes", help="Do not ask for confirmation.")) -> None:
    """Legal takedown: delete a source's snapshots and mark its Findings source-removed."""
    c = _ctx(ctx)
    if not yes and not typer.confirm(f"Delete all snapshots from {domain}?"):
        raise typer.Exit(1)
    n = c.store().delete_source(domain, by=by)
    typer.echo(f"removed {n} snapshots from {domain}")


@app.command()
def alert(ctx: typer.Context, test: bool = typer.Option(False, "--test", help="Send a test alert."),
          message: str = typer.Option("Test alert from clari5.", "--message")) -> None:
    """Send an alert to the reviewer and backup person (email or Teams, from data/.env)."""
    from clari5.alerts import make_alerter

    if not test:
        _fail("use --test to send a test alert")
    c = _ctx(ctx)
    s = c.settings()
    al = make_alerter(s, c.store())
    ok = al.send("test", message)
    typer.echo(f"{al.channel}: {'sent' if ok else 'FAILED'}")
    if not ok:
        raise typer.Exit(1)


@app.command("build-rules")
def build_rules() -> None:
    """Rebuild the extraction prompt and skill rules text from config/rules.yaml."""
    from clari5.rules.build import build

    for path in build().values():
        typer.echo(f"built {path}")


if __name__ == "__main__":
    app()
