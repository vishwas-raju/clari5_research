"""Everything the run controller needs, behind one object. Live and fixture modes share the controller."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from clari5.clock import Clock
from clari5.config import Settings
from clari5.fetch import HttpTransport, SavedWebTransport, Transport
from clari5.fetch.safety import HostLimiter, Resolver, system_resolver
from clari5.extraction import ModelClient, OpenAICompatModel, ReplayModel
from clari5.parse.pdf import PdfQueue
from clari5.register import Register, Profile, load_customers, load_profile, load_register
from clari5.rules import Rules, load_rules, rules_version
from clari5.rules.build import prompt_body, prompt_version
from clari5.search import FakeSearch, SearchClient, make_search
from clari5.store import Store


@dataclass
class Services:
    settings: Settings
    clock: Clock
    store: Store
    rules: Rules
    register: Register
    profile: Profile
    customers: list[str]
    transport: Transport
    limiter: HostLimiter
    resolver: Resolver | None
    search: SearchClient | None
    extract_model: ModelClient | None
    claude: Any = None                  # ClaudeRunner (lead, writer, checker)
    alerter: Any = None                 # Alerter
    pdf_queue: PdfQueue | None = None
    prompt_text: str = ""
    prompt_version: str = ""
    batch_workers: int = 1
    lead_phase: Callable | None = None    # (services, run_key) -> None
    write_phase: Callable | None = None   # (services, run_key) -> None
    render_phase: Callable | None = None  # (services, run_key) -> dict of output paths
    sleep: Callable[[float], None] | None = None
    versions: dict = field(default_factory=dict)
    mode: str = "live"

    @property
    def regulator_domains(self) -> list[str]:
        return [d for e in self.register.entries if e.kind == "regulator" for d in e.domains]

    @property
    def analyst_domains(self) -> list[str]:
        return [d for e in self.register.entries if e.kind == "analyst" for d in e.domains]

    def close(self) -> None:
        if self.pdf_queue:
            self.pdf_queue.close()
        self.store.close()


def _versions(model: str) -> dict:
    return {"rules": rules_version(), "prompt": prompt_version(), "extract_model": model, "app": "clari5-0.1.0",
            "agents": "clari5-lead/writer/checker v1"}


def build_live_services(settings: Settings, clock: Clock) -> Services:
    from clari5.alerts import make_alerter
    from clari5.config import extract_endpoint
    from clari5.claude import CliClaude
    from clari5.learning.sources import merge_into_register

    rules = load_rules()
    sec = settings.secrets
    store = Store.open(settings, clock)
    effort = (sec.get("EXTRACT_HAIKU_EFFORT", "") or "").strip().lower()
    extract_model = build_extraction_chain(settings, sec, rules, effort)
    w = settings.run.workers
    model = extract_model.model if extract_model else ""
    svc = Services(
        settings=settings, clock=clock, store=store, rules=rules,
        register=merge_into_register(settings, load_register()), profile=load_profile(),
        customers=load_customers(), transport=HttpTransport(settings.run.user_agent),
        limiter=HostLimiter(w.fetch_total, w.fetch_per_host, w.host_delay_seconds), resolver=system_resolver,
        search=make_search(sec.get("SEARCH_PROVIDER", settings.run.search.provider), sec.get("SEARCH_API_KEY")),
        extract_model=extract_model, claude=CliClaude(settings.project_dir, settings.run.models), alerter=make_alerter(settings, store),
        pdf_queue=PdfQueue(w.pdf_processes, rules.limits.pdf_page_cap, rules.limits.pdf_timeout_seconds),
        prompt_text=prompt_body(), prompt_version=prompt_version(), batch_workers=w.batches,
        versions=_versions(model), mode="live",
    )
    _attach_phases(svc)
    return svc


def build_fixture_services(settings: Settings, clock: Clock, fixture: Path, pdf: bool = False) -> Services:
    """Saved web, saved search answers, saved extraction answers and scripted Claude answers. No network."""
    from clari5.alerts import RecordingAlerter
    from clari5.claude import ScriptedClaude

    fixture = Path(fixture)
    rules = load_rules()
    store = Store.open(settings, clock)
    meta = json.loads((fixture / "fixture.json").read_text(encoding="utf-8")) if (fixture / "fixture.json").exists() else {}
    model = meta["extract_model"]
    pv = meta.get("prompt_version") or prompt_version()
    reg_path = fixture / "register.yaml"
    svc = Services(
        settings=settings, clock=clock, store=store, rules=rules,
        register=load_register(reg_path if reg_path.exists() else None), profile=load_profile(),
        customers=meta.get("customers", load_customers()), transport=SavedWebTransport(fixture / "web"),
        limiter=HostLimiter(4, 1, 0), resolver=lambda host: ["93.184.216.34"],
        search=FakeSearch(fixture / "search.json"),
        extract_model=ReplayModel(fixture / "extraction", model, pv),
        claude=ScriptedClaude(fixture / "claude"), alerter=RecordingAlerter(store),
        pdf_queue=PdfQueue(1, rules.limits.pdf_page_cap, rules.limits.pdf_timeout_seconds) if pdf else None,
        prompt_text=prompt_body(), prompt_version=pv, batch_workers=1, sleep=lambda s: None,
        versions={**_versions(model), "prompt": pv}, mode="fixture",
    )
    _attach_phases(svc)
    return svc


def _attach_phases(svc: Services) -> None:
    from clari5.claude.steps import run_lead_step, run_writing
    from clari5.render import render_draft

    svc.lead_phase = run_lead_step
    svc.write_phase = run_writing
    svc.render_phase = render_draft


# used only when the OpenRouter price list cannot be read and a model is not marked free, so a budget still counts
FALLBACK_PRICE = (1.5e-6, 7.5e-6)


def build_extraction_chain(settings, sec, rules, effort: str = "", prices=None, catalog=None):
    """Research extraction from ``OPENROUTER_MODELS``, then Claude Haiku.

    ``models.extract_mode`` in run.yaml: ``panel`` (every OpenRouter model reads every page; Findings merged) or
    ``chain`` (each page goes to the first model still open). ``EXTRACT_PROVIDER=claude-haiku`` skips OpenRouter.
    A paid model (no ``:free``) is capped at ``OPENROUTER_PAID_BUDGET_USD`` per run. ``models.extract_effort`` sets
    the OpenRouter thinking effort for models that accept it. Returns None when nothing can run.
    """
    import shutil

    from clari5.config import DEFAULT_PAID_BUDGET_USD, extract_endpoint
    from clari5.extraction import OpenAICompatModel
    from clari5.extraction.fallback import ClaudeHaikuClient
    from clari5.extraction.panel import ReaderPanel
    from clari5.extraction.tiers import Tier, TieredClient, openrouter_catalog

    cfg = settings.run.models
    conc = settings.run.workers.extract_concurrency
    ep = extract_endpoint(sec)
    readers: list[Tier] = []
    if ep.provider == "openrouter" and ep.api_key:
        budget = float(sec.get("OPENROUTER_PAID_BUDGET_USD", "") or DEFAULT_PAID_BUDGET_USD)
        if catalog is None:
            catalog = openrouter_catalog() if prices is None else {}
        for m in ep.models:
            info = catalog.get(m) or {}
            params = set(info.get("supported_parameters") or [])
            body = dict(ep.extra_body())
            if cfg.extract_effort and (not info or "reasoning" in params):
                body["reasoning"] = {"effort": cfg.extract_effort}
            client = OpenAICompatModel(ep.api_key, ep.base_url, m, rules.caps.kimi_output_tokens, concurrency=conc,
                                       extra_body=body)
            if m.endswith(":free"):
                readers.append(Tier(client, m))
                continue
            if prices is not None and m in prices:
                p_in, p_out = prices[m]
            else:
                pr = info.get("pricing") or {}
                p_in, p_out = float(pr.get("prompt") or 0), float(pr.get("completion") or 0)
            if not (p_in or p_out):
                p_in, p_out = FALLBACK_PRICE
            readers.append(Tier(client, f"{m} (budget {budget:.2f} USD)", budget_usd=budget, price_in=p_in,
                                price_out=p_out))
    fb = (sec.get("EXTRACT_FALLBACK", "claude-haiku") or "claude-haiku").strip().lower()
    if fb not in ("claude-haiku", "none"):
        raise ValueError(f"EXTRACT_FALLBACK must be claude-haiku or none, not {fb!r}")
    haiku = None
    if (fb == "claude-haiku" or ep.provider == "claude-haiku") and shutil.which("claude"):
        alias = cfg.extract_fallback
        haiku = Tier(ClaudeHaikuClient(settings.data_dir / "tmp" / "claude-extract", concurrency=conc, effort=effort,
                                       alias=alias), f"Claude {alias}" + (f" ({effort})" if effort else ""))
    if cfg.extract_mode == "panel" and readers:
        return ReaderPanel(readers, haiku)
    tiers = readers + ([haiku] if haiku else [])
    return TieredClient(tiers) if tiers else None
