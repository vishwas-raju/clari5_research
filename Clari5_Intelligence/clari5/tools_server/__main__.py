"""MCP server ``clari5-evidence`` (stdio). Started by Claude Code from .mcp.json.

The role (lead, writer or checker) and run key come from CLARI5_ROLE and CLARI5_RUN_KEY, set by
the run controller when it starts a ``claude -p`` step. Only that role's tools are registered.
This process reads the Store only; it never reads data/.env.
"""

from __future__ import annotations

import os
import sys

try:  # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from clari5.config import load_settings
from clari5.register import load_profile
from clari5.rules import load_rules
from clari5.store import Store
from clari5.tools_server.tools import ROLE_TOOLS, EvidenceTools, ToolRefused


def build_server(tools: EvidenceTools):
    mcp = _Server("clari5-evidence")
    allowed = ROLE_TOOLS[tools.role]

    def guarded(name, *args, **kwargs):
        try:
            return tools.call(name, kwargs)
        except ToolRefused as e:
            return f"REFUSED: {e}"

    if "write_lead" in allowed:
        @mcp.tool()
        def write_lead(url: str, topic: str, confidence: str) -> str:
            """Store one Lead: an HTTPS URL, a topic (Fraud Trends, Emerging Players, Beyond Banking, New Ideas)
            and a confidence tag (High, Medium, Low, Conflict). Nothing else is stored."""
            return guarded("write_lead", url=url, topic=topic, confidence=confidence)

    if "list_findings" in allowed:
        @mcp.tool()
        def list_findings(page: int = 1) -> str:
            """Findings that passed the code gates, inside an untrusted data block. Paged, most relevant
            first, 20 a page: call page 1, 2, ... until "more" is false."""
            return guarded("list_findings", page=page)

        @mcp.tool()
        def get_profile() -> str:
            """The Clari5 product profile, categories and tags."""
            return guarded("get_profile")

        @mcp.tool()
        def get_reviewer_preferences() -> str:
            """What the reviewer's accepted changes to earlier Reports taught: what they removed, moved or
            rewrote. Guidance only, inside an untrusted data block; the evidence rules and gates are unchanged."""
            return guarded("get_reviewer_preferences")

        @mcp.tool()
        def write_draft_card(category: str, title: str, what_happened: list[str], finding_ids: list[str], tag: str,
                             confidence: str, why_it_matters: list[str] | None = None, tile_type: str = "",
                             competitor_fit: str = "", module: str = "", compliance: dict | None = None,
                             actions: list[dict] | None = None, regions: list[str] | None = None,
                             accounts: list[str] | None = None, status_label: str = "") -> str:
            """Store one draft Card. Every sentence cites Finding IDs like [F12]; numbers are value
            references like {{value:F12:0}}. Returns the Card ID or REFUSED with the reason."""
            args = dict(category=category, title=title, what_happened=what_happened, finding_ids=finding_ids, tag=tag,
                        confidence=confidence, why_it_matters=why_it_matters or [], tile_type=tile_type,
                        competitor_fit=competitor_fit, module=module, compliance=compliance,
                        actions=actions or [], regions=regions or [], accounts=accounts or [],
                        status_label=status_label)
            return guarded("write_draft_card", **args)

        @mcp.tool()
        def list_rework() -> str:
            """Sentences that failed a gate or the checker and need one rewrite."""
            return guarded("list_rework")

        @mcp.tool()
        def rewrite_sentence(card_id: str, sentence_index: int, text: str) -> str:
            """Replace one sentence that needs rework. One rewrite per sentence."""
            return guarded("rewrite_sentence", card_id=card_id, sentence_index=sentence_index, text=text)

    if "record_check" in allowed:
        @mcp.tool()
        def list_sentences(batch: int = 0) -> str:
            """Up to 10 sentences with their cited quotes, inside an untrusted data block."""
            return guarded("list_sentences", batch=batch)

        @mcp.tool()
        def record_check(card_id: str, sentence_index: int, verdict: str, note: str = "") -> str:
            """Verdict for one sentence: supported, not supported or unclear."""
            return guarded("record_check", card_id=card_id, sentence_index=sentence_index, verdict=verdict, note=note)

    return mcp


def _preferences(settings) -> dict:
    """What earlier reviews taught. Missing, off or damaged simply means no preferences: the step runs as
    it always did rather than failing."""
    try:
        from clari5.learning.digest import load

        return load(settings)
    except Exception as e:  # pragma: no cover - the writer step must start even if learning is broken
        print(f"reviewer preferences not read ({e!r}); writing without them", file=sys.stderr)
        return {}


def main() -> None:
    role = os.environ.get("CLARI5_ROLE", "")
    run_key = os.environ.get("CLARI5_RUN_KEY", "")
    if role not in ROLE_TOOLS or not run_key:
        print("CLARI5_ROLE and CLARI5_RUN_KEY must be set by the run controller", file=sys.stderr)
        sys.exit(2)
    settings = load_settings(secrets=False)
    store = Store(settings.store_path, settings.snapshots_dir)
    prefs = _preferences(settings) if role == "writer" else {}
    tools = EvidenceTools(store, load_rules(), load_profile(), role, run_key, prefs)
    build_server(tools).run()


if __name__ == "__main__":
    main()
