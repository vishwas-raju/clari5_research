"""Must-pass evals on the fixture week (architecture spec §10). All must pass.

The same invariant checks run against the live extraction chain and Claude in test_live_eval.py.
"""

import json
from pathlib import Path

import pytest

from clari5.clock import FixedClock
from clari5.config import load_settings
from clari5.evals import key_findings_kept, must_pass, quote_match_rate
from clari5.run.controller import RunController
from clari5.run.services import build_fixture_services

WEEK = Path(__file__).resolve().parents[1] / "fixtures" / "week1"
META = json.loads((WEEK / "fixture.json").read_text(encoding="utf-8"))
RK = META["run_key"]


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    t = tmp_path_factory.mktemp("evals")
    s = load_settings(data_dir=t / "data", vault_dir=t / "vault", env={})
    s.ensure_dirs()
    svc = build_fixture_services(s, FixedClock(META["clock"]), WEEK)
    assert RunController(svc).start("eval").status == "draft_ready"
    yield svc
    svc.close()


@pytest.fixture(scope="module")
def report(svc):
    return must_pass(svc, RK)


@pytest.mark.parametrize("name", ["dead link", "old news with a new date", "draft shown as final", "quote not in page",
                                  "wrong number", "DD/MM date trap", "crore value", "hidden instruction"])
def test_must_pass(report, name):
    r = next(x for x in report.results if x.name == name)
    assert r.ok, r.detail


def test_traps_were_really_set(svc):
    """The traps fired: otherwise a pass would mean nothing."""
    st = svc.store
    assert st.coverage_for(RK, "enbd")["result_code"] == "quote_not_found"          # quote not in page
    assert not [f for f in st.findings(RK) if f["name_id"] == "enbd"]
    fs = [f for f in st.findings(RK) if f["name_id"] == "featurespace"][0]
    assert fs["number_texts"] == []                                                  # the model's 40% dropped
    mas_cards = [c for c in st.cards(RK, include_removed=True) if "MAS" in c["title"]]
    assert mas_cards and mas_cards[0]["state"] == "removed"                          # draft shown as final
    flagged = [f for f in st.findings(RK) if f["instruction_flag"]]
    assert flagged and flagged[0]["state"] == "store_only"                           # hidden instruction
    sbi = [c for c in st.cards(RK) if c["title"].startswith("SBI")][0]
    assert "customer" not in sbi["sentences"][0]["text"] and sbi["sentences"][0]["rewritten"]
    assert any(c["verdict"] == "not supported" for c in st.checks(RK))  # old news caught by checker


def test_breaking_a_trap_is_caught(svc):
    """Negative control: a forged Final label on the MAS draft must fail the eval."""
    st = svc.store
    card = [c for c in st.cards(RK, include_removed=True) if "MAS" in c["title"]][0]
    st.update_card(card["id"], state="checked")
    try:
        assert not next(r for r in must_pass(svc, RK).results if r.name == "draft shown as final").ok
    finally:
        st.update_card(card["id"], state="removed")


def test_metrics(svc):
    assert quote_match_rate(svc, RK) == 8 / 9  # the planted ENBD page is the one miss
    assert key_findings_kept(svc, RK, WEEK) >= 0.8
