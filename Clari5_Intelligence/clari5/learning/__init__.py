"""The review feedback loop: the Report page sends a change list here, and the next run is the better for it.

The reviewer's change list is the ONLY input. Vault notes, comments after publish, approve and publish
events and Cards left untouched teach nothing: silence is not approval. Only changes that were accepted
(they passed the same code gates and the checker) become preferences; a rejected change is kept for
diagnosis only.

Three pieces:

* this module  - the inbox: the Report posts a change list, ``clari5 ingest`` applies it.
* ``sources``  - links added with "Add a page the run missed" become sources watched every week.
* ``digest``   - accepted changes become a small preferences file for the writer and the Finding order.

Nothing here can change a code gate, ``config/rules.yaml`` or ``config/register.yaml``.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

CHANGE_LIST_MAX_BYTES = 2_000_000   # a change list is small; anything larger is refused by the local server
TOKEN_NAME = "send_token.txt"
INGESTED_NAME = "ingested.json"
APPLIED_DIR = "applied"
REFUSED_DIR = "refused"


class InboxError(ValueError):
    """The posted or saved file is not a usable change list."""


# ---- the token the Report page sends with a change list ------------------------------------------

def send_token(settings, create: bool = True) -> str:
    """A token shared by the Report page and the local server, so no other local page can post a review.

    It is not a secret about the business: it only allows writing a change list into the inbox, which a
    person still has to apply with ``clari5 ingest``. It is stable, so older Reports keep working.
    """
    path = settings.learning_dir / TOKEN_NAME
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    if not create:
        return ""
    token = secrets.token_hex(16)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    return token


def token_ok(settings, given: str) -> bool:
    """True when the token matches, or when no token has been made yet (nothing to check against)."""
    want = send_token(settings, create=False)
    return True if not want else secrets.compare_digest(want, (given or "").strip())


# ---- the shape of a change list -------------------------------------------------------------------

def check_change_list(data) -> dict:
    """Refuse anything that is not a change list before it reaches the inbox. Values are checked again,
    one by one, when ``apply-changes`` runs: this is only the shape."""
    if not isinstance(data, dict):
        raise InboxError("not a change list: expected an object")
    run_key = str(data.get("run_key") or "")
    if len(run_key) != 10 or run_key[4] != "-" or run_key[7] != "-":
        raise InboxError("not a change list: run_key must be a date like 2026-12-20")
    changes = data.get("changes")
    if not isinstance(changes, list) or not changes:
        raise InboxError("not a change list: changes must be a list with at least one change")
    if not all(isinstance(c, dict) for c in changes):
        raise InboxError("not a change list: every change must be an object")
    try:
        int(data.get("edition_version", 1))
    except (TypeError, ValueError):
        raise InboxError("not a change list: edition_version must be a number") from None
    return data


# ---- the inbox -------------------------------------------------------------------------------------

def _digest_of(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def save_change_list(settings, raw: bytes) -> tuple[Path, str]:
    """Write one posted change list into ``data/inbox``. Returns (path, sha256).

    The same file sent twice keeps one copy, so pressing Send again cannot apply a review twice.
    """
    if len(raw) > CHANGE_LIST_MAX_BYTES:
        raise InboxError("change list too large")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InboxError(f"not readable as JSON: {e}") from None
    check_change_list(data)
    sha = _digest_of(raw)
    inbox = settings.inbox_dir
    inbox.mkdir(parents=True, exist_ok=True)
    version = str(data.get("edition_version", 1))
    path = inbox / f"changes-{data['run_key']}-v{version}-{sha[:8]}.json"
    if not path.exists():
        path.write_bytes(raw)
    return path, sha


def _ingested(settings) -> dict:
    path = settings.learning_dir / INGESTED_NAME
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _remember_ingested(settings, sha: str, entry: dict) -> None:
    path = settings.learning_dir / INGESTED_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    data = _ingested(settings)
    data[sha] = entry
    path.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")


def already_ingested(settings, sha: str) -> bool:
    return sha in _ingested(settings)


@dataclass
class IngestResult:
    """One change list the inbox held."""
    path: Path
    status: str                      # applied | skipped | refused
    detail: str = ""
    version: int = 0
    accepted: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    html: str = ""                   # the Report written for the new version, so the reviewer can open it

    @property
    def ok(self) -> bool:
        return self.status in ("applied", "skipped")


def pending_files(settings) -> list[Path]:
    inbox = settings.inbox_dir
    if not inbox.exists():
        return []
    return sorted(p for p in inbox.glob("changes-*.json") if p.is_file())


def _move(path: Path, folder: str) -> Path:
    dest_dir = path.parent / folder
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / path.name
    if dest.exists():
        dest.unlink()
    path.replace(dest)
    return dest


def ingest(svc, apply_fn=None) -> list[IngestResult]:
    """Apply every change list waiting in the inbox, oldest first.

    A file already applied is skipped, so Send twice or a re-run of ``ingest`` changes nothing. An applied
    file moves to ``inbox/applied``; one that cannot be used moves to ``inbox/refused`` with the reason, so
    the inbox always shows what is still waiting.
    """
    from clari5.review import ReviewError, apply_changes

    apply_fn = apply_fn or apply_changes
    settings = svc.settings
    settings.learning_dir.mkdir(parents=True, exist_ok=True)
    out: list[IngestResult] = []
    for path in pending_files(settings):
        raw = path.read_bytes()
        sha = _digest_of(raw)
        if already_ingested(settings, sha):
            out.append(IngestResult(_move(path, APPLIED_DIR), "skipped", "already applied"))
            continue
        try:
            data = check_change_list(json.loads(raw.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError, InboxError) as e:
            out.append(IngestResult(_move(path, REFUSED_DIR), "refused", str(e)))
            continue
        try:
            res = apply_fn(svc, data)
        except ReviewError as e:
            out.append(IngestResult(_move(path, REFUSED_DIR), "refused", str(e)))
            continue
        _remember_ingested(settings, sha, {
            "file": path.name, "run_key": data["run_key"], "new_version": res.version,
            "reviewer": data.get("reviewer", ""), "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "accepted": len(res.accepted), "rejected": len(res.rejected),
        })
        out.append(IngestResult(_move(path, APPLIED_DIR), "applied", f"new Draft version {res.version}",
                                res.version, list(res.accepted), list(res.rejected),
                                str((getattr(res, "paths", None) or {}).get("html", "") or "")))
    return out
