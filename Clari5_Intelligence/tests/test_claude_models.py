"""Claude steps run on Claude Opus with Claude Sonnet as fallback (2026-12-14), without the real CLI."""
import json
import subprocess
from pathlib import Path

from clari5 import PROJECT_DIR
from clari5.check import claude_ping
from clari5.claude import CliClaude
from clari5.config import ModelsCfg, load_settings


class Svc:
    settings = type("S", (), {"data_dir": Path(".")})()


def _runner(fail_models=(), error="API Error: 529 Overloaded"):
    calls = []

    def run(cmd, **kw):
        model = cmd[cmd.index("--model") + 1]
        calls.append(cmd)
        if model in fail_models:
            return subprocess.CompletedProcess(cmd, 1, "", error)
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"is_error": False, "result": "done"}), "")
    return run, calls


def test_default_models_opus_for_lead_and_writer_sonnet_for_checker():
    m = load_settings(env={}, secrets=False).run.models
    assert (m.steps, m.steps_fallback, m.extract_fallback) == ("opus", "sonnet", "haiku")
    assert m.for_role("writer") == ("opus", "sonnet") and m.for_role("checker") == ("sonnet", "opus")
    for role, model in (("lead", "opus"), ("writer", "opus"), ("checker", "sonnet")):
        text = (PROJECT_DIR / ".claude" / "agents" / f"clari5-{role}.md").read_text(encoding="utf-8")
        assert f"\nmodel: {model}\n" in text


def test_step_command_uses_opus_with_sonnet_fallback(monkeypatch):
    monkeypatch.setattr("clari5.claude.shutil.which", lambda n: "claude")
    run, calls = _runner()
    res = CliClaude(PROJECT_DIR, ModelsCfg(), run=run).run("writer", "write", "go", "2026-12-20", Svc())
    cmd = calls[0]
    assert res.ok and len(calls) == 1
    assert cmd[cmd.index("--model") + 1] == "opus" and cmd[cmd.index("--fallback-model") + 1] == "sonnet"


def test_checker_runs_on_sonnet_with_opus_fallback(monkeypatch):
    monkeypatch.setattr("clari5.claude.shutil.which", lambda n: "claude")
    run, calls = _runner(fail_models=("sonnet",), error="API Error: 529 Overloaded")
    res = CliClaude(PROJECT_DIR, ModelsCfg(), run=run).run("checker", "check", "go", "2026-12-20", Svc())
    first = calls[0]
    assert first[first.index("--model") + 1] == "sonnet" and first[first.index("--fallback-model") + 1] == "opus"
    assert res.ok and [c[c.index("--model") + 1] for c in calls] == ["sonnet", "opus"]


def test_step_reruns_on_sonnet_when_opus_unavailable(monkeypatch):
    monkeypatch.setattr("clari5.claude.shutil.which", lambda n: "claude")
    run, calls = _runner(fail_models=("opus",), error="Claude usage limit reached")
    res = CliClaude(PROJECT_DIR, ModelsCfg(), run=run).run("writer", "write", "go", "2026-12-20", Svc())
    assert res.ok and "ran on Claude sonnet" in res.output
    assert [c[c.index("--model") + 1] for c in calls] == ["opus", "sonnet"] and "--fallback-model" not in calls[1]


def test_other_step_errors_are_not_rerun(monkeypatch):
    monkeypatch.setattr("clari5.claude.shutil.which", lambda n: "claude")
    run, calls = _runner(fail_models=("opus",), error="tool refused")
    res = CliClaude(PROJECT_DIR, ModelsCfg(), run=run).run("writer", "write", "go", "2026-12-20", Svc())
    assert not res.ok and len(calls) == 1


def test_ping_falls_back_to_sonnet():
    seen = []

    def ping(model):
        seen.append(model)
        return (model == "sonnet"), ("" if model == "sonnet" else "overloaded")
    ok, why = claude_ping(".", ModelsCfg(), ping=ping)
    assert ok and seen == ["opus", "sonnet"] and "will use Claude sonnet" in why
    ok, why = claude_ping(".", ModelsCfg(), ping=lambda m: (False, "not signed in"))
    assert not ok and "not signed in" in why
