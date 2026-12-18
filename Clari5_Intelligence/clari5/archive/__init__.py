"""Active month and archive (product spec §8, D11).

Editions older than 31 days move from data/editions/active/<key> to data/editions/archive/<key>,
are marked archived in the Store and their files are set read-only. Nothing is deleted; evidence
snapshots stay in data/snapshots. An owner can restore an edition to the active view.
"""

from __future__ import annotations

import os
import shutil
import stat
from datetime import date, timedelta
from pathlib import Path

ACTIVE_DAYS = 31


class ArchiveError(Exception):
    pass


def _set_readonly(folder: Path, readonly: bool) -> None:
    for p in folder.rglob("*"):
        if p.is_file():
            os.chmod(p, stat.S_IREAD if readonly else stat.S_IREAD | stat.S_IWRITE)


def archive_old(svc, today: date | None = None) -> list[str]:
    today = today or svc.clock.now().date()
    cutoff = (today - timedelta(days=ACTIVE_DAYS)).isoformat()
    moved = []
    for ed in svc.store.editions(include_archived=False):
        if ed["run_key"] >= cutoff:
            continue
        archive_edition(svc, ed["run_key"])
        moved.append(ed["run_key"])
    return moved


def archive_edition(svc, run_key: str) -> None:
    ed = svc.store.get_edition(run_key)
    if not ed:
        raise ArchiveError(f"no edition {run_key}")
    if ed["archived"]:
        return
    src = svc.settings.editions_dir / "active" / run_key
    dst = svc.settings.editions_dir / "archive" / run_key
    if src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            _set_readonly(dst, False)
            shutil.rmtree(dst)
        shutil.move(str(src), str(dst))
        _set_readonly(dst, True)
    vals = {"archived": True, "archived_at": svc.store.now()}
    if ed["state"] == "Published":
        vals["state"] = "Archived"
    svc.store.upsert_edition(run_key, **vals)
    svc.store.log(run_key, "edition archived (read-only)")


def restore(svc, run_key: str, by: str = "") -> None:
    ed = svc.store.get_edition(run_key)
    if not ed or not ed["archived"]:
        raise ArchiveError(f"{run_key} is not in the archive")
    src = svc.settings.editions_dir / "archive" / run_key
    dst = svc.settings.editions_dir / "active" / run_key
    if src.exists():
        _set_readonly(src, False)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
    vals = {"archived": False, "archived_at": None}
    if ed["state"] == "Archived":
        vals["state"] = "Published"
    svc.store.upsert_edition(run_key, **vals)
    svc.store.log(run_key, f"edition restored to the active view by {by or 'owner'}")


def is_readonly(path: Path) -> bool:
    return not os.access(path, os.W_OK)


def search(svc, query: str, include_archive: bool = False, today: date | None = None, limit: int = 50) -> list[dict]:
    """Key-word search. Active month by default; archived editions only with include_archive."""
    today = today or svc.clock.now().date()
    since = (today - timedelta(days=ACTIVE_DAYS)).isoformat()
    rows = svc.store.search(query, since_run_key=since, include_archive=include_archive, limit=limit)
    return [{"edition_date": r["run_key"], "finding_id": r["id"], "name": r["name"],
             "title": r["title"] or r["claim"][:120], "url": r["url"], "archived": r["archived"],
             "label": "" if r["reviewed"] else svc.rules.labels.not_reviewed} for r in rows]
