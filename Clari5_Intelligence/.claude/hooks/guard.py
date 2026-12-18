"""PreToolUse guard for Clari5 Claude sessions (architecture spec §9, D13). Standard library only.

Blocks (exit code 2, reason on stderr):
- WebFetch and WebSearch, unless CLARI5_ROLE is "lead" (the weekly lead step) or "research"
  (an interactive research session started with scripts/research.ps1; Deep Investigation is its start point)
- Edit or Write to protected paths: clari5/gates/, clari5/rules/, tests/gates/, config/rules.yaml
  (changes there need Neeta Kini's approval and go through Git with the approval tag)
- any tool reading a .env file (keys are read by Python code only)
"""

from __future__ import annotations

import json
import os
import re
import sys

PROTECTED = ("clari5/gates/", "clari5/rules/", "tests/gates/", "config/rules.yaml")
WEB_TOOLS = {"WebFetch", "WebSearch"}
WEB_ROLES = {"lead", "research"}
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
ENV_RE = re.compile(r"(^|[\\/\s'\"=])\.env(\b|$)", re.I)


def _norm(path: str, project_dir: str) -> str:
    p = path.replace("\\", "/")
    root = project_dir.replace("\\", "/").rstrip("/") + "/"
    if p.lower().startswith(root.lower()):
        p = p[len(root):]
    while p.startswith("./"):
        p = p[2:]
    return p


def is_protected(path: str, project_dir: str) -> bool:
    p = _norm(path, project_dir).lower()
    return any(p == x.rstrip("/") or p.startswith(x) for x in PROTECTED)


def decide(event: dict, env: dict | None = None) -> str | None:
    """Return a reason to block, or None to allow."""
    env = os.environ if env is None else env
    tool = event.get("tool_name", "")
    ti = event.get("tool_input") or {}
    project_dir = event.get("cwd") or env.get("CLAUDE_PROJECT_DIR", "")
    if tool in WEB_TOOLS and env.get("CLARI5_ROLE") not in WEB_ROLES:
        return (f"{tool} is allowed only in the clari5-lead step and in research mode "
                "(scripts/research.ps1). Use the evidence tools.")
    if tool in WRITE_TOOLS:
        path = ti.get("file_path") or ti.get("notebook_path") or ""
        if is_protected(path, project_dir):
            return (f"{path} is protected (gates, rules or gate tests). Changes need Neeta Kini's approval; "
                    "commit them with [approved-by: Neeta Kini].")
    texts = [str(v) for k, v in ti.items() if k in ("file_path", "path", "pattern", "glob", "command", "notebook_path")]
    if any(ENV_RE.search(t) for t in texts):
        return "Reading .env files is not allowed. Keys are read by Python code only."
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except json.JSONDecodeError:
        print("guard: could not read the hook input", file=sys.stderr)
        return 2
    reason = decide(event)
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
