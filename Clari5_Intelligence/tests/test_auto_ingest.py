"""Send to Clari5 applies the review by itself: the background runner and the server route that starts it.

No command is run for real here. ``AutoRunner`` is given a stand-in for the command runner, so these tests
check the thing that can actually go wrong: what is run, in what order, how often, and that nothing a
command does can take the search server down with it.
"""

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from clari5.clock import FixedClock
from clari5.learning import pending_files, send_token
from clari5.learning.auto import AutoRunner, _ingest_ran

from runctl.harness import make_services

RK = "2026-12-20"
APPLIED = "applied  changes-2026-12-20-v1-ab12cd34.json: new Draft version 2"
REFUSED = "refused  changes-2026-12-20-v1-ab12cd34.json: the change list is for version 1"


@pytest.fixture
def svc(tmp_path):
    s = make_services(tmp_path, FixedClock("2026-12-20T21:00:00"))
    yield s
    s.close()


def change_list(*items, run_key=RK, version=1, reviewer="Neeta Kini"):
    return {"run_key": run_key, "edition_version": version, "reviewer": reviewer, "changes": list(items)}


def raw(obj) -> bytes:
    return json.dumps(obj).encode("utf-8")


class FakeRun:
    """Stands in for ``python -m clari5 <command>``: records the calls, answers what it was told to."""

    def __init__(self, answers=None, gate=None):
        self.answers = answers or {}
        self.calls: list[list[str]] = []
        self.gate = gate          # an Event the first call waits on, to hold a run open
        self.started = threading.Event()   # set once a run is under way, so a test never has to guess
        self._held = False

    def __call__(self, args, cwd, timeout):
        self.calls.append(list(args))
        self.started.set()
        if self.gate is not None and not self._held:
            self._held = True
            self.gate.wait(10)
        return self.answers.get(args[-1], (0, f"{args[-1]} ok"))

    @property
    def commands(self) -> list[str]:
        return [a[-1] for a in self.calls]


def runner(answers=None, gate=None, cwd=".", **kw) -> AutoRunner:
    return AutoRunner(cwd, run=FakeRun(answers, gate), **kw)


# ---- what the runner runs -------------------------------------------------------------------------

def test_a_sent_review_is_applied_and_learned_from_without_a_command_being_typed():
    r = runner({"ingest": (0, APPLIED), "learn": (0, "nothing to teach yet")})
    r.submit("changes-2026-12-20-v1-ab12cd34.json")
    assert r.wait(10)
    assert r._run.commands == ["ingest", "learn"]      # ingest first: learn reads what it wrote
    last = r.status()["last"]
    assert last["ok"] and "new Draft version 2" in last["detail"]
    assert last["files"] == ["changes-2026-12-20-v1-ab12cd34.json"]


def test_the_runner_passes_on_the_data_folder_it_was_started_with():
    r = AutoRunner("C:/project", ["--data-dir", "D:/data"], run=FakeRun())
    r.submit()
    assert r.wait(10)
    assert r._run.calls == [["--data-dir", "D:/data", "ingest"], ["--data-dir", "D:/data", "learn"]]


def test_two_reviews_sent_at_once_are_one_run_not_two():
    gate = threading.Event()
    r = runner(gate=gate)
    r.submit("first.json")
    assert r._run.started.wait(10)        # the first run is now under way and held open
    r.submit("second.json")               # ... and the second click lands during it
    assert r.status() == {"state": "working", "waiting": 1, "last": None}
    gate.set()
    assert r.wait(10)
    # the held run, then one more for what arrived during it: never a run per click, and never two at once
    assert r._run.commands == ["ingest", "learn", "ingest", "learn"]
    assert r.status()["state"] == "idle"


def test_nothing_is_run_until_a_review_arrives():
    r = runner()
    assert r.status() == {"state": "idle", "waiting": 0, "last": None}
    assert r._run.calls == []


# ---- telling a refusal apart from a breakdown ------------------------------------------------------

def test_a_refused_change_list_is_reported_not_treated_as_a_breakdown():
    # `ingest` exits 1 when it refused a list: it ran, and the reviewer needs the reason.
    r = runner({"ingest": (1, REFUSED)})
    r.submit()
    assert r.wait(10)
    last = r.status()["last"]
    assert last["ok"] and "refused" in last["detail"]
    assert r._run.commands == ["ingest", "learn"]      # the changes that were accepted still teach


def test_a_command_that_falls_over_is_reported_as_a_problem():
    r = runner({"ingest": (2, "Traceback ...")})
    r.submit()
    assert r.wait(10)
    last = r.status()["last"]
    assert not last["ok"] and "vault-serve" in last["detail"]


def test_an_empty_inbox_says_so():
    r = runner({"ingest": (0, "inbox empty")})
    r.submit()
    assert r.wait(10)
    assert r.status()["last"]["detail"] == "nothing waiting in the inbox"


def test_a_timed_out_command_is_a_problem_not_a_silence():
    r = runner({"ingest": (124, "timed out after 1800 seconds")})
    r.submit()
    assert r.wait(10)
    assert not r.status()["last"]["ok"]


@pytest.mark.parametrize("code,lines,ran", [
    (0, [], True),                     # said nothing, exited cleanly
    (1, [REFUSED], True),              # refused a list
    (1, ["inbox empty"], True),
    (1, ["Traceback (most recent call last):"], False),
    (2, [], False),
])
def test_only_an_exit_with_nothing_to_show_counts_as_a_failed_command(code, lines, ran):
    assert _ingest_ran(code, lines) is ran


