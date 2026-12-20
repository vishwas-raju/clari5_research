"""Protection: Claude hook and Git commit-msg hook (architecture spec §9, D13)."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_loader(name, importlib.machinery.SourceFileLoader(name, str(path)))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = load("guard", ROOT / ".claude" / "hooks" / "guard.py")
commit_msg = load("commit_msg", ROOT / "scripts" / "git-hooks" / "commit-msg")
PROJ = "C:\\Projects\\Clari5\\Clari5_Intelligence"


def ev(tool, **ti):
    return {"tool_name": tool, "tool_input": ti, "cwd": PROJ}


@pytest.mark.parametrize("role,blocked", [(None, True), ("writer", True), ("checker", True), ("lead", False),
                                         ("research", False), ("Research", True)])
def test_web_only_for_lead_and_research(role, blocked):
    env = {"CLARI5_ROLE": role} if role else {}
    for tool in ("WebFetch", "WebSearch"):
        assert bool(guard.decide(ev(tool, url="https://example.com"), env)) is blocked


@pytest.mark.parametrize("path", [
    PROJ + "\\clari5\\gates\\quotes.py", "clari5/rules/__init__.py", "tests/gates/test_dates.py",
    PROJ + "/config/rules.yaml", "./clari5/gates/new.py",
])
def test_gate_writes_blocked(path):
    for tool in ("Edit", "Write"):
        assert "protected" in guard.decide(ev(tool, file_path=path), {})


@pytest.mark.parametrize("path", [PROJ + "\\clari5\\render\\__init__.py", "config/register.yaml", "tests/test_render.py"])
def test_other_writes_allowed(path):
    assert guard.decide(ev("Edit", file_path=path), {}) is None


@pytest.mark.parametrize("event", [
    ev("Read", file_path="C:\\Projects\\Clari5\\data\\.env"),
    ev("Read", file_path="../data/.env"),
    ev("Bash", command="cat ../data/.env"),
    ev("Bash", command="type ..\\data\\.env"),
    ev("Grep", pattern="OPENROUTER", path="../data/.env"),
])
def test_env_read_blocked(event):
    assert ".env" in guard.decide(event, {})


def test_env_like_names_allowed():
    assert guard.decide(ev("Read", file_path="clari5/config.py"), {}) is None
    assert guard.decide(ev("Bash", command="uv run python -m pytest tests"), {}) is None
    assert guard.decide(ev("Read", file_path="docs/environment.md"), {}) is None


def test_hook_process_exit_codes():
    p = subprocess.run([sys.executable, str(ROOT / ".claude" / "hooks" / "guard.py")],
                       input=json.dumps(ev("Write", file_path="clari5/gates/x.py")), capture_output=True, text=True)
    assert p.returncode == 2 and "protected" in p.stderr
    p = subprocess.run([sys.executable, str(ROOT / ".claude" / "hooks" / "guard.py")],
                       input=json.dumps(ev("Read", file_path="README.md")), capture_output=True, text=True)
    assert p.returncode == 0


def test_settings_json_denies_and_hook():
    s = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    deny = s["permissions"]["deny"]
    assert "Read(../data/.env)" in deny and "Edit(clari5/gates/**)" in deny and "Edit(config/rules.yaml)" in deny
    assert s["env"]["CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"] == "1"
    assert "guard.py" in json.dumps(s["hooks"])


def test_commit_msg_check():
    assert commit_msg.check("Fix date gate", ["clari5/gates/dates.py"])
    assert commit_msg.check("Tune rules", ["config/rules.yaml", "README.md"])
    assert commit_msg.check("Fix [approved-by: Neeta Kini]", ["clari5/gates/dates.py"]) == ""
    assert commit_msg.check("Docs", ["README.md", "clari5/render/__init__.py"]) == ""


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_commit_msg_hook_in_a_repo(tmp_path):
    def git(*a, ok=True):
        r = subprocess.run(["git", *a], cwd=tmp_path, capture_output=True, text=True)
        if ok:
            assert r.returncode == 0, r.stderr
        return r

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    # run the Python hook through a tiny shell wrapper so the test does not depend on the shebang
    py = sys.executable.replace("\\", "/")
    src = str(ROOT / "scripts" / "git-hooks" / "commit-msg").replace("\\", "/")
    (hooks / "commit-msg").write_text(f'#!/bin/sh\nexec "{py}" "{src}" "$1"\n', encoding="utf-8", newline="\n")
    (hooks / "commit-msg").chmod(0o755)  # git skips a hook that is not executable (Linux, macOS)
    git("config", "core.hooksPath", "hooks")
    (tmp_path / "clari5" / "gates").mkdir(parents=True)
    (tmp_path / "clari5" / "gates" / "x.py").write_text("x = 1\n")
    git("add", "clari5")
    r = git("commit", "-q", "-m", "change gate", ok=False)
    assert r.returncode != 0 and "Neeta Kini" in r.stderr
    git("commit", "-q", "-m", "change gate [approved-by: Neeta Kini]")


def test_research_mode_still_blocks_env_and_gates():
    env = {"CLARI5_ROLE": "research"}
    assert guard.decide(ev("Read", file_path="../data/.env"), env)
    assert guard.decide(ev("Write", file_path="clari5/gates/x.py"), env)


def test_research_script_sets_role():
    text = (ROOT / "scripts" / "research.ps1").read_text(encoding="utf-8")
    assert '$env:CLARI5_ROLE = "research"' in text and "deep investigation" in text
