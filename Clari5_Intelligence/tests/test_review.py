import json

import pytest

from clari5.claude import ScriptedClaude
from clari5.claude.steps import run_lead_step, run_writing
from clari5.clock import FixedClock
from clari5.render import render_draft
from clari5.review import ReviewError, apply_changes, approve, back_to_draft, load_change_list, publish, reopen, start_review
from clari5.run.controller import RunController
from clari5.run.lock import RunLock

from runctl.harness import make_services

RK = "2026-12-20"


def card(title, sentences, fids, **kw):
    a = {"category": "regulatory", "title": title, "what_happened": sentences, "finding_ids": fids,
         "tag": "Pitch-Ready", "confidence": "High"}
    a.update(kw)
    return {"tool": "write_draft_card", "args": a}


def ok(cid, i):
    return {"tool": "record_check", "args": {"card_id": cid, "sentence_index": i, "verdict": "supported"}}


SCRIPT = {
    "writer": [
        card("RBI sets mule account rules", ["RBI issued final directions on mule accounts [F1]."], ["F1"],
             status_label="Final", actions=[{"text": "Map the rule to fraud alerts", "team": "Product"}]),
        card("MAS consults on scam liability", ["MAS issued a consultation paper on shared responsibility for scams [F2]."],
             ["F2"], status_label="Draft"),
    ],
    "checker-1-0": [ok("C20261220-1", 0), ok("C20261220-2", 0)],
}


@pytest.fixture
def svc(tmp_path):
    claude = ScriptedClaude(dict(SCRIPT))
    s = make_services(tmp_path, FixedClock("2026-12-20T21:00:00"), claude=claude, lead_phase=run_lead_step,
                      write_phase=run_writing, render_phase=render_draft)
    assert RunController(s, RunLock(s.settings.lock_path, pid=1, pid_alive=lambda p: False)).start().status == "draft_ready"
    return s


def changes(*items, version=1, reviewer="Neeta Kini"):
    return {"run_key": RK, "edition_version": version, "reviewer": reviewer, "changes": list(items)}


def test_states_and_approve_needs_name(svc):
    assert svc.store.get_edition(RK)["state"] == "Draft"
    start_review(svc, RK)
    with pytest.raises(ReviewError, match="name"):
        approve(svc, RK, "")
    assert svc.store.get_edition(RK)["state"] == "InReview"
    back_to_draft(svc, RK)
    start_review(svc, RK)
    with pytest.raises(ReviewError):
        publish(svc, RK)  # not approved yet
    ed = approve(svc, RK, "Neeta Kini")
    assert ed["state"] == "Approved" and ed["approved_by"] == "Neeta Kini"
    out = publish(svc, RK)
    assert out["edition"]["state"] == "Published" and out["edition"]["published_at"]


def test_incomplete_edition_not_approved_as_complete(svc):
    svc.store.upsert_edition(RK, incomplete=True)
    with pytest.raises(ReviewError, match="regulator"):
        approve(svc, RK, "Neeta Kini")
    assert approve(svc, RK, "Neeta Kini", accept_incomplete=True)["state"] == "Approved"


def test_remove_with_reason_logged_and_new_version(svc):
    res = apply_changes(svc, changes({"type": "remove", "card_id": "C20261220-2", "reason": "not relevant"}))
    assert res.ok and res.version == 2
    fb = [f for f in svc.store.feedback(RK) if f["change_type"] == "remove"]
    assert fb[0]["reason"] == "not relevant" and fb[0]["reviewer"] == "Neeta Kini" and fb[0]["card_id"] == "C20261220-2"
    assert [c["id"] for c in svc.store.cards(RK)] == ["C20261220-1"]
    assert res.paths["html"].name == f"clari5-weekly-{RK}-v2.html"
    # include brings it back
    res2 = apply_changes(svc, changes({"type": "include", "card_id": "C20261220-2"}, version=2))
    assert res2.ok and len(svc.store.cards(RK)) == 2


def test_stale_change_list_refused(svc):
    apply_changes(svc, changes({"type": "reorder", "card_id": "C20261220-2", "position": 1}))
    with pytest.raises(ReviewError, match="version"):
        apply_changes(svc, changes({"type": "remove", "card_id": "C20261220-1"}, version=1))


def test_reorder_and_recategorise_and_action(svc):
    aid = svc.store.actions(RK)[0]["id"]
    res = apply_changes(svc, changes(
        {"type": "reorder", "card_id": "C20261220-2", "position": 1},
        {"type": "recategorise", "card_id": "C20261220-2", "category": "fraud_trends", "reason": "wrong category"},
        {"type": "action", "action_id": aid, "status": "accepted", "owner": "Priya", "due": "2027-01-15"},
    ))
    assert res.ok
    cards = svc.store.cards(RK)
    assert sorted(cards, key=lambda c: c["position"])[0]["id"] == "C20261220-2"
    assert svc.store.get_card("C20261220-2")["category"] == "fraud_trends"
    a = svc.store.actions(RK)[0]
    assert (a["status"], a["owner"], a["due"]) == ("accepted", "Priya", "2027-01-15")


