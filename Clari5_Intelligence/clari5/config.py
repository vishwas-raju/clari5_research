"""Paths, run settings and secrets.

Secrets come from ``<data_dir>/.env`` (and the process environment). Only Python code reads them;
they are never passed to a model, written to a log or rendered.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel

from clari5 import PROJECT_DIR

CONFIG_DIR = PROJECT_DIR / "config"


class Schedule(BaseModel):
    run_weekday: int = 6
    pre_run_check: time = time(20, 30)
    start: time = time(21, 0)
    resume: time = time(4, 0)
    research_cutoff: time = time(5, 0)
    draft_due: time = time(7, 0)


class Workers(BaseModel):
    batches: int = 2
    fetch_total: int = 4
    fetch_per_host: int = 1
    host_delay_seconds: float = 10
    pdf_processes: int = 1
    extract_concurrency: int = 2


class People(BaseModel):
    reviewer: str = "Neeta Kini"
    backup: str = ""


class SearchCfg(BaseModel):
    provider: str = "brave"
    queries_per_name: int = 2


class OpenAlexCfg(BaseModel):
    mailto: str = ""


class ResearchCfg(BaseModel):
    """Differential research and fetch behaviour (2026-12-14 review)."""
    fetch_retries: int = 2               # retries after the first try (429 and 5xx only); paywalls are never retried
    reread_known_urls: bool = False      # False: an article URL read in an earlier run is not fetched again
    refused_skip_days: int = 30          # sign-in, CAPTCHA and paywall URLs are not tried again for this many days
    uncertain_date_floor: str = "2026-01-01"  # Findings with an uncertain date before this are ignored


class LearningCfg(BaseModel):
    """What the system learns from the reviewer's change lists. Nothing else teaches it.

    A pattern counts only after ``min_hits`` occurrences in at least ``min_editions`` editions, over the
    last ``editions`` editions, so one unusual week cannot skew the next Report.
    """
    enabled: bool = True
    editions: int = 8            # how many recent editions the digest reads
    min_hits: int = 3            # a pattern needs this many accepted changes
    min_editions: int = 2        # ... spread over this many editions
    max_boost: float = 1.0       # cap on the ordering nudge: it reorders Findings, never admits or blocks one
    max_sources: int = 20        # links added in the review that are watched every week
    retire_after: int = 3        # removals of Cards from a learned source before it is proposed for removal
    auto_ingest: bool = True     # Send applies the review itself (ingest, then learn); off: the reviewer runs them
    auto_timeout_seconds: int = 1800   # a background ingest or learn is given up on after this


class ModelsCfg(BaseModel):
    """Claude models, by CLI alias: an alias always means the newest model of that family."""
    steps: str = "opus"               # lead and writer steps, research mode
    steps_fallback: str = "sonnet"    # when the steps model is overloaded or unavailable
    checker: str = "sonnet"           # checker step (decision of the project owner, 2026-12-14)
    checker_fallback: str = "opus"
    step_timeout_seconds: int = 3600  # one Claude step (the writer needs most with three readers' Findings)

    def for_role(self, role: str) -> tuple[str, str]:
        """(model, fallback) for a Claude step."""
        return (self.checker, self.checker_fallback) if role == "checker" else (self.steps, self.steps_fallback)
    extract_fallback: str = "haiku"   # research extraction when OpenRouter is unavailable
    extract_mode: str = "panel"       # panel: every OpenRouter model reads every page | chain: first model still open
    extract_effort: str = "medium"    # OpenRouter thinking effort: low | medium | high ("" = model default)


class RunConfig(BaseModel):
    data_dir: str = "../data"
    vault_dir: str = "../vault"
    timezone: str = "Asia/Kolkata"
    schedule: Schedule = Schedule()
    workers: Workers = Workers()
    people: People = People()
    search: SearchCfg = SearchCfg()
    openalex: OpenAlexCfg = OpenAlexCfg()
    research: ResearchCfg = ResearchCfg()
    learning: LearningCfg = LearningCfg()
    models: ModelsCfg = ModelsCfg()
    user_agent: str = "Clari5-Intelligence/0.1"


SECRET_KEYS = (
    "OPENROUTER_API_KEY",
    "SEARCH_API_KEY",
    "SMTP_PASSWORD",
    "TEAMS_WEBHOOK_URL",
    "PERPLEXITY_API_KEY",
    "GEMINI_API_KEY",
)


SECRET_SUFFIXES = ("_API_KEY", "_PASSWORD", "_TOKEN", "_SECRET", "_WEBHOOK_URL")


def is_secret(key: str) -> bool:
    """Named secrets, and any key that looks like one (e.g. an old key left in data/.env)."""
    return key in SECRET_KEYS or key.upper().endswith(SECRET_SUFFIXES)


@dataclass(frozen=True)
class Secrets:
    """Values from data/.env. ``repr`` never shows secret values."""

    values: dict[str, str] = field(default_factory=dict)

    def get(self, key: str, default: str = "") -> str:
        return self.values.get(key) or default

    def has(self, key: str) -> bool:
        return bool(self.values.get(key))

    def __repr__(self) -> str:  # pragma: no cover - trivial
        shown = {k: ("***" if is_secret(k) else v) for k, v in self.values.items()}
        return f"Secrets({shown})"

    def redact(self, text: str) -> str:
        """Remove every secret value from ``text`` (used before logging errors)."""
        for k in [k for k in self.values if is_secret(k)]:
            v = self.values.get(k)
            if v and len(v) >= 4:
                text = text.replace(v, "***")
        return text


@dataclass
class Settings:
    project_dir: Path
    data_dir: Path
    vault_dir: Path
    run: RunConfig
    secrets: Secrets

    @property
    def config_dir(self) -> Path:
        return self.project_dir / "config"

    @property
    def store_path(self) -> Path:
        return self.data_dir / "store.db"

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / "snapshots"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def editions_dir(self) -> Path:
        return self.data_dir / "editions"

    @property
    def lock_path(self) -> Path:
        return self.data_dir / "run.lock"

    @property
    def env_path(self) -> Path:
        return self.data_dir / ".env"

    @property
    def inbox_dir(self) -> Path:
        """Change lists sent from the Report page, until ``clari5 ingest`` applies them."""
        return self.data_dir / "inbox"

    @property
    def learning_dir(self) -> Path:
        """What the reviewer's accepted changes have taught: learned sources and the digest."""
        return self.data_dir / "learning"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.snapshots_dir, self.runs_dir, self.editions_dir, self.vault_dir,
                  self.inbox_dir, self.learning_dir):
            p.mkdir(parents=True, exist_ok=True)


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_settings(
    project_dir: Path | None = None,
    data_dir: Path | str | None = None,
    vault_dir: Path | str | None = None,
    env: dict[str, str] | None = None,
    secrets: bool = True,
) -> Settings:
    """Load settings. Explicit arguments beat env vars, which beat ``config/run.yaml``."""
    project_dir = Path(project_dir or PROJECT_DIR)
    environ = dict(os.environ) if env is None else env
    run = RunConfig(**_load_yaml(project_dir / "config" / "run.yaml"))

    def resolve(explicit, env_key, cfg_value) -> Path:
        raw = explicit or environ.get(env_key) or cfg_value
        p = Path(raw)
        return (p if p.is_absolute() else (project_dir / p)).resolve()

    d = resolve(data_dir, "CLARI5_DATA_DIR", run.data_dir)
    v = resolve(vault_dir, "CLARI5_VAULT_DIR", run.vault_dir)
    if not secrets:  # e.g. the evidence tool server: never reads data/.env
        return Settings(project_dir=project_dir, data_dir=d, vault_dir=v, run=run, secrets=Secrets({}))
    file_values = {k: v2 for k, v2 in dotenv_values(d / ".env").items() if v2 is not None} if (d / ".env").exists() else {}
    merged = {**file_values}
    for k, val in environ.items():
        if k.startswith(("OPENROUTER_", "EXTRACT_", "SEARCH_", "SMTP_", "TEAMS_", "ALERT_", "PERPLEXITY_", "GEMINI_")):
            merged.setdefault(k, val)
    return Settings(project_dir=project_dir, data_dir=d, vault_dir=v, run=run, secrets=Secrets(merged))