def test_a_runner_that_throws_never_takes_the_server_with_it():
    def boom(args, cwd, timeout):
        raise RuntimeError("the process table is full")

    r = AutoRunner(".", run=boom)
    r.submit("x.json")
    assert r.wait(10)
    last = r.status()["last"]
    assert not last["ok"] and "could not apply" in last["detail"]
    assert r.status()["state"] == "idle"      # and it will try again for the next review


def test_a_librarys_warnings_do_not_reach_the_report_page():
    noisy = (f"{APPLIED}\n"
             "C:\\p\\.venv\\Lib\\site-packages\\urllib3\\contrib\\socks.py:50: DependencyWarning: SOCKS support\n"
             "  warnings.warn(\n")
    r = runner({"ingest": (0, noisy)})
    r.submit()
    assert r.wait(10)
    assert r.status()["last"]["steps"][0]["lines"] == [APPLIED]


def test_a_real_failure_is_still_shown():
    broken = ("Traceback (most recent call last):\n"
              "  File \"C:\\p\\.venv\\Lib\\site-packages\\clari5\\x.py\", line 9, in go\n"
              "sqlite3.OperationalError: database is locked\n")
    r = runner({"ingest": (2, broken)})
    r.submit()
    assert r.wait(10)
    lines = r.status()["last"]["steps"][0]["lines"]
    assert any("database is locked" in ln for ln in lines) and len(lines) == 3


def test_learning_can_be_left_out():
    r = runner(learn=False)
    r.submit()
    assert r.wait(10)
    assert r._run.commands == ["ingest"]


# ---- the server route ------------------------------------------------------------------------------

class _NoIndex:
    docs: list = []
    semantic = False

    def refresh(self):
        return {"notes": 0, "semantic": False}

    def facets(self):
        return {}


def _serve(svc, auto):
    from clari5.vaultsearch import make_handler

    send_token(svc.settings)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(_NoIndex(), "vault", svc.settings, auto))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread, f"http://127.0.0.1:{httpd.server_address[1]}"


@pytest.fixture
def server(svc, request):
    auto = getattr(request, "param", None) or runner()
    httpd, thread, base = _serve(svc, auto)
    yield svc, base, auto
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=5)


def post(base, body, token="", origin="null"):
    req = urllib.request.Request(base + "/review", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-Clari5-Token": token,
                                          "Origin": origin})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, json.loads(r.read())


def get_status(base, token="", path="/review/status"):
    req = urllib.request.Request(base + path, headers={"X-Clari5-Token": token, "Origin": "null"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, json.loads(r.read())


def test_sending_a_review_starts_the_work_and_says_where_to_watch_it(server):
    svc, base, auto = server
    status, body = post(base, raw(change_list({"type": "remove", "card_id": "C20261220-1"})),
                        send_token(svc.settings))
    assert status == 200 and body["ok"] and body["auto"] is True
    assert body["status"] == "/review/status"
    assert auto.wait(10)
    assert auto._run.commands == ["ingest", "learn"]
    assert len(pending_files(svc.settings)) == 1  # saved first; the real ingest is what empties the inbox


def test_the_button_is_answered_at_once_even_though_applying_takes_minutes(svc):
    gate = threading.Event()
    auto = runner(gate=gate)
    httpd, thread, base = _serve(svc, auto)
    try:
        status, body = post(base, raw(change_list({"type": "remove", "card_id": "C1"})), send_token(svc.settings))
        assert status == 200 and body["auto"] is True          # answered while the work is still held open
        assert get_status(base, send_token(svc.settings))[1]["state"] == "working"
    finally:
        gate.set()
        auto.wait(10)
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_the_status_of_a_review_is_behind_the_same_token_as_sending_one(server):
    svc, base, auto = server
    with pytest.raises(urllib.error.HTTPError) as e:
        get_status(base, "a guess")
    assert e.value.code == 403
    assert get_status(base, send_token(svc.settings))[0] == 200


def test_with_auto_ingest_off_the_reviewer_is_told_to_run_ingest(svc):
    httpd, thread, base = _serve(svc, None)
    try:
        status, body = post(base, raw(change_list({"type": "remove", "card_id": "C1"})), send_token(svc.settings))
        assert status == 200 and body["auto"] is False and body["next"] == "run: clari5 ingest"
        assert len(pending_files(svc.settings)) == 1          # waiting for the reviewer, as before
        assert get_status(base)[1]["state"] == "off"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_a_review_already_applied_is_not_applied_again(server):
    svc, base, auto = server
    body = raw(change_list({"type": "remove", "card_id": "C20261220-1"}))
    post(base, body, send_token(svc.settings))
    assert auto.wait(10)
    from clari5.learning import _remember_ingested, _digest_of

    _remember_ingested(svc.settings, _digest_of(body), {"file": "x", "run_key": RK})
    before = len(auto._run.calls)
    status, answer = post(base, body, send_token(svc.settings))
    assert status == 200 and answer["applied"] is True and answer["auto"] is False
    assert len(auto._run.calls) == before                     # nothing started for it


def test_the_health_page_says_whether_a_review_is_applied_here(server):
    svc, base, auto = server
    assert get_status(base, path="/health")[1]["auto_ingest"] is True