def test_edit_with_wrong_number_not_accepted(svc):
    before = svc.store.get_card("C20261220-1")["sentences"][0]["text"]
    res = apply_changes(svc, changes({"type": "edit_sentence", "card_id": "C20261220-1", "index": 0,
                                      "text": "RBI fined 12 banks for mule accounts.", "reason": "wrong fact"}))
    assert not res.ok
    assert any("number" in r for r in res.rejected), res.rejected
    c = svc.store.get_card("C20261220-1")
    assert c["sentences"][0]["text"] == before and c["state"] == "checked"
    fb = [f for f in svc.store.feedback(RK) if f["change_type"] == "edit_sentence"]
    assert fb and json.loads(fb[-1]["detail"])["accepted"] is False


def test_edit_title_with_wrong_number_not_accepted(svc):
    res = apply_changes(svc, changes({"type": "edit_title", "card_id": "C20261220-1", "text": "RBI fines 40 banks"}))
    assert not res.ok and svc.store.get_card("C20261220-1")["title"] == "RBI sets mule account rules"


def test_good_edit_rechecked_and_accepted(svc):
    svc.claude.root["checker-2-0"] = [ok("C20261220-1", 0)]
    res = apply_changes(svc, changes({"type": "edit_sentence", "card_id": "C20261220-1", "index": 0,
                                      "text": "RBI issued final directions to all banks on mule accounts.", "reason": "too long"}))
    assert res.ok, res.rejected
    s = svc.store.get_card("C20261220-1")["sentences"][0]
    assert s["text"] == "RBI issued final directions to all banks on mule accounts. [F1]" and s["checked"]
    assert "checker-2-0" in svc.claude.steps_run


def test_edit_checker_says_not_supported_rolls_back(svc):
    svc.claude.root["checker-2-0"] = [{"tool": "record_check", "args": {"card_id": "C20261220-1", "sentence_index": 0,
                                                                        "verdict": "not supported"}}]
    res = apply_changes(svc, changes({"type": "edit_sentence", "card_id": "C20261220-1", "index": 0,
                                      "text": "RBI banned all mule accounts nationwide."}))
    assert not res.ok and "checker: not supported" in res.rejected[0]
    assert svc.store.get_card("C20261220-1")["sentences"][0]["text"] == "RBI issued final directions on mule accounts [F1]."


def test_promote_store_item_passes_gates_and_checker(svc):
    assert svc.store.get_finding("F3")["state"] == "to_writer"
    svc.claude.root["checker-2-0"] = [ok("C20261220-3", 0)]
    res = apply_changes(svc, changes({"type": "promote", "finding_id": "F3", "category": "top_banks"}))
    assert res.ok, res.rejected
    c = svc.store.get_card("C20261220-3")
    assert c["state"] == "checked" and c["created_by"] == "promoted" and c["position"] == 3
    assert svc.store.get_finding("F3")["state"] == "on_card"


def test_promote_not_checked_is_not_added(svc):
    res = apply_changes(svc, changes({"type": "promote", "finding_id": "F3", "category": "top_banks"}))
    assert not res.ok
    assert svc.store.get_card("C20261220-3")["state"] == "removed"
    assert svc.store.get_finding("F3")["state"] == "store_only"


def test_reissue_note_shown(svc):
    approve(svc, RK, "Neeta Kini")
    publish(svc, RK)
    with pytest.raises(ReviewError):
        reopen(svc, RK, "")
    ed = reopen(svc, RK, "Removed the MAS Card after the consultation was withdrawn.")
    assert ed["state"] == "Draft" and ed["version"] == 2
    apply_changes(svc, changes({"type": "remove", "card_id": "C20261220-2", "reason": "wrong fact"}, version=2))
    approve(svc, RK, "Neeta Kini")
    out = publish(svc, RK)
    html = out["paths"]["html"].read_text(encoding="utf-8")
    assert "Reissued:" in html and "consultation was withdrawn" in html


def test_change_list_file_loader(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"run_key": RK, "changes": []}), encoding="utf-8")
    assert load_change_list(p)["run_key"] == RK
    p.write_text("[]", encoding="utf-8")
    with pytest.raises(ReviewError):
        load_change_list(p)


