from clari5.claude import ScriptedClaude
from clari5.claude.steps import run_lead_step, run_writing
from clari5.clock import FixedClock
from clari5.run.controller import RunController
from clari5.run.lock import RunLock

from runctl.harness import make_services

RK = "2026-12-20"


def card(title, sentences, fids, **kw):
    a = {"category": "regulatory", "title": title, "what_happened": sentences, "finding_ids": fids,
         "tag": "Pitch-Ready", "confidence": "High"}
    a.update(kw)
    return {"tool": "write_draft_card", "args": a}


def check(cid, i, verdict, note=""):
    return {"tool": "record_check", "args": {"card_id": cid, "sentence_index": i, "verdict": verdict, "note": note}}


def run_with(tmp_path, script):
    claude = ScriptedClaude(script)
    svc = make_services(tmp_path, FixedClock("2026-12-20T21:00:00"), claude=claude, lead_phase=run_lead_step,
                        write_phase=run_writing)
    rc = RunController(svc, RunLock(svc.settings.lock_path, pid=1, pid_alive=lambda p: False))
    res = rc.start()
    return svc, claude, res


def test_happy_path_value_fill_and_labels(tmp_path):
    script = {
        "lead": [{"tool": "write_lead", "args": {"url": "https://www.finextra.com/x", "topic": "Fraud Trends", "confidence": "Medium"}}],
        "writer": [
            card("RBI sets mule account rules", ["RBI issued final directions on mule accounts with penalties up to {{value:F1:0}} [F1]."],
                 ["F1"], status_label="Final", actions=[{"text": "Map the rule to EFM alerts", "team": "Product"}]),
            card("MAS consults on scam liability", ["MAS issued a consultation paper on shared responsibility for scams [F2]."],
                 ["F2"], status_label="Draft"),
        ],
        "checker-1-0": [check("C20261220-1", 0, "supported"), check("C20261220-2", 0, "supported")],
    }
    svc, claude, res = run_with(tmp_path, script)
    assert res.status == "draft_ready"
    assert claude.steps_run == ["lead", "writer", "checker-1-0"]  # three short sessions
    cards = svc.store.cards(RK)
    assert [c["state"] for c in cards] == ["checked", "checked"]
    assert cards[0]["filled"][0] == "RBI issued final directions on mule accounts with penalties up to ₹2.5 crore ."
    assert "Final" in cards[0]["labels"] and "Draft" in cards[1]["labels"]
    assert svc.store.get_finding("F1")["state"] == "on_card"
    assert svc.store.actions(RK)[0]["status"] == "proposed"
    assert len(svc.store.leads(RK)) == 1
    usage = svc.store.get_run(RK)["usage"]
    assert usage["claude_steps"] == 3


def test_gate_failure_gets_one_rewrite_then_passes(tmp_path):
    script = {
        "writer": [card("RBI rule", ["RBI fined banks ₹9 crore [F1]."], ["F1"], status_label="Final")],
        "checker-1-0": [],
        "writer-rewrite": [{"tool": "rewrite_sentence", "args": {"card_id": "C20261220-1", "sentence_index": 0,
                                                                 "text": "RBI set penalties up to {{value:F1:0}} [F1]."}}],
        "checker-2-0": [check("C20261220-1", 0, "supported")],
    }
    svc, claude, _ = run_with(tmp_path, script)
    assert "writer-rewrite" in claude.steps_run
    c = svc.store.cards(RK)[0]
    assert c["state"] == "checked" and c["sentences"][0]["rewritten"]


def test_not_supported_twice_is_removed_and_listed(tmp_path):
    script = {
        "writer": [card("SBI shield", ["SBI launched a fraud shield that stops all UPI fraud [F3]."], ["F3"], category="top_banks"),
                   card("RBI rule", ["RBI issued final directions on mule accounts [F1]."], ["F1"], status_label="Final")],
        "checker-1-0": [check("C20261220-1", 0, "not supported", "quote does not say all fraud"),
                        check("C20261220-2", 0, "supported")],
        "writer-rewrite": [{"tool": "rewrite_sentence", "args": {"card_id": "C20261220-1", "sentence_index": 0,
                                                                 "text": "SBI stops every scam now [F3]."}}],
        "checker-2-0": [check("C20261220-1", 0, "not supported", "still overstated")],
    }
    svc, _, _ = run_with(tmp_path, script)
    cards = {c["id"]: c for c in svc.store.cards(RK, include_removed=True)}
    assert cards["C20261220-1"]["state"] == "removed"
    assert cards["C20261220-2"]["state"] == "checked"
    removed = svc.store.removed(RK)
    assert removed and "not supported" in removed[-1]["reason"]


def test_missing_verdict_counts_as_unclear(tmp_path):
    script = {"writer": [card("RBI rule", ["RBI issued final directions on mule accounts [F1]."], ["F1"], status_label="Final")],
              "checker-1-0": [], "checker-2-0": []}
    svc, _, _ = run_with(tmp_path, script)
    assert svc.store.cards(RK) == []
    assert "not rewritten" in svc.store.removed(RK)[0]["reason"]


def test_draft_card_labelled_final_is_removed(tmp_path):
    script = {"writer": [card("MAS final rule", ["MAS issued a consultation paper on shared responsibility for scams [F2]."],
                              ["F2"], status_label="Final")]}
    svc, _, _ = run_with(tmp_path, script)
    c = svc.store.cards(RK, include_removed=True)[0]
    assert c["state"] == "removed" and "Card says Final" in c["removed_reason"]


def test_lead_step_failure_run_goes_on(tmp_path):
    script = {"lead": {"fail": "skill crashed"},
              "writer": [card("RBI rule", ["RBI issued final directions on mule accounts [F1]."], ["F1"], status_label="Final")],
              "checker-1-0": [check("C20261220-1", 0, "supported")]}
    svc, _, res = run_with(tmp_path, script)
    assert res.status == "draft_ready"
    assert "skill crashed" in svc.store.get_run(RK)["notes"]["lead_failed"]
    assert len(svc.store.cards(RK)) == 1


def test_refused_tool_calls_logged(tmp_path):
    script = {"writer": [card("Bad", ["x is y [F99]."], ["F99"])]}
    svc, _, _ = run_with(tmp_path, script)
    assert any("tool refused" in e["message"] for e in svc.store.events(RK))
    assert svc.store.cards(RK) == []


def test_cli_claude_passes_mcp_config_and_tool_list(monkeypatch, tmp_path):
    """Regression (first live run): project MCP servers wait for approval in -p mode, so pass them explicitly."""
    import subprocess

    from clari5 import PROJECT_DIR
    from clari5.claude import CliClaude, agent_tools

    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, '{"result": "ok"}', "")

    monkeypatch.setattr("clari5.claude.shutil.which", lambda n: "claude")
    monkeypatch.setattr("clari5.claude.subprocess.run", fake_run)
    svc = type("S", (), {"settings": type("T", (), {"data_dir": tmp_path})()})()
    assert CliClaude(PROJECT_DIR).run("writer", "writer", "go", "2026-12-13", svc).ok
    cmd = seen["cmd"]
    assert cmd[cmd.index("--mcp-config") + 1].endswith(".mcp.json") and "--strict-mcp-config" in cmd
    tools = cmd[cmd.index("--allowedTools") + 1].split(",")
    assert tools == agent_tools(PROJECT_DIR, "writer") and "mcp__clari5-evidence__write_draft_card" in tools
    assert "WebFetch" not in tools
    assert "WebFetch" in agent_tools(PROJECT_DIR, "lead") and "WebFetch" not in agent_tools(PROJECT_DIR, "checker")
