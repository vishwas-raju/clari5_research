from datetime import datetime

import httpx
import pytest

from clari5.alerts import RecordingAlerter, TeamsAlerter, make_alerter
from clari5.check import MIN_DISK_BYTES, check_draft_late, run_prerun
from clari5.clock import FixedClock
from clari5.config import Secrets, load_settings
from clari5.run.controller import RunController
from clari5.run.lock import RunLock

from runctl.harness import make_services


@pytest.fixture
def svc(tmp_path):
    s = make_services(tmp_path, FixedClock("2026-12-20T20:30:00"), claude=object())
    s.alerter = RecordingAlerter(s.store)
    return s


def checks(svc, **over):
    ok = lambda: (True, "")  # noqa: E731
    kw = dict(claude=ok, extract_model=ok, search=ok, disk_free=lambda: MIN_DISK_BYTES + 1, lock_live=lambda: False)
    kw.update(over)
    return run_prerun(svc, run_key="2026-12-20", **kw)


def test_all_pass_no_alert(svc):
    res = checks(svc)
    assert all(r.ok for r in res) and len(res) == 6
    assert svc.store.alerts() == []


@pytest.mark.parametrize("over,effect", [
    ({"claude": lambda: (False, "not signed in")}, "writer_waits"),
    ({"extract_model": lambda: (False, "401")}, "stop"),
    ({"search": lambda: (False, "bad key")}, "no_search"),
    ({"disk_free": lambda: 1024}, "stop"),
    ({"lock_live": lambda: True}, "stop"),
])
def test_each_failure_alerts_with_effect(svc, over, effect):
    res = checks(svc, **over)
    failed = [r for r in res if not r.ok]
    assert len(failed) == 1 and failed[0].effect == effect
    alerts = svc.store.alerts("2026-12-20")
    assert len(alerts) == 1 and alerts[0]["kind"] == "pre-run check failed" and alerts[0]["ok"] is True


def test_extraction_failure_stops_run_before_research(svc):
    res = checks(svc, extract_model=lambda: (False, "401"))
    rc = RunController(svc, RunLock(svc.settings.lock_path, pid=1, pid_alive=lambda p: False))
    out = rc.start("scheduler", prerun=res)
    assert out.status == "stopped"
    assert svc.store.coverage("2026-12-20") == []


def test_search_failure_runs_feeds_only(svc):
    res = checks(svc, search=lambda: (False, "bad key"))
    rc = RunController(svc, RunLock(svc.settings.lock_path, pid=1, pid_alive=lambda p: False))
    rc.start("scheduler", prerun=res)
    cov = {c["name_id"]: c["result_code"] for c in svc.store.coverage("2026-12-20")}
    assert cov["rbi"] == "found" and cov["mas"] == "search_unavailable"
    assert svc.search.queries == []


def test_claude_failure_writer_waits(svc):
    res = checks(svc, claude=lambda: (False, "not signed in"))
    rc = RunController(svc, RunLock(svc.settings.lock_path, pid=1, pid_alive=lambda p: False))
    assert rc.start("scheduler", prerun=res).status == "waiting_for_writer"
    assert len(svc.store.findings("2026-12-20")) == 3  # research still ran


def test_late_draft_alert(svc):
    due = datetime.fromisoformat("2026-12-21T07:00:00+05:30")
    assert check_draft_late(svc, "2026-12-20", due, due)
    assert svc.store.alerts("2026-12-20")[0]["kind"] == "draft late"
    svc.store.create_run("2026-12-20", datetime(2026, 12, 13).date(), datetime(2026, 12, 20).date(), "t", {})
    svc.store.set_run_state("2026-12-20", "draft_ready")
    assert not check_draft_late(svc, "2026-12-20", due, due)


def test_teams_delivery_and_failure_recorded_without_secret(svc):
    sent = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200)))
    t = TeamsAlerter(svc.store, Secrets({"TEAMS_WEBHOOK_URL": "https://hook.example/abc"}), client)
    assert t.send("test", "hello")
    assert sent and b"hello" in sent[0].content
    bad = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    t2 = TeamsAlerter(svc.store, Secrets({"TEAMS_WEBHOOK_URL": "https://hook.example/secret-token-123"}), bad)
    assert not t2.send("test", "x")
    rec = svc.store.alerts("")[-1]
    assert rec["ok"] is False and "secret-token-123" not in rec["message"]


def test_make_alerter_defaults_to_recording(tmp_path):
    s = load_settings(data_dir=tmp_path, env={})
    assert isinstance(make_alerter(s, None), RecordingAlerter)