def test_missed_link_with_data_point_becomes_checked_card(svc):
    f = svc.store.get_finding("F3")
    point = f["quotes"][0]["text"].split()[1:4]          # a few words that are on the page
    svc.claude.root["checker-2-0"] = [ok("C20261220-3", 0)]
    res = apply_changes(svc, changes({"type": "missed_item", "url": f["url"], "data_point": " ".join(point),
                                      "category": "top_banks"}))
    assert res.ok, res.rejected
    c = svc.store.get_card("C20261220-3")
    assert c["state"] == "checked" and c["created_by"] == "reviewer_link" and c["finding_ids"] == ["F3"]


def test_missed_link_data_point_not_on_page_is_refused(svc):
    f = svc.store.get_finding("F3")
    res = apply_changes(svc, changes({"type": "missed_item", "url": f["url"], "data_point": "₹987654 crore"}))
    assert not res.ok and "not in any Finding" in res.rejected[0]
    assert svc.store.get_finding("F3")["state"] == "to_writer"


def test_missed_link_must_be_https(svc):
    res = apply_changes(svc, changes({"type": "missed_item", "url": "http://example.com/x"}))
    assert not res.ok and "https" in res.rejected[0]


def test_read_link_runs_the_normal_page_path(svc):
    f = svc.store.get_finding("F3")
    before = len(svc.store.findings(RK))
    code, entry = RunController(svc).read_link(RK, f["url"])
    assert code in ("found", "no_new_items", "duplicate", "unchanged", "kimi_error", "kimi_invalid_json"), code
    assert entry.id and len(svc.store.findings(RK)) >= before
    rows = svc.store.all("SELECT * FROM pages WHERE run_key = ? AND url = ? ORDER BY id", [RK, f["url"]])
    assert rows and rows[-1]["name_id"] == entry.id


# ---- what the review teaches the next run (clari5.learning) -------------------------------------

def test_a_reviewers_link_is_watched_once_its_card_is_accepted(svc):
    from clari5.learning.sources import load_sources
    from clari5.register import Register

    f = svc.store.get_finding("F3")
    point = " ".join(f["quotes"][0]["text"].split()[1:4])
    svc.claude.root["checker-2-0"] = [ok("C20261220-3", 0)]
    svc.register = Register(entries=[e for e in svc.register.entries if "sbi.bank.in" not in e.domains])

    res = apply_changes(svc, changes({"type": "missed_item", "url": f["url"], "data_point": point,
                                      "category": "top_banks"}))
    assert res.ok, res.rejected
    [source] = load_sources(svc.settings)
    assert source.domain == "sbi.bank.in" and source.added_by == "Neeta Kini" and source.added_run == RK
    assert source.seed_urls == [f["url"]]


def test_a_link_to_a_name_already_watched_teaches_nothing_new(svc):
    from clari5.learning.sources import load_sources

    f = svc.store.get_finding("F3")
    point = " ".join(f["quotes"][0]["text"].split()[1:4])
    svc.claude.root["checker-2-0"] = [ok("C20261220-3", 0)]
    assert apply_changes(svc, changes({"type": "missed_item", "url": f["url"], "data_point": point,
                                       "category": "top_banks"})).ok
    assert load_sources(svc.settings) == [], "sbi.bank.in is already in the register"


def test_a_link_whose_card_fails_the_checker_is_not_watched(svc):
    from clari5.learning.sources import load_sources
    from clari5.register import Register

    f = svc.store.get_finding("F3")
    point = " ".join(f["quotes"][0]["text"].split()[1:4])
    svc.claude.root["checker-2-0"] = [{"tool": "record_check", "args": {
        "card_id": "C20261220-3", "sentence_index": 0, "verdict": "not supported"}}]
    svc.register = Register(entries=[e for e in svc.register.entries if "sbi.bank.in" not in e.domains])

    res = apply_changes(svc, changes({"type": "missed_item", "url": f["url"], "data_point": point,
                                      "category": "top_banks"}))
    assert not res.ok
    assert load_sources(svc.settings) == [], "only an accepted change teaches anything"


def test_every_change_records_what_the_card_was_about(svc):
    apply_changes(svc, changes({"type": "remove", "card_id": "C20261220-2", "reason": "not relevant"}))
    [row] = [f for f in svc.store.feedback(RK) if f["change_type"] == "remove"]
    ctx = json.loads(row["detail"])["context"] if isinstance(row["detail"], str) else row["detail"]["context"]
    assert ctx["category"] == "regulatory" and ctx["name"] == "MAS" and ctx["domain"] == "mas.gov.sg"


def test_removing_cards_from_a_learned_source_retires_it(svc):
    from clari5.learning.sources import add_source, load_sources

    add_source(svc.settings, "https://mas.gov.sg/p/1", "regulatory", "Neeta Kini", RK, register=None)
    svc.settings.run.learning.retire_after = 1
    apply_changes(svc, changes({"type": "remove", "card_id": "C20261220-2", "reason": "not relevant"}))
    assert load_sources(svc.settings)[0].retired, "the reviewer kept removing it, so it stops running weekly"
