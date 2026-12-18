"""Source register, product profile and customer allow-list."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from clari5 import PROJECT_DIR

CONFIG_DIR = PROJECT_DIR / "config"
PASS_ORDER = ("A", "B", "C")
BATCH_SIZE = 8


class RegisterEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    name: str
    group: str
    pass_: str = Field(alias="pass")
    kind: str
    type: str
    tier: int
    regions: list[str]
    locale: str
    source_rank: int
    aliases: list[str] = []
    homepage: str = ""
    domains: list[str] = []
    feeds: list[str] = []
    listing_pages: list[str] = []
    queries: list[str] = []
    kev: bool = False
    issn: str = ""
    note: str = ""
    legal_name: str = ""

    @property
    def all_names(self) -> list[str]:
        names = [self.name, *self.aliases]
        if self.legal_name:
            names.append(self.legal_name)
        return names

    def search_queries(self, max_queries: int = 2) -> list[str]:
        """Public search terms only: name, alias or domain. Never profile or customer data."""
        if self.queries:
            return self.queries[:max_queries]
        q = [f'"{self.name}" fraud OR AML OR regulation OR payments']
        if self.domains:
            q.append(f"site:{self.domains[0]}")
        elif self.aliases:
            q.append(f'"{self.aliases[0]}"')
        return q[:max_queries]


class RegisterError(ValueError):
    pass


class Register(BaseModel):
    entries: list[RegisterEntry]

    def by_id(self, eid: str) -> RegisterEntry:
        for e in self.entries:
            if e.id == eid:
                return e
        raise KeyError(eid)

    def due(self, run_key: date) -> list[RegisterEntry]:
        return [e for e in self.entries if is_due(e, run_key)]


def _rotation_slot(entry_id: str) -> int:
    return int(hashlib.sha256(entry_id.encode()).hexdigest(), 16) % 4


def week_index(run_key: date) -> int:
    return run_key.toordinal() // 7


def is_due(entry: RegisterEntry, run_key: date) -> bool:
    """Tier 1: every run. Tier 2: one run in four, by a stable slot per name."""
    if entry.tier == 1:
        return True
    return week_index(run_key) % 4 == _rotation_slot(entry.id)


def load_register(path: Path | None = None) -> Register:
    path = path or CONFIG_DIR / "register.yaml"
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    reg = Register(entries=[RegisterEntry(**e) for e in data.get("entries", [])])
    _check_unique(reg)
    return reg


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def _check_unique(reg: Register) -> None:
    seen_id: dict[str, str] = {}
    seen_name: dict[str, str] = {}
    problems = []
    for e in reg.entries:
        if e.id in seen_id:
            problems.append(f"duplicate id {e.id!r}: {seen_id[e.id]!r} and {e.name!r}")
        seen_id[e.id] = e.name
        for n in {_norm(e.name), _norm(e.legal_name)} - {""}:
            if n in seen_name and seen_name[n] != e.id:
                problems.append(f"duplicate name {n!r}: entries {seen_name[n]!r} and {e.id!r}")
            seen_name[n] = e.id
        if e.pass_ not in PASS_ORDER:
            problems.append(f"{e.id}: pass must be A, B or C")
        if e.tier not in (1, 2):
            problems.append(f"{e.id}: tier must be 1 or 2")
    if problems:
        raise RegisterError("; ".join(problems))


# ---- profile and customers (Claude and code only) -------------------------


class ProfileArea(BaseModel):
    area: str
    modules: list[str]


class Profile(BaseModel):
    areas: list[ProfileArea]

    @property
    def modules(self) -> list[str]:
        return [m for a in self.areas for m in a.modules]


def load_profile(path: Path | None = None) -> Profile:
    path = path or CONFIG_DIR / "profile.yaml"
    with path.open(encoding="utf-8") as f:
        return Profile(**yaml.safe_load(f))


def load_customers(path: Path | None = None) -> list[str]:
    path = path or CONFIG_DIR / "customers.yaml"
    with path.open(encoding="utf-8") as f:
        return list((yaml.safe_load(f) or {}).get("customers") or [])
