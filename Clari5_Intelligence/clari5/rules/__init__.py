"""The rules module (PROTECTED). Loads config/rules.yaml once; every gate reads it from here."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, field_validator

from clari5 import PROJECT_DIR

RULES_PATH = PROJECT_DIR / "config" / "rules.yaml"

COVERAGE_VALUES = ("found", "nothing_new", "failed", "not_checked", "partial", "not_searched", "no_change")

COVERAGE_WORDS = {
    "found": "Found",
    "nothing_new": "Nothing new",
    "failed": "Failed",
    "not_checked": "Not checked",
    "partial": "Partial",
    "not_searched": "Not searched",
    "no_change": "No change",
}


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class WindowRules(_Frozen):
    days: int
    slack_days: int
    max_catchup_days: int
    late_max_days: int
    background_max: int


class Limits(_Frozen):
    relevance_limit: int
    max_cards: int
    max_findings_per_page: int
    max_tiles: int
    max_actions: int
    checker_batch: int
    pdf_page_cap: int
    pdf_timeout_seconds: int
    store_index_max: int
    pages_per_name: int


class Caps(_Frozen):
    kimi_tokens: int
    kimi_output_tokens: int
    search_calls: int
    fetches: int
    claude_steps: int


class DuplicateRules(_Frozen):
    similarity_limit: int
    near_miss_margin: int
    lookback_days: int


class DateRules(_Frozen):
    day_first_regions: list[str]
    month_first_regions: list[str]


class PaidRules(_Frozen):
    paid_domains: list[str]
    licensed_domains: list[str]


class Labels(_Frozen):
    vendor_claim: str
    analyst_view: str
    paid: str
    preview_only: str
    late: str
    background: str
    edge_of_window: str
    date_uncertain: str
    not_reviewed: str
    proposal: str
    vulnerability: str
    fraud_method: str


class Entry(_Frozen):
    id: str
    label: str


class ResultCodeRule(_Frozen):
    action: str
    coverage: str

    @field_validator("coverage")
    @classmethod
    def _cov(cls, v: str) -> str:
        if v not in COVERAGE_VALUES:
            raise ValueError(f"unknown coverage value {v!r}")
        return v


class Rules(_Frozen):
    version: int
    window: WindowRules
    limits: Limits
    caps: Caps
    duplicate: DuplicateRules
    dates: DateRules
    source_ranks: dict[int, str]
    labels: Labels
    paid: PaidRules
    customers_file: str
    categories: list[Entry]
    views: list[Entry]
    tags: list[str]
    confidence: list[str]
    competitor_fit: list[str]
    tile_types: list[str]
    finding_status: list[str]
    lead_topics: list[str]
    check_verdicts: list[str]
    relevance_reasons: list[str]
    feedback_reasons: list[str]
    result_codes: dict[str, ResultCodeRule]
    coverage_precedence: list[str]
    instruction_patterns: list[str]

    @field_validator("instruction_patterns")
    @classmethod
    def _compile_check(cls, v: list[str]) -> list[str]:
        for p in v:
            re.compile(p, re.I)
        return v

    # ---- helpers -------------------------------------------------------
    @property
    def category_ids(self) -> list[str]:
        return [c.id for c in self.categories]

    def category_label(self, cid: str) -> str:
        for c in self.categories + self.views:
            if c.id == cid:
                return c.label
        raise KeyError(cid)

    def coverage_for(self, code: str) -> str:
        return self.result_codes[code].coverage

    def is_result_code(self, code: str) -> bool:
        return code in self.result_codes

    def is_paid_domain(self, host: str) -> bool:
        host = host.lower()
        licensed = any(host == d or host.endswith("." + d) for d in self.paid.licensed_domains)
        paid = any(host == d or host.endswith("." + d) for d in self.paid.paid_domains)
        return paid and not licensed

    def best_coverage(self, values: list[str]) -> str:
        values = [v for v in values if v != "no_change"]
        if not values:
            return "nothing_new"
        return min(values, key=lambda v: self.coverage_precedence.index(v))


def file_hash(path: Path = RULES_PATH) -> str:
    """SHA-256 of the file with line endings normalised (Git autocrlf must not change it)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_rules_from(path: Path) -> Rules:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    rules = Rules(**data)
    unknown = [c for c in rules.coverage_precedence if c not in COVERAGE_VALUES]
    if unknown:
        raise ValueError(f"unknown coverage values in coverage_precedence: {unknown}")
    if len(rules.categories) + len(rules.views) != 12:
        raise ValueError("the menu must have 12 entries: 10 categories and 2 views")
    return rules


@lru_cache(maxsize=1)
def load_rules() -> Rules:
    return load_rules_from(RULES_PATH)


def rules_version() -> str:
    """Short id of the rules file content, stamped on every Report."""
    return f"v{load_rules().version}-{file_hash()[:12]}"
