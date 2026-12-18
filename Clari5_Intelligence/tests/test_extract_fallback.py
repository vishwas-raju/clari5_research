"""Claude Haiku as the fallback extraction model, without network or the real CLI."""
import json
import subprocess

import pytest

from clari5.check import run_prerun
from clari5.extraction import ModelRequest, ModelResponse
from clari5.extraction.fallback import ClaudeHaikuClient, json_text, render_prompt, secret_free_env
from clari5.extraction.tiers import Tier, TieredClient

REQ = ModelRequest([{"role": "system", "content": "SYS"}, {"role": "user", "content": "PAGE"}], "h" * 64, "rbi")


class Fixed:
    def __init__(self, model, answers):
        self.model, self.answers, self.calls = model, list(answers), 0

    def complete(self, req):
        self.calls += 1
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return ModelResponse("" if a.startswith("ERR") else a, model=self.model, error=a[4:] if a.startswith("ERR") else "")


def test_render_prompt_keeps_retry_turns():
    sysmsg, one = render_prompt(REQ.messages)
    assert (sysmsg, one) == ("SYS", "PAGE")
    _, many = render_prompt([*REQ.messages, {"role": "assistant", "content": "BAD"}, {"role": "user", "content": "FIX"}])
    assert many.index("PAGE") < many.index("BAD") < many.index("FIX") and "Your earlier answer" in many


def test_json_text_strips_fence():
    assert json_text('```json\n{"a": 1}\n```') == '{"a": 1}' and json_text(' {"a": 1} ') == '{"a": 1}'


def test_secret_free_env(monkeypatch):
    for k in ("OPENROUTER_API_KEY", "SEARCH_API_KEY", "SMTP_PASSWORD", "CLARI5_ROLE"):
        monkeypatch.setenv(k, "x")
    env = secret_free_env()
    assert not any(k in env for k in ("OPENROUTER_API_KEY", "SEARCH_API_KEY", "SMTP_PASSWORD", "CLARI5_ROLE"))


def test_haiku_client_isolated_call(tmp_path):
    seen = {}

    def fake_run(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        out = {"is_error": False, "result": '```json\n{"findings": []}\n```', "stop_reason": "end_turn",
               "usage": {"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 7},
               "modelUsage": {"claude-haiku-5-5": {}}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    r = ClaudeHaikuClient(tmp_path / "w", exe="claude", run=fake_run).complete(REQ)
    assert (r.text, r.tokens_in, r.tokens_out, r.model, r.error) == ('{"findings": []}', 15, 7, "claude-haiku-5-5", "")
    cmd = seen["cmd"]
    for flag in ("--tools", "--strict-mcp-config", "--setting-sources", "--no-session-persistence"):
        assert flag in cmd
    assert cmd[cmd.index("--model") + 1] == "haiku" and cmd[cmd.index("--tools") + 1] == ""
    assert seen["input"] == "PAGE" and seen["cwd"] == tmp_path / "w"
    sysfile = cmd[cmd.index("--system-prompt-file") + 1]
    assert open(sysfile, encoding="utf-8").read().startswith("SYS") and "\n" not in "".join(cmd[1:])


def test_haiku_client_reports_errors(tmp_path):
    bad = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, json.dumps({"is_error": True, "result": "not signed in"}), "")
    assert "not signed in" in ClaudeHaikuClient(tmp_path, exe="claude", run=bad).complete(REQ).error


def test_haiku_alias_comes_from_settings(tmp_path):
    cmd = ClaudeHaikuClient(tmp_path, exe="claude", alias="claude-haiku-5-5").command("SYS")
    assert cmd[cmd.index("--model") + 1] == "claude-haiku-5-5"


def _svc(model):
    class S:
        settings = type("T", (), {"project_dir": ".", "data_dir": "."})()
        alerter = None
    s = S(); s.extract_model = model
    return s


@pytest.mark.parametrize("claude_ok,fallback,ok", [(True, True, True), (False, True, False), (True, False, False)])
def test_prerun_extraction_failure_is_not_a_stop_with_fallback(claude_ok, fallback, ok):
    tiers = [Tier(Fixed("meta/muse-ember-1.1:free", ["{}"]), "free")]
    if fallback:
        tiers.append(Tier(Fixed("claude-haiku", ["{}"]), "haiku"))
    res = run_prerun(_svc(TieredClient(tiers)), claude=lambda: (claude_ok, ""),
                     extract_model=lambda: (False, "openrouter: key check HTTP 401"),
                     search=lambda: (True, ""), disk_free=lambda: 10**12, lock_live=lambda: False, alert=False)
    r = next(x for x in res if x.name.startswith("Extraction"))
    assert r.ok is ok and ("Claude Haiku" in r.reason) is ok and (r.effect == "stop") is (not ok)


def test_haiku_effort_flag(tmp_path):
    c = ClaudeHaikuClient(tmp_path, exe="claude", effort="high")
    cmd = c.command("SYS")
    assert cmd[cmd.index("--effort") + 1] == "high"
    assert "--effort" not in ClaudeHaikuClient(tmp_path, exe="claude").command("SYS")
    with pytest.raises(ValueError):
        ClaudeHaikuClient(tmp_path, exe="claude", effort="huge")


def test_haiku_only_provider_check():
    from clari5.check import extract_check
    from clari5.config import Secrets

    class Svc:
        settings = type("S", (), {"secrets": Secrets({"EXTRACT_PROVIDER": "claude-haiku"})})()
    ok, why = extract_check(Svc())
    assert ok and "Claude Haiku" in why
