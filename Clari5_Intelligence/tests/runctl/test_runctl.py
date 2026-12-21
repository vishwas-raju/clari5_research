"""Run-control cases (architecture spec §10 T2)."""

import sqlite3
import threading
import time
from datetime import date, timedelta

import pytest

from clari5.clock import FixedClock
from clari5.run.controller import RunController
from clari5.run.lock import RunLock
from clari5.run.window import compute_window, run_key_for

from clari5.extraction import ModelResponse
from runctl.harness import ScriptedModel, make_services

SUNDAY = "2026-12-20T21:00:00"


class FakeClaude:  # any non-None runner: writing is stubbed in these tests
    pass


@pytest.fixture
def clock():
    return FixedClock(SUNDAY)


def controller(tmp_path, clock, pid_alive=lambda pid: False, **kw):
    svc = make_services(tmp_path, clock, claude=kw.pop("claude", FakeClaude()), **kw)
    return RunController(svc, RunLock(svc.settings.lock_path, pid=4242, pid_alive=pid_alive)), svc


def test_run_key_and_window_rules():
    assert run_key_for(FixedClock(SUNDAY).now()) == date(2026, 12, 20)
    assert run_key_for(FixedClock("2026-12-21T04:00:00").now()) == date(2026, 12, 20)
    assert compute_window(date(2026, 12, 20), None) == (date(2026, 12, 13), date(2026, 12, 20))
    assert compute_window(date(2026, 12, 20), date(2026, 12, 6)) == (date(2026, 12, 6), date(2026, 12, 20))
    assert compute_window(date(2026, 12, 20), date(2026, 11, 5)) == (date(2026, 11, 20), date(2026, 12, 20))


def test_full_run_gives_coverage_for_every_name(tmp_path, clock):
    rc, svc = controller(tmp_path, clock)
    res = rc.start("scheduler")
    assert res.status == "draft_ready", svc.store.events("2026-12-20")
    cov = {c["name_id"]: c for c in svc.store.coverage("2026-12-20")}
    assert set(cov) == {"rbi", "mas", "sbi"}
    assert all(c["coverage"] == "found" for c in cov.values()), cov
    assert cov["mas"]["queries"] == ["MAS fraud"] and cov["rbi"]["queries"] == []  # feed first, no search
    batches = svc.store.batches("2026-12-20")
    assert {b["state"] for b in batches} == {"Done"}
    assert batches[0]["record"]["names"]["rbi"]["feeds"] == ["https://www.rbi.org.in/rss.xml"]
    assert len(svc.store.findings("2026-12-20", "to_writer")) == 3
    usage = svc.store.get_run("2026-12-20")["usage"]
    assert usage["kimi_tokens"] == 3300 and usage["search_calls"] == 2 and usage["fetches"] >= 4


def test_two_starts_at_once_second_exits(tmp_path, clock):
    rc, svc = controller(tmp_path, clock, pid_alive=lambda pid: True)
    svc.settings.lock_path.write_text('{"pid": 999, "started_at": "x", "run_key": "2026-12-20"}', encoding="utf-8")
    res = rc.start("backup person")
    assert res.status == "locked"
    assert svc.store.get_run("2026-12-20") is None  # no run data changed
    assert "live lock" in svc.store.events("2026-12-20")[0]["message"]


def test_lock_from_crashed_process_taken_over(tmp_path, clock):
    rc, svc = controller(tmp_path, clock, pid_alive=lambda pid: False)
    svc.settings.lock_path.write_text('{"pid": 999, "started_at": "x", "run_key": "2026-12-20"}', encoding="utf-8")
    res = rc.start()
    assert res.status == "draft_ready" and res.takeover
    assert any("took over" in e["message"] for e in svc.store.events("2026-12-20"))
    assert not svc.settings.lock_path.exists()


