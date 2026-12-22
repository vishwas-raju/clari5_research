"""Report render: data file + single offline HTML."""

import json
import re

import pytest

from clari5.claude import ScriptedClaude
from clari5.claude.steps import run_lead_step, run_writing
from clari5.clock import FixedClock
from clari5.render import build_data, render_draft, render_html
from clari5.run.controller import RunController
from clari5.run.lock import RunLock

from runctl.harness import make_services

RK = "2026-12-20"


def card(title, sentences, fids, **kw):
    a = {"category": "regulatory", "title": title, "what_happened": sentences, "finding_ids": fids,
         "tag": "Pitch-Ready", "confidence": "High"}
    a.update(kw)
    return {"tool": "write_draft_card", "args": a}


def check(cid, i):
    return {"tool": "record_check", "args": {"card_id": cid, "sentence_index": i, "verdict": "supported"}}


SCRIPT = {
    "writer": [
        card("RBI sets mule account rules",
             ["RBI issued final directions on mule accounts with penalties up to {{value:F1:0}} [F1]."], ["F1"],
             status_label="Final", tile_type="Deadline", regions=["India"],
             compliance={"change": "Banks must report suspected mule accounts quickly [F1].", "by_when": "now",
                         "status": "final", "module": "Enterprise Fraud Management"},
             actions=[{"text": "Map the rule to EFM alerts", "team": "Product", "priority": 1}]),
        card("MAS consults on scam liability",
             ["MAS issued a consultation paper on shared responsibility for scams [F2]."], ["F2"],
             status_label="Draft", regions=["APAC"], tag="Roadmap Signal"),
        card("SBI launches a fraud shield", ["SBI launched a real-time fraud shield for UPI payments [F3]."], ["F3"],
             category="top_banks", regions=["India"], accounts=["SBI"], tile_type="Event", confidence="Medium"),
    ],
    "checker-1-0": [check("C20261220-1", 0), check("C20261220-1", 1), check("C20261220-2", 0), check("C20261220-3", 0)],
}


@pytest.fixture
def svc(tmp_path):
    s = make_services(tmp_path, FixedClock("2026-12-20T21:00:00"), claude=ScriptedClaude(SCRIPT),
                      lead_phase=run_lead_step, write_phase=run_writing, render_phase=render_draft)
    s.versions = {"rules": "r-abc", "prompt": "p-123", "agents": "a-1", "skills": "s-1"}
    res = RunController(s, RunLock(s.settings.lock_path, pid=1, pid_alive=lambda p: False)).start()
    assert res.status == "draft_ready"
    return s


def test_files_written_and_data_complete(svc):
    out = svc.settings.editions_dir / "active" / RK
    html = out / f"clari5-weekly-{RK}-v1.html"
    data = json.loads((out / f"clari5-weekly-{RK}-v1.json").read_text(encoding="utf-8"))
    assert html.exists()
    assert [c["id"] for c in data["cards"]] == ["C20261220-1", "C20261220-2", "C20261220-3"]
    c1 = data["cards"][0]
    assert c1["what_happened"][0]["text"] == "RBI issued final directions on mule accounts with penalties up to ₹2.5 crore."
    assert c1["what_happened"][0]["finding_ids"] == ["F1"]
    assert c1["evidence"][0]["quotes"][0].startswith("The Reserve Bank of India on 15/12/2026")
    assert c1["evidence"][0]["url"] == "https://www.rbi.org.in/p/1"
    assert c1["actions"][0]["label"] == "Proposed by the model"
    assert {c["word"] for c in data["coverage"]} == {"Found"}
    assert data["edition"]["state"] == "Draft"
    assert data["versions"]["prompt"] == "p-123"
    assert svc.store.get_edition(RK)["state"] == "Draft"


def test_menu_has_12_entries_views_first_and_empty_category_text(svc):
    data = build_data(svc, RK)
    assert len(data["menu"]) == 12
    assert [m["label"] for m in data["menu"][:2]] == ["Executive Summary", "Regional Trends"]
    analysts = next(m for m in data["menu"] if m["id"] == "top_analysts")
    assert analysts["empty_text"] == "No new items"
    reg = next(m for m in data["menu"] if m["id"] == "regulatory")
    assert reg["cards"] == ["C20261220-1", "C20261220-2"] and reg["empty_text"] == ""
    assert [x["name"] for x in reg["coverage"]] == ["MAS", "RBI"]