# Research extraction (decision of the project owner, 2026-12-14): OpenRouter first, Claude Haiku as fallback.
# OPENROUTER_MODELS lists the OpenRouter models. With models.extract_mode "panel" (default) every model reads every
# page and the Findings are merged; with "chain" each page goes to the first model still open. The default is Muse
# Ember (free), Muse Ember (paid) and GLM 5.3 Flash, picked by a 24-page quality test on 2026-12-14. Each paid model is
# capped by OPENROUTER_PAID_BUDGET_USD (default 2 USD) per run.
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODELS = ("meta/muse-ember-1.1:free", "meta/muse-ember", "z-ai/glm-5.3-flash")
DEFAULT_PAID_BUDGET_USD = 2.0
EXTRACT_PROVIDERS = ("openrouter", "claude-haiku")


@dataclass(frozen=True)
class ExtractEndpoint:
    provider: str
    api_key: str
    base_url: str
    models: tuple[str, ...]

    @property
    def model(self) -> str:
        return self.models[0] if self.models else ""

    @property
    def key_name(self) -> str:
        return "OPENROUTER_API_KEY"

    def extra_body(self) -> dict:
        # Only providers that do not keep or train on the page text; JSON mode must be supported.
        return {"provider": {"data_collection": "deny", "require_parameters": True}}


def extract_endpoint(sec: "Secrets") -> ExtractEndpoint:
    provider = (sec.get("EXTRACT_PROVIDER", "") or "openrouter").strip().lower()
    if provider not in EXTRACT_PROVIDERS:
        raise ValueError(f"EXTRACT_PROVIDER must be one of {list(EXTRACT_PROVIDERS)}, not {provider!r}")
    raw = sec.get("OPENROUTER_MODELS", "") or ""
    models = tuple(m.strip() for m in raw.split(",") if m.strip()) or DEFAULT_OPENROUTER_MODELS
    return ExtractEndpoint(
        provider=provider,
        api_key=sec.get("OPENROUTER_API_KEY", "") or "",
        base_url=(sec.get("OPENROUTER_BASE_URL", "") or OPENROUTER_BASE_URL).rstrip("/"),
        models=models,
    )