def test_resume_after_midnight_uses_frozen_window_and_only_missing_names(tmp_path, clock):
    model = ScriptedModel(tokens=1000)
    rc, svc = controller(tmp_path, clock, extract_model=model)
    # cap extraction tokens so that the first run stops after one name
    svc.rules = svc.rules.model_copy(update={"caps": svc.rules.caps.model_copy(update={"kimi_tokens": 1000})})
    rc.rules = svc.rules
    res = rc.start()
    run = svc.store.get_run("2026-12-20")
    assert run["notes"]["stopped_because"] == "kimi_tokens cap reached"
    cov = {c["name_id"]: c["result_code"] for c in svc.store.coverage("2026-12-20")}
    assert cov["rbi"] == "found" and cov["mas"] == "cap_reached" and cov["sbi"] == "cap_reached"
    assert {b["state"] for b in svc.store.batches("2026-12-20")} == {"Stopped"}
    assert res.status == "draft_ready"
    assert run["notes"]["incomplete_regulator_batches"]  # red banner input

    # Monday 04:00 resume with a raised cap; window stays frozen; run key stays the Sunday
    svc.store.set_run_state("2026-12-20", "research")
    clock.set("2026-12-21T04:00:00")
    svc.rules = svc.rules.model_copy(update={"caps": svc.rules.caps.model_copy(update={"kimi_tokens": 10**7})})
    rc2 = RunController(svc, RunLock(svc.settings.lock_path, pid=4243, pid_alive=lambda p: False))
    calls_before = len(model.calls)
    res2 = rc2.resume()
    assert res2.run_key == "2026-12-20"
    run2 = svc.store.get_run("2026-12-20")
    assert (run2["window_start"], run2["window_end"]) == ("2026-12-13", "2026-12-20")
    assert {r.name_id for r in model.calls[calls_before:]} == {"mas", "sbi"}  # only names with no result
    assert {b["state"] for b in svc.store.batches("2026-12-20")} == {"Done"}


def test_resume_does_nothing_when_done(tmp_path, clock):
    rc, svc = controller(tmp_path, clock)
    rc.start()
    clock.set("2026-12-21T04:00:00")
    n = len(svc.extract_model.calls)
    assert rc.resume().status == "done"
    assert len(svc.extract_model.calls) == n


def test_missed_week_catch_up(tmp_path, clock):
    rc, svc = controller(tmp_path, clock)
    svc.store.create_run("2026-12-06", date(2026, 11, 29), date(2026, 12, 6), "t", {})
    svc.store.set_run_state("2026-12-06", "draft_ready")
    rc.start()
    run = svc.store.get_run("2026-12-20")
    assert run["window_start"] == "2026-12-06"


def test_cut_off_with_regulator_batch_not_done(tmp_path):
    clock = FixedClock("2026-12-21T05:00:00")  # already at the cut-off
    rc, svc = controller(tmp_path, clock)
    res = rc.start("person")
    assert res.status == "draft_ready"  # writing still starts
    run = svc.store.get_run("2026-12-20")
    assert "cut-off" in run["notes"]["stopped_because"]
    assert run["notes"]["incomplete_regulator_batches"] == ["2026-12-20:regulators:1"]
    cov = {c["name_id"]: c["coverage"] for c in svc.store.coverage("2026-12-20")}
    assert cov == {"rbi": "not_searched", "mas": "not_searched", "sbi": "not_searched"}


def test_extraction_cap_reached_stops_batch_and_marks_not_searched(tmp_path, clock):
    rc, svc = controller(tmp_path, clock)
    svc.store.create_run("2026-12-20", date(2026, 12, 13), date(2026, 12, 20), "t", {})
    svc.store.add_usage("2026-12-20", kimi_tokens=svc.rules.caps.kimi_tokens)
    rc.start()
    cov = svc.store.coverage("2026-12-20")
    assert {c["result_code"] for c in cov} == {"cap_reached"}
    assert {c["coverage"] for c in cov} == {"not_searched"}


def test_search_key_invalid_uses_feeds_only(tmp_path, clock):
    from clari5.search import FakeSearch

    rc, svc = controller(tmp_path, clock, search=FakeSearch({"*bad_key*": True}))
    rc.start()
    cov = {c["name_id"]: c for c in svc.store.coverage("2026-12-20")}
    assert cov["rbi"]["coverage"] == "found"
    assert cov["mas"]["coverage"] == "failed" and cov["mas"]["result_code"] == "search_unavailable"
    assert svc.store.get_run("2026-12-20")["notes"]["search_unavailable"] is True


