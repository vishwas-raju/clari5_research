"""Claude Haiku as the fallback extraction model.

OpenRouter models read each page first (see ``clari5.extraction.tiers``). When none of them can answer, the same
request goes to Claude Haiku through the signed-in ``claude`` CLI. Haiku gets the same prompt, the same untrusted
page block and the same JSON contract; every answer still goes through the same schema check and code gates.

Haiku runs with no tools, no MCP servers and no project settings, from an empty folder, and the process gets no
API keys (same rule as the Claude steps). The model is a CLI alias (``models.extract_fallback`` in run.yaml,
default ``haiku``), which always means the newest Haiku. ``EXTRACT_FALLBACK=claude-haiku`` (default) or ``none``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Callable

from clari5.extraction import ModelClient, ModelRequest, ModelResponse

HAIKU_MODEL = "claude-haiku"  # stable name for usage logs and recordings; the CLI alias is "haiku"

EFFORTS = ("low", "medium", "high", "xhigh", "max")


def secret_free_env() -> dict[str, str]:
    from clari5.claude import SECRET_ENV_PREFIXES

    return {k: v for k, v in os.environ.items() if not k.startswith(SECRET_ENV_PREFIXES) and not k.startswith("CLARI5_")}


def render_prompt(messages: list[dict]) -> tuple[str, str]:
    """System text and one prompt for ``claude -p``. Later turns (retries) are written out in order."""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    turns = [m for m in messages if m["role"] != "system"]
    if len(turns) == 1:
        return system, turns[0]["content"]
    parts = []
    for m in turns:
        label = "Your earlier answer" if m["role"] == "assistant" else "Request"
        parts.append(f"## {label}\n{m['content']}")
    return system, "\n\n".join(parts)


def json_text(result: str) -> str:
    """Haiku sometimes wraps JSON in a code fence. Keep the object only."""
    s = result.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", s, re.DOTALL)
    return m.group(1) if m else s


class ClaudeHaikuClient:
    """``claude -p --model <alias>`` with no tools, no MCP servers and no project settings."""

    model = HAIKU_MODEL

    def __init__(self, workdir: Path, timeout: int = 300, concurrency: int = 2, exe: str | None = None,
                 run: Callable = subprocess.run, effort: str = "", alias: str = "haiku"):
        if effort and effort not in EFFORTS:
            raise ValueError(f"EXTRACT_HAIKU_EFFORT must be one of {EFFORTS}, not {effort!r}")
        self.effort = effort
        self.alias = alias or "haiku"
        self.workdir = Path(workdir)
        self.timeout = timeout
        self.exe = exe or shutil.which("claude") or "claude"
        self._run = run
        self._sem = threading.Semaphore(concurrency)

    def system_file(self, system: str) -> Path:
        """The system prompt goes in a file: on Windows ``claude`` is a .cmd wrapper, and cmd.exe cuts a
        multi-line argument at its first line break."""
        text = system + "\n\nReply with one JSON object only: no prose, no code fences."
        path = self.workdir / f"system-{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}.md"
        if not path.exists():
            path.write_text(text, encoding="utf-8")
        return path

    def command(self, system: str) -> list[str]:
        return [self.exe, "-p", "--model", self.alias, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                "--no-session-persistence", "--output-format", "json",
                "--system-prompt-file", str(self.system_file(system))] + (["--effort", self.effort] if self.effort else [])

    def complete(self, req: ModelRequest) -> ModelResponse:
        system, prompt = render_prompt(req.messages)
        self.workdir.mkdir(parents=True, exist_ok=True)
        with self._sem:
            try:
                r = self._run(self.command(system), input=prompt, cwd=self.workdir, env=secret_free_env(),
                              capture_output=True, text=True, timeout=self.timeout, encoding="utf-8")
            except subprocess.TimeoutExpired:
                return ModelResponse("", model=self.model, error=f"claude haiku timeout after {self.timeout} s")
            except OSError as e:
                return ModelResponse("", model=self.model, error=f"claude haiku did not start: {e}")
        try:
            out = json.loads(r.stdout)
        except (json.JSONDecodeError, TypeError):
            return ModelResponse("", model=self.model, error=f"claude haiku exit {r.returncode}: {(r.stderr or r.stdout or '')[:300]}")
        if r.returncode != 0 or out.get("is_error"):
            return ModelResponse("", model=self.model, error=f"claude haiku error: {str(out.get('result', ''))[:300]}")
        usage = out.get("usage") or {}
        tokens_in = sum(int(usage.get(k) or 0) for k in
                        ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        actual = next(iter(out.get("modelUsage") or {}), self.model)
        return ModelResponse(json_text(str(out.get("result", ""))), tokens_in, int(usage.get("output_tokens") or 0),
                            actual, refused=out.get("stop_reason") == "refusal")