def test_each_card_in_one_category_and_tiles_at_most_six(svc):
    data = build_data(svc, RK)
    cats = [m for m in data["menu"] if m["type"] == "category"]
    for c in data["cards"]:
        assert sum(c["id"] in m["cards"] for m in cats) == 1
    assert [t["type"] for t in data["tiles"]] == ["Deadline", "Event"]
    base = svc.store.get_card("C20261220-3")
    for i in range(4, 14):  # ten more tile-worthy Cards
        svc.store.add_card({**base, "id": f"C20261220-{i}", "position": i, "tile_type": "Forecast"})
    assert len(build_data(svc, RK)["tiles"]) == 6


def test_brief_actions_deadlines_and_changed(svc):
    data = build_data(svc, RK)
    assert data["brief"]["actions"][0]["text"] == "Map the rule to EFM alerts"
    assert len({a["card_id"] for a in data["brief"]["actions"]}) <= 5
    assert {c["card_id"] for c in data["brief"]["changed"]} == {"C20261220-1", "C20261220-2", "C20261220-3"}


def test_html_offline_no_external_requests(svc):
    html = render_html(build_data(svc, RK))
    assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)\s*=\s*[\"']?https?:", html, re.I)
    assert "@import" not in html and not re.search(r"url\(\s*['\"]?https?:", html)
    assert "default-src 'none'" in html  # CSP blocks any network load
    # Leadership brief is the first view: shown, dashboard hidden
    assert re.search(r'<div id="view-brief" class="content">', html)
    assert re.search(r'<main id="view-dash" class="hidden">', html)
    assert html.index('id="btn-brief" aria-pressed="true"') < html.index('id="btn-dash"')
    assert "Rules r-abc" in html and "Extraction prompt p-123" in html


def test_page_text_cannot_break_out_of_data_block(svc):
    svc.store.update_card("C20261220-1", title="Evil </script><script>alert(1)</script>")
    html = render_html(build_data(svc, RK))
    block = html.split('id="edition-data">', 1)[1].split("</script>", 1)[0]
    assert "<script>alert" not in block
    json.loads(block)


def test_paid_label_and_banner(svc):
    svc.store.update_finding("F2", paid=True)
    svc.store.update_card("C20261220-2", labels=["Draft", "Paid source: for internal purpose only"])
    svc.store.merge_run_json(RK, "notes", {"incomplete_regulator_batches": ["2026-12-20:regulators:1"]})
    data = build_data(svc, RK)
    assert "Paid source: for internal purpose only" in data["cards"][1]["labels"]
    assert data["cards"][1]["evidence"][0]["paid"] is True
    assert any("regulator batches" in b for b in data["edition"]["banner"])
    html = render_html(data)
    assert 'class="banner" role="alert"' in html


def test_coverage_words_distinct(svc):
    for nid, cov in [("rbi", "found"), ("mas", "nothing_new"), ("sbi", "failed")]:
        svc.store.set_coverage(RK, nid, "x", cov)
    svc.store.set_coverage(RK, "zz", "cap_reached", "not_searched")
    words = {(c["word"], c["colour"]) for c in build_data(svc, RK)["coverage"]}
    assert len(words) == 4


def test_store_index_marks_not_reviewed(svc):
    svc.store.update_card("C20261220-3", state="removed")
    data = build_data(svc, RK)
    idx = {s["finding_id"]: s for s in data["store_index"]}
    assert idx["F3"]["label"] == "Not reviewed"
    assert "F1" not in idx


def test_changed_since_last_with_an_earlier_edition(svc):
    """Regression (2026-12-14 catch-up run): the first run with an earlier edition crashed reading its Cards."""
    from clari5.render import mark_changed_since_last

    base = svc.store.get_card("C20261220-1")
    svc.store.add_card({**base, "id": "C20261213-1", "run_key": "2026-12-13", "state": "checked"})
    mark_changed_since_last(svc, RK)
    assert svc.store.get_card("C20261220-1")["changed_since_last"] in (False, 0)
    assert svc.store.get_card("C20261220-3")["changed_since_last"] in (True, 1)


