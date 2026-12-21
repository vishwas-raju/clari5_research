"""Pipeline test (main seam): saved web, saved extraction answers, scripted Claude. No network.

The data file and coverage log must equal tests/fixtures/week1/expected exactly. If the rules,
the extraction prompt or a saved page changes, replay fails with "re-record": run
``uv run python tests/fixtures/build_week1.py`` and review the diff of expected/.

Nothing here reads the machine's clock: pages are dated by the run's FixedClock, so the recorded week
cannot drift as the real calendar moves (see test_runctl.py, "dated by the run's own day").
"""

import json
from pathlib import Path

import pytest

from clari5.clock import FixedClock
from clari5.config import load_settings
from clari5.extraction import ReplayMismatch
from clari5.render import build_data
from clari5.run.controller import RunController
from clari5.run.services import build_fixture_services

WEEK = Path(__file__).resolve().parents[1] / "fixtures" / "week1"
META = json.loads((WEEK / "fixture.json").read_text(encoding="utf-8"))
RK = META["run_key"]


def run_week(tmp_path, fixture=WEEK):
    s = load_settings(data_dir=tmp_path / "data", vault_dir=tmp_path / "vault", env={})
    s.ensure_dirs()
    svc = build_fixture_services(s, FixedClock(META["clock"]), fixture)
    res = RunController(svc).start("fixture")
    return svc, res


@pytest.fixture(scope="module")
def week(tmp_path_factory):
    svc, res = run_week(tmp_path_factory.mktemp("week1"))
    yield svc, res
    svc.close()


def norm(x):
    return json.loads(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str))


def test_status_and_files(week):
    svc, res = week
    assert res.status == "draft_ready"
    out = svc.settings.editions_dir / "active" / RK
    assert (out / f"clari5-weekly-{RK}-v1.html").exists() and (out / f"clari5-weekly-{RK}-v1.json").exists()


def test_data_file_exact(week):
    svc, _ = week
    expected = json.loads((WEEK / "expected" / "data.json").read_text(encoding="utf-8"))
    got = norm(build_data(svc, RK))
    for key in expected:  # section by section, for a readable diff
        assert got[key] == expected[key], key
    assert got == expected


def test_written_data_file_matches(week):
    svc, _ = week
    written = json.loads((svc.settings.editions_dir / "active" / RK / f"clari5-weekly-{RK}-v1.json").read_text(encoding="utf-8"))
    expected = json.loads((WEEK / "expected" / "data.json").read_text(encoding="utf-8"))
    written["edition"]["generated_at"] = expected["edition"]["generated_at"]
    assert norm(written) == expected


def test_coverage_log_exact(week):
    svc, _ = week
    expected = json.loads((WEEK / "expected" / "coverage.json").read_text(encoding="utf-8"))
    got = [{k: c[k] for k in ("name_id", "coverage", "word", "result_code", "pages_tried", "pages_read")}
           for c in build_data(svc, RK)["coverage"]]
    assert got == expected


def test_replay_mismatch_says_rerecord(tmp_path):
    import shutil

    fx = tmp_path / "week"
    shutil.copytree(WEEK, fx)
    meta = json.loads((fx / "fixture.json").read_text(encoding="utf-8"))
    meta["prompt_version"] = "p-changed"
    (fx / "fixture.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ReplayMismatch, match="re-record"):
        run_week(tmp_path / "run", fx)
