"""Claude step runners.

CliClaude starts ``claude -p --agent clari5-<role> --model opus --fallback-model sonnet --permission-mode dontAsk
--output-format json`` in the project folder (models from ``models`` in run.yaml; aliases mean the newest model).
If the steps model cannot be used at all (usage limit, not available), the step runs once more on the fallback model. The step reaches the Store only through the clari5-evidence MCP server,
which gets the role and run key from the environment. ScriptedClaude replays fixed tool calls
against the same tool functions, so tests exercise the tool validation without a model.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from clari5.tools_server.tools import EvidenceTools, ToolRefused

SECRET_ENV_PREFIXES = ("OPENROUTER_", "EXTRACT_", "SEARCH_", "SMTP_", "TEAMS_", "PERPLEXITY_", "GEMINI_")


@dataclass
class StepResult:
    ok: bool
    output: str = ""
    error: str = ""
    refused: list[str] | None = None


class ClaudeRunner(Protocol):
    def run(self, role: str, step: str, prompt: str, run_key: str, svc) -> StepResult: ...


def agent_tools(project_dir: Path, role: str) -> list[str]:
    """The ``tools:`` line of ``.claude/agents/clari5-<role>.md``."""
    text = (Path(project_dir) / ".claude" / "agents" / f"clari5-{role}.md").read_text(encoding="utf-8")
    for line in text.split("---")[1].splitlines():
        if line.startswith("tools:"):
            return [t.strip() for t in line[len("tools:"):].split(",") if t.strip()]
    raise ValueError(f"clari5-{role}.md has no tools line")


# The steps model cannot be used at all: run the step on the fallback model instead.
MODEL_UNAVAILABLE = re.compile(r"overloaded|529|usage limit|rate.?limit|429|model.{0,40}(not (found|available)|unavailable)|"
                               r"not_found_error|invalid model", re.IGNORECASE)


class CliClaude:
    def __init__(self, project_dir: Path, models=None, timeout: int | None = None, run=None):
        from clari5.config import ModelsCfg

        self.project_dir = Path(project_dir)
        self.models = models or ModelsCfg()
        self.timeout = timeout or self.models.step_timeout_seconds
        self._run = run

    def run(self, role: str, step: str, prompt: str, run_key: str, svc) -> StepResult:
        exe = shutil.which("claude")
        if not exe:
            return StepResult(False, error="claude CLI not found")
        model, fallback = self.models.for_role(role)
        res = self._step(exe, model, fallback, role, prompt, run_key, svc)
        if not res.ok and fallback and MODEL_UNAVAILABLE.search(f"{res.error} {res.output}"):
            res = self._step(exe, fallback, "", role, prompt, run_key, svc)
            if res.ok:
                res.output = f"(ran on Claude {fallback}: Claude {model} was unavailable) " + res.output
        return res

    def command(self, exe: str, model: str, fallback: str, role: str) -> list[str]:
        # The evidence server and the tool list are passed explicitly: a project .mcp.json server waits for
        # interactive approval, and project allow rules are ignored until the workspace is trusted. Both made
        # every evidence tool call fail silently in -p mode (first live run, 2026-12-14).
        return [exe, "-p", "--agent", f"clari5-{role}", "--model", model] + (["--fallback-model", fallback] if fallback else []) + [
            "--permission-mode", "dontAsk", "--output-format", "json",
            "--mcp-config", str(self.project_dir / ".mcp.json"), "--strict-mcp-config",
            "--allowedTools", ",".join(agent_tools(self.project_dir, role))]

    def _step(self, exe: str, model: str, fallback: str, role: str, prompt: str, run_key: str, svc) -> StepResult:
        # Pass no API keys to the Claude process (A4: keys never enter a model context).
        env = {k: v for k, v in os.environ.items() if not k.startswith(SECRET_ENV_PREFIXES)}
        env.update({"CLARI5_ROLE": role, "CLARI5_RUN_KEY": run_key, "CLARI5_DATA_DIR": str(svc.settings.data_dir)})
        cmd = self.command(exe, model, fallback, role)
        try:
            r = (self._run or subprocess.run)(cmd, input=prompt, cwd=self.project_dir, env=env, capture_output=True, text=True,
                               timeout=self.timeout, encoding="utf-8")
        except subprocess.TimeoutExpired:
            return StepResult(False, error=f"timeout after {self.timeout} s")
        if r.returncode != 0:
            return StepResult(False, r.stdout[-2000:], (r.stderr or "non-zero exit")[-1000:])
        try:
            out = json.loads(r.stdout)
            text = out.get("result", "") if isinstance(out, dict) else r.stdout
            if isinstance(out, dict) and out.get("is_error"):
                return StepResult(False, text, "claude reported an error")
        except json.JSONDecodeError:
            text = r.stdout
        return StepResult(True, text[-4000:])


class ScriptedClaude:
    """``<dir>/<step>.json``: a list of tool calls ``{"tool": ..., "args": {...}}``; ``{"fail": "..."}`` fails the step."""

    def __init__(self, root: Path | dict):
        self.root = root
        self.steps_run: list[str] = []

    def _calls(self, step: str):
        if isinstance(self.root, dict):
            return self.root.get(step)
        p = Path(self.root) / f"{step}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def run(self, role: str, step: str, prompt: str, run_key: str, svc) -> StepResult:
        self.steps_run.append(step)
        calls = self._calls(step)
        if calls is None:
            return StepResult(True, "no scripted calls")
        if isinstance(calls, dict) and calls.get("fail"):
            return StepResult(False, error=calls["fail"])
        tools = EvidenceTools(svc.store, svc.rules, svc.profile, role, run_key)
        refused, outputs = [], []
        for c in calls:
            try:
                outputs.append(tools.call(c["tool"], c.get("args", {})))
            except ToolRefused as e:
                refused.append(f"{c['tool']}: {e}")
        return StepResult(True, "\n".join(outputs)[-4000:], refused=refused)
