"""Links the reviewer added become sources watched every week.

When "Add a page the run missed" is accepted and its Card survives the gates and the checker, the page's
site is written here. From the next run the site is treated as a watched name: its seed pages are fetched
AND it is searched with ``site:<domain>``, so later items from it can reach the Report on their own.

``config/register.yaml`` is never edited by code. Learned sources live in their own file
(``data/learning/review_sources.yaml``) and are merged on top of the register when a live run starts, so
removing one is deleting one entry and nothing else changes.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from clari5.fetch.safety import host_of
from clari5.register import RegisterEntry

SOURCES_NAME = "review_sources.yaml"
ID_PREFIX = "review-"
HEADER = (
    "# Sources learned from the reviewer's change lists (\"Add a page the run missed\").\n"
    "# Written by `clari5 apply-changes` / `clari5 ingest`; merged on top of config/register.yaml at run time.\n"
    "# Delete an entry to stop watching that site. config/register.yaml itself is never edited by code.\n"
)


class LearnedSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    domain: str
    seed_urls: list[str] = []
    category: str = ""
    added_by: str = ""
    added_run: str = ""
    added_at: str = ""
    removals: int = 0          # Cards from this source the reviewer later removed as not relevant
    retired: bool = False      # proposed for removal; it drops to the rotating tier

    @property
    def tier(self) -> int:
        return 2 if self.retired else 1


def sources_path(settings) -> Path:
    return settings.learning_dir / SOURCES_NAME


def domain_of(url: str) -> str:
    """The site a link belongs to, without ``www.``."""
    return host_of(url).removeprefix("www.").lower()


def _slug(domain: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", domain.lower()).strip("-")[:48] or "source"


def load_sources(settings) -> list[LearnedSource]:
    """Every learned source. A damaged or hand-edited file never stops a run: it is reported as empty."""
    path = sources_path(settings)
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        raw = data.get("sources") or []
        return [LearnedSource(**s) for s in raw if isinstance(s, dict)]
    except Exception:  # a broken file must not stop the weekly run
        return []


def save_sources(settings, sources: list[LearnedSource]) -> Path:
    path = sources_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump({"sources": [s.model_dump() for s in sources]}, sort_keys=False, allow_unicode=True)
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def known_domains(register) -> set[str]:
    """Sites the register already watches: a link to one of them teaches nothing new."""
    out: set[str] = set()
    for e in register.entries:
        for d in e.domains:
            out.add(d.removeprefix("www.").lower())
        if e.homepage:
            out.add(domain_of(e.homepage))
    return out - {""}


def add_source(settings, url: str, category: str, reviewer: str, run_key: str, register=None) -> tuple[bool, str]:
    """Remember the site of a reviewer's link. Returns (added, one-line note for the change log).

    A site already in the register, or one already learned, is not added again; the link is kept as another
    seed page for it. The cap in ``config/run.yaml`` (``learning.max_sources``) is never exceeded.
    """
    url = (url or "").strip()
    if not url.startswith("https://"):
        return False, "not watched: only https pages are watched"
    domain = domain_of(url)
    if not domain:
        return False, "not watched: no site in the link"
    if register is not None and domain in known_domains(register):
        return False, f"{domain} is already a watched name"
    cfg = settings.run.learning
    if not cfg.enabled:
        return False, "learning from reviews is switched off"
    sources = load_sources(settings)
    for s in sources:
        if s.domain == domain:
            if url not in s.seed_urls:
                s.seed_urls = (s.seed_urls + [url])[-5:]   # the five most recent pages from this site
                save_sources(settings, sources)
            return False, f"{domain} is already watched; this page was added to it"
    if len(sources) >= cfg.max_sources:
        return False, (f"not watched: already watching {cfg.max_sources} learned sources "
                       f"(learning.max_sources in config/run.yaml)")
    sources.append(LearnedSource(
        id=f"{ID_PREFIX}{_slug(domain)}", name=domain, domain=domain, seed_urls=[url], category=category or "",
        added_by=reviewer or "", added_run=run_key or "",
        added_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    ))
    save_sources(settings, sources)
    return True, f"{domain} is now watched every week"


def note_removal(settings, url: str) -> str:
    """The reviewer removed a Card that came from a learned source. After ``learning.retire_after`` of those
    the source drops to the rotating tier and is listed for removal. This too comes only from the review."""
    domain = domain_of(url or "")
    if not domain:
        return ""
    sources = load_sources(settings)
    for s in sources:
        if s.domain == domain:
            s.removals += 1
            if s.removals >= settings.run.learning.retire_after and not s.retired:
                s.retired = True
                save_sources(settings, sources)
                return f"{domain} was retired to the rotating tier after {s.removals} removals"
            save_sources(settings, sources)
            return ""
    return ""


def register_entries(settings) -> list[RegisterEntry]:
    """Learned sources as register entries, for the weekly run.

    Both halves of the decision are here: ``listing_pages`` re-reads the pages the reviewer gave, and
    ``queries`` searches the site for anything new. A retired source is tier 2, so it rotates instead of
    running every week.
    """
    out: list[RegisterEntry] = []
    for s in load_sources(settings):
        if not s.domain:
            continue
        out.append(RegisterEntry(
            id=s.id, name=s.name, group="learned", **{"pass": "C"}, kind="lead", type="source", tier=s.tier,
            regions=["Global"], locale="UNKNOWN", source_rank=3, domains=[s.domain],
            listing_pages=list(s.seed_urls), queries=[f"site:{s.domain} fraud OR AML OR payments OR regulation"],
            note=f"added in the review of {s.added_run or 'an earlier edition'} by {s.added_by or 'the reviewer'}",
        ))
    return out


def merge_into_register(settings, register):
    """Register plus learned sources. A learned entry whose id or name clashes with the register is dropped,
    so a hand-written name always wins and ``load_register``'s uniqueness rules still hold."""
    from clari5.register import Register

    if not settings.run.learning.enabled:
        return register
    learned = register_entries(settings)
    if not learned:
        return register
    taken_ids = {e.id for e in register.entries}
    taken_names = {e.name.lower() for e in register.entries}
    taken_domains = known_domains(register)
    keep = [e for e in learned
            if e.id not in taken_ids and e.name.lower() not in taken_names and e.domains[0] not in taken_domains]
    return Register(entries=register.entries + keep) if keep else register
