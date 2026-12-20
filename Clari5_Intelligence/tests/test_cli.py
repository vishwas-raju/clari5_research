"""CLI smoke tests on a scripted week (no network)."""

import json
import re

from typer.testing import CliRunner

from clari5.cli import app

from runctl.harness import card_call, run_week, supported

RK = "2026-12-20"
COMMANDS = ["check", "run", "resume", "status", "apply-changes", "approve", "publish", "search", "archive", "restore",
            "delete-source", "alert", "build-rules", "vault-serve"]


def test_help_lists_all_commands():
    out = CliRunner().invoke(app, ["--help"], terminal_width=200, color=False).output
    out = re.sub(r"\x1b\[[0-9;]*m", "", out)  # CI forces colour; the command names are styled
    for c in COMMANDS:
        assert f" {c} " in out, c


def test_review_commands_on_a_week(tmp_path):
    svc = run_week(tmp_path, {
        "writer": [card_call("RBI sets mule account rules", ["RBI issued final directions on mule accounts [F1]."],
                             ["F1"], status_label="Final")],
        "checker-1-0": [supported("C20261220-1")],
    })
    svc.close()
    base = ["--data-dir", str(tmp_path / "data"), "--vault-dir", str(tmp_path / "vault"), "--clock", "2026-12-21T09:00:00"]
    r = CliRunner()

    out = r.invoke(app, base + ["status", "--run-key", RK])
    assert out.exit_code == 0 and "draft_ready" in out.output and "edition: Draft v1" in out.output

    out = r.invoke(app, base + ["approve", "--run-key", RK, "--reviewer", ""])
    assert out.exit_code == 1 and "name" in out.output

    cl = tmp_path / "changes.json"
    cl.write_text(json.dumps({"run_key": RK, "edition_version": 1, "reviewer": "Neeta Kini",
                              "changes": [{"type": "remove", "card_id": "C20261220-1", "reason": "not relevant"},
                                          {"type": "include", "card_id": "C20261220-1"}]}), encoding="utf-8")
    out = r.invoke(app, base + ["apply-changes", str(cl)])
    assert out.exit_code == 0, out.output
    assert "new Draft version 2" in out.output

    out = r.invoke(app, base + ["approve", "--run-key", RK, "--reviewer", "Neeta Kini"])
    assert out.exit_code == 0 and "Approved by Neeta Kini" in out.output
    out = r.invoke(app, base + ["publish", "--run-key", RK])
    assert out.exit_code == 0 and "Published" in out.output and ".pptx" in out.output

    out = r.invoke(app, base + ["search", "mule"])
    assert RK in out.output and "F1" in out.output

    out = r.invoke(app, ["--data-dir", str(tmp_path / "data"), "--clock", "2027-01-25T09:00:00", "archive"])
    assert "archived: 2026-12-20" in out.output
    out = r.invoke(app, base + ["restore", RK])
    assert "restored" in out.output


def test_alert_test_records_without_channel(tmp_path):
    out = CliRunner().invoke(app, ["--data-dir", str(tmp_path / "d"), "alert", "--test"])
    assert out.exit_code == 0 and "record: sent" in out.output