def test_search_error_loses_one_name_not_the_run(tmp_path, clock):
    from clari5.search import FakeSearch, SearchError

    class FlakySearch(FakeSearch):  # the provider answers 429 / 5xx / timeout for every query
        def search(self, query, since, until, count=10):
            raise SearchError("brave HTTP 503 after 3 tries")

    rc, svc = controller(tmp_path, clock, search=FlakySearch())
    res = rc.start("scheduler")
    assert res.status == "draft_ready", svc.store.events("2026-12-20")
    cov = {c["name_id"]: c for c in svc.store.coverage("2026-12-20")}
    assert set(cov) == {"rbi", "mas", "sbi"}
    assert cov["rbi"]["coverage"] == "found"
    assert cov["mas"]["coverage"] == "failed" and cov["mas"]["result_code"] == "search_unavailable"
    # one failed name does not turn search off for the whole run
    assert not (svc.store.get_run("2026-12-20")["notes"] or {}).get("search_unavailable")


def test_writer_waits_without_claude(tmp_path, clock):
    rc, svc = controller(tmp_path, clock, claude=None)
    res = rc.start()
    assert res.status == "waiting_for_writer"
    run = svc.store.get_run("2026-12-20")
    assert run["state"] == "waiting_for_writer" and run["notes"]["lead_failed"]


def test_store_locked_for_a_moment(tmp_path, clock):
    rc, svc = controller(tmp_path, clock)
    other = sqlite3.connect(svc.settings.store_path, timeout=5, isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    t = threading.Timer(1.0, lambda: other.execute("COMMIT"))
    t.start()
    assert rc.start().status == "draft_ready"
    t.join()
    other.close()


class EmptyThenGood(ScriptedModel):
    """A thinking model that gives an empty answer for one name (as Muse Ember did on long pages, 2026-12-14)."""

    def __init__(self, empty_for=("mas",)):
        super().__init__()
        self.empty_for = set(empty_for)

    def complete(self, req):
        if req.name_id in self.empty_for:
            self.calls.append(req)
            return ModelResponse("", 1000, 4000, self.model)
        return super().complete(req)


def test_reread_failed_pages_before_writing(tmp_path, clock):
    from clari5.extraction.tiers import Tier, TieredClient

    bad = EmptyThenGood()
    rc, svc = controller(tmp_path, clock, extract_model=bad)
    rc.start()
    cov = {c["name_id"]: c for c in svc.store.coverage("2026-12-20")}
    assert cov["mas"]["coverage"] != "found" and cov["rbi"]["coverage"] == "found"
    failed = svc.store.all("SELECT url FROM pages WHERE run_key = ? AND result_code = 'kimi_invalid_json'", ["2026-12-20"])
    assert failed

    # the run is stopped before writing; resume reads the failed pages again through the chain
    svc.store.set_run_state("2026-12-20", "research")
    good = ScriptedModel()
    svc.extract_model = TieredClient([Tier(EmptyThenGood(), "thinking"), Tier(good, "next")])
    rc2 = RunController(svc, RunLock(svc.settings.lock_path, pid=4243, pid_alive=lambda p: False))
    rc2.resume(reread_failed=True)
    cov = {c["name_id"]: c for c in svc.store.coverage("2026-12-20")}
    assert cov["mas"]["coverage"] == "found" and "re-read" in cov["mas"]["detail"]
    assert {r.name_id for r in good.calls} == {"mas"}            # only the failed page went on
    svc.store.set_run_state("2026-12-20", "research")
    assert rc2.reread_failed("2026-12-20")["pages"] == 0         # nothing left to re-read
    assert any("re-read" in e["message"] for e in svc.store.events("2026-12-20"))


def test_a_page_is_dated_by_the_runs_own_day_not_the_machines(tmp_path, clock, monkeypatch):
    """A saved page must parse the same way whenever it is replayed.

    Until 2026-12-21 the date reader bounded itself by the machine's own clock, so a page with no
    metadata date took one from its text as soon as the calendar passed that date. The recorded fixture
    week drifted five days after it was recorded. The run's clock bounds it now.
    """
    import clari5.run.controller as controller_module

    real, seen = controller_module.parse_html, []

    def spy(raw, url="", max_date=""):
        seen.append(max_date)
        return real(raw, url, max_date)

    monkeypatch.setattr(controller_module, "parse_html", spy)
    rc, svc = controller(tmp_path, clock)
    assert rc.start("scheduler").status == "draft_ready"
    assert seen and set(seen) == {"2026-12-20"}, "every page is dated by the run's own day"

    # the SBI page states 17/12/2026 in its text and carries no metadata date
    sbi = [f for f in svc.store.findings("2026-12-20") if f["name_id"] == "sbi"]
    assert sbi and str(sbi[0]["published_date"]) == "2026-12-17"