def test_top_actions_rule_is_in_the_template():
    """Standing rule: one Top actions row per Card (its actions summarised into one line); several teams show as Multi."""
    from pathlib import Path
    t = (Path(__file__).resolve().parents[1] / "templates" / "report.html.j2").read_text(encoding="utf-8")
    assert "actionGroups" in t and "oneLine(g.items)" in t
    assert 'teams.length > 1 ? "Multi"' in t


def test_compliance_value_references_are_filled(svc):
    """Regression (2026-12-18 edition): compliance notes showed raw {{value:...}} placeholders."""
    svc.store.update_card("C20261220-1", compliance={"change": "Banks must report quickly [F1].",
                                                       "by_when": "Penalties up to {{value:F1:0}}.", "status": "final",
                                                       "module": "Enterprise Fraud Management"})
    comp = build_data(svc, RK)["cards"][0]["compliance"]
    assert comp["by_when"] == "Penalties up to ₹2.5 crore."
    assert comp["change"] == "Banks must report quickly [F1]."  # citations stay in the data file


def test_rerender_from_data_file(svc, tmp_path):
    from clari5.render import _store_numbers, rerender_html

    data = build_data(svc, RK)
    data["cards"][0]["compliance"] = {"by_when": "Due {{value:F1:0}} and {{value:F9:0}}."}
    p = tmp_path / f"clari5-weekly-{RK}-v1.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    html = rerender_html(p, _store_numbers(svc.store))
    assert html.name == f"clari5-weekly-{RK}-v1.html" and html.exists()
    saved = json.loads(p.read_text(encoding="utf-8"))
    assert saved["cards"][0]["compliance"]["by_when"] == "Due ₹2.5 crore and {{value:F9:0}}."  # unknown stays as is
    text = html.read_text(encoding="utf-8")
    assert 'id="edition-data"' in text and "default-src 'none'" in text


def test_report_has_every_view_and_tool(svc):
    html = render_html(build_data(svc, RK))
    for needle in ['id="view-head"', 'id="view-search"', 'id="btn-head"', 'id="btn-search"', 'id="diag-drawer"',
                   'id="jump-modal"', 'id="btn-review"', 'id="review-panel"', 'id="vs-q"', 'id="coverage"']:
        assert needle in html, needle
    # the page never shows an unfilled value reference
    assert "[value]" in html and "\\{\\{\\s*value" in html


SEND = {"url": "http://127.0.0.1:8765/review", "token": "t"}


@pytest.mark.parametrize("send", [None, SEND], ids=["download-only", "with-send"])
def test_review_mode_keeps_only_the_needed_controls(svc, send):
    html = render_html(build_data(svc, RK), send)
    for needle in ['id="rv-toggle"', 'id="reviewer"', 'id="rv-status"', 'id="dl"', 'id="rv-exit"', 'id="rv-drawer"', 'id="rv-list"',
                   'id="missed-url"', 'id="missed-point"', 'id="missed-cat"', 'id="missed-add"',
                   '"Edit text"', '"Remove"', '"Keep Card"', '"Accept"', '"Not useful"', '"Make a Card"']:
        assert needle in html, needle
    for gone in ['id="cp"', 'id="clr"', 'id="changes"', '$("#cp")', '$("#clr")', '$("#changes")', 'type: "number"', 'type="number"']:
        assert gone not in html, gone


def test_download_button_is_a_fallback_only_when_send_is_configured(svc):
    data = build_data(svc, RK)

    def dl_hidden(html):
        return "hidden" in re.search(r'<button[^>]*id="dl"[^>]*>', html).group(0)

    with_send, without = render_html(data, SEND), render_html(data)
    assert 'id="send"' in with_send and 'id="send-out"' in with_send and dl_hidden(with_send)
    assert 'id="send"' not in without and 'id="send-out"' not in without and not dl_hidden(without)

def test_rerender_keeps_the_send_button(svc, tmp_path):
    """Regression (2026-12-22): `rerender` dropped the Send address, so the page lost its Send button."""
    from clari5.render import rerender_html

    p = tmp_path / f"clari5-weekly-{RK}-v1.json"
    p.write_text(json.dumps(build_data(svc, RK), ensure_ascii=False, default=str), encoding="utf-8")
    html = rerender_html(p, send={"url": "http://127.0.0.1:8765/review", "token": "t"}).read_text(encoding="utf-8")
    assert 'id="send"' in html
