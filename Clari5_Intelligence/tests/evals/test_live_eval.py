"""Live eval: the extraction chain (OpenRouter, then Claude Haiku) and Claude on the saved week, 3 times (architecture spec §10).

Skipped unless data/.env has OPENROUTER_API_KEY and the claude CLI is signed in. Run with:
    uv run pytest -m live tests/evals
"""

import shutil
from pathlib import Path

import pytest

from clari5.config import extract_endpoint, load_settings
from clari5.evals import run_live_eval

WEEK = Path(__file__).resolve().parents[1] / "fixtures" / "week1"


@pytest.mark.live
def test_live_week1_three_runs():
    settings = load_settings()
    ep = extract_endpoint(settings.secrets)
    if not ep.api_key:
        pytest.skip(f"{ep.key_name} is not in data/.env")
    if shutil.which("claude") is None:
        pytest.skip("claude CLI not found")
    reports = run_live_eval(settings, WEEK, runs=3)
    for i, rep in enumerate(reports, 1):
        assert rep.metrics["status"] == "draft_ready", (i, rep.metrics)
        assert rep.ok, (i, [(r.name, r.detail) for r in rep.failed()])          # must-pass: all pass
        assert rep.metrics["quote_match_rate"] >= 0.90, (i, rep.metrics)         # quote match at least 90%
        assert rep.metrics["key_findings_kept"] >= 0.80, (i, rep.metrics)        # key Findings kept at least 80%
