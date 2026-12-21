"""The review feedback loop: the inbox, learned sources and the digest.

The rule under test throughout: the reviewer's change list is the only thing that teaches the system, and
only a change that was accepted teaches anything.
"""

import json
import threading
import urllib.error
import urllib.request
from datetime import date
from http.server import ThreadingHTTPServer

import pytest

from clari5.clock import FixedClock
from clari5.learning import (InboxError, already_ingested, check_change_list, ingest, pending_files,
                             save_change_list, send_token, token_ok)
from clari5.learning.digest import build, finding_boost, for_writer_view, load, write as write_digest
from clari5.learning.sources import (add_source, load_sources, merge_into_register, note_removal,
                                     register_entries)
from clari5.register import Register

from runctl.harness import make_services

RK = "2026-12-20"


@pytest.fixture
def svc(tmp_path):
    s = make_services(tmp_path, FixedClock("2026-12-20T21:00:00"))
    yield s
    s.close()


def change_list(*items, run_key=RK, version=1, reviewer="Neeta Kini"):
    return {"run_key": run_key, "edition_version": version, "reviewer": reviewer, "changes": list(items)}


def raw(obj) -> bytes:
    return json.dumps(obj).encode("utf-8")


# ---- the inbox ---------------------------------------------------------------------------------

def test_a_change_list_is_saved_once_however_often_it_is_sent(svc):
    body = raw(change_list({"type": "remove", "card_id": "C20261220-1", "reason": "not relevant"}))
    first, sha1 = save_change_list(svc.settings, body)
    second, sha2 = save_change_list(svc.settings, body)
    assert first == second and sha1 == sha2
    assert len(pending_files(svc.settings)) == 1
    assert json.loads(first.read_text(encoding="utf-8"))["reviewer"] == "Neeta Kini"


def test_two_different_reviews_both_wait_in_the_inbox(svc):
    save_change_list(svc.settings, raw(change_list({"type": "remove", "card_id": "C20261220-1"})))
    save_change_list(svc.settings, raw(change_list({"type": "remove", "card_id": "C20261220-2"})))
    assert len(pending_files(svc.settings)) == 2


@pytest.mark.parametrize("payload", [
    b"not json at all",
    b'{"run_key": "2026-12-20"}',                       # no changes
    b'{"run_key": "nope", "changes": [{"type": "remove"}]}',   # run_key is not a date
    b'{"run_key": "2026-12-20", "changes": []}',        # nothing to apply
    b'{"run_key": "2026-12-20", "changes": ["remove"]}',  # a change must be an object
    b'["a list, not a change list"]',
])
def test_anything_that_is_not_a_change_list_is_refused(svc, payload):
    with pytest.raises(InboxError):
        save_change_list(svc.settings, payload)
    assert pending_files(svc.settings) == []


def test_a_huge_body_is_refused_before_it_is_read(svc):
    with pytest.raises(InboxError, match="too large"):
        save_change_list(svc.settings, b"x" * 3_000_000)


def test_the_token_is_stable_and_checked(svc):
    token = send_token(svc.settings)
    assert token and send_token(svc.settings) == token   # an older Report keeps working
    assert token_ok(svc.settings, token)
    assert not token_ok(svc.settings, "something else")
    assert not token_ok(svc.settings, "")


# ---- ingest ------------------------------------------------------------------------------------

class FakeApply:
    """Stands in for apply_changes: the gates and the checker have their own tests."""

    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def __call__(self, svc, data):
        from clari5.review import ApplyResult, ReviewError

        if self.fail:
            raise ReviewError(self.fail)
        self.calls.append(data)
        return ApplyResult(version=len(self.calls) + 1, accepted=["C20261220-1"], rejected=[])


def test_ingest_applies_each_list_once_and_empties_the_inbox(svc):
    body = raw(change_list({"type": "remove", "card_id": "C20261220-1"}))
    save_change_list(svc.settings, body)
    apply_fn = FakeApply()

    results = ingest(svc, apply_fn)
    assert [r.status for r in results] == ["applied"] and len(apply_fn.calls) == 1
    assert pending_files(svc.settings) == []
    assert (svc.settings.inbox_dir / "applied").exists()

    save_change_list(svc.settings, body)                 # the reviewer pressed Send again
    results = ingest(svc, apply_fn)
    assert [r.status for r in results] == ["skipped"]
    assert len(apply_fn.calls) == 1, "the same review must never be applied twice"


def test_ingest_moves_a_refused_list_aside_with_the_reason(svc):
    save_change_list(svc.settings, raw(change_list({"type": "remove", "card_id": "C20261220-1"})))
    results = ingest(svc, FakeApply(fail="the change list is for version 1, the edition is at version 2"))
    assert [r.status for r in results] == ["refused"] and "version" in results[0].detail
    assert pending_files(svc.settings) == []
    assert (svc.settings.inbox_dir / "refused").exists()


def test_ingest_on_an_empty_inbox_does_nothing(svc):
    assert ingest(svc, FakeApply()) == []


def test_a_file_dropped_into_the_inbox_by_hand_is_checked_too(svc):
    svc.settings.inbox_dir.mkdir(parents=True, exist_ok=True)
    (svc.settings.inbox_dir / "changes-hand-written.json").write_text("{ not json", encoding="utf-8")
    assert [r.status for r in ingest(svc, FakeApply())] == ["refused"]


def test_ingest_records_what_it_applied(svc):
    body = raw(change_list({"type": "remove", "card_id": "C20261220-1"}))
    _path, sha = save_change_list(svc.settings, body)
    assert not already_ingested(svc.settings, sha)
    ingest(svc, FakeApply())
    assert already_ingested(svc.settings, sha)


# ---- learned sources ---------------------------------------------------------------------------

def test_a_link_the_reviewer_added_is_watched_from_the_next_run(svc):
    added, note = add_source(svc.settings, "https://fraudweekly.example/article-1", "top_journals", "Neeta Kini", RK,
                             svc.register)
    assert added and "watched" in note
    [source] = load_sources(svc.settings)
    assert source.domain == "fraudweekly.example" and source.added_by == "Neeta Kini" and source.added_run == RK

    [entry] = register_entries(svc.settings)
    assert entry.listing_pages == ["https://fraudweekly.example/article-1"], "the page itself is read again"
    assert entry.search_queries(2)[0].startswith("site:fraudweekly.example"), "and the site is searched for new items"
    assert entry.tier == 1


def test_a_second_link_from_the_same_site_is_another_page_not_another_source(svc):
    add_source(svc.settings, "https://fraudweekly.example/a", "top_journals", "N", RK, svc.register)
    added, note = add_source(svc.settings, "https://fraudweekly.example/b", "top_journals", "N", RK, svc.register)
    assert not added and "already watched" in note
    [source] = load_sources(svc.settings)
    assert source.seed_urls == ["https://fraudweekly.example/a", "https://fraudweekly.example/b"]


def test_a_site_the_register_already_watches_is_not_learned_again(svc):
    added, note = add_source(svc.settings, "https://www.rbi.org.in/p/9", "regulatory", "N", RK, svc.register)
    assert not added and "already a watched name" in note
    assert load_sources(svc.settings) == []


def test_only_https_links_are_watched(svc):
    added, note = add_source(svc.settings, "http://fraudweekly.example/a", "top_journals", "N", RK, svc.register)
    assert not added and "https" in note


def test_the_cap_on_learned_sources_holds(svc):
    svc.settings.run.learning.max_sources = 2
    for i in range(3):
        add_source(svc.settings, f"https://site{i}.example/a", "top_journals", "N", RK, svc.register)
    sources = load_sources(svc.settings)
    assert len(sources) == 2
    added, note = add_source(svc.settings, "https://site9.example/a", "top_journals", "N", RK, svc.register)
    assert not added and "max_sources" in note


def test_a_source_retires_only_after_the_reviewer_keeps_removing_it(svc):
    add_source(svc.settings, "https://fraudweekly.example/a", "top_journals", "N", RK, svc.register)
    svc.settings.run.learning.retire_after = 3
    assert note_removal(svc.settings, "https://fraudweekly.example/a") == ""
    assert note_removal(svc.settings, "https://fraudweekly.example/b") == ""
    assert load_sources(svc.settings)[0].retired is False
    note = note_removal(svc.settings, "https://fraudweekly.example/c")
    assert "retired" in note
    source = load_sources(svc.settings)[0]
    assert source.retired and source.removals == 3
    assert register_entries(svc.settings)[0].tier == 2, "a retired source rotates instead of running every week"


def test_a_removal_from_a_site_that_was_never_learned_changes_nothing(svc):
    assert note_removal(svc.settings, "https://www.rbi.org.in/p/1") == ""
    assert load_sources(svc.settings) == []


def test_learned_sources_are_merged_on_top_of_the_register_never_into_it(svc):
    add_source(svc.settings, "https://fraudweekly.example/a", "top_journals", "N", RK, svc.register)
    merged = merge_into_register(svc.settings, svc.register)
    assert len(merged.entries) == len(svc.register.entries) + 1
    assert "fraudweekly.example" in {d for e in merged.entries for d in e.domains}
    register_yaml = (svc.settings.project_dir / "config" / "register.yaml").read_text(encoding="utf-8")
    assert "fraudweekly.example" not in register_yaml, "config/register.yaml is hand-edited only"


def test_a_learned_name_never_shadows_a_hand_written_one(svc):
    add_source(svc.settings, "https://fraudweekly.example/a", "top_journals", "N", RK, svc.register)
    clash = Register(entries=[e.model_copy(update={"domains": ["fraudweekly.example"]}) for e in svc.register.entries])
    assert len(merge_into_register(svc.settings, clash).entries) == len(clash.entries)


def test_switching_learning_off_stops_both_halves(svc):
    add_source(svc.settings, "https://fraudweekly.example/a", "top_journals", "N", RK, svc.register)
    svc.settings.run.learning.enabled = False
    assert merge_into_register(svc.settings, svc.register) is svc.register
    added, note = add_source(svc.settings, "https://other.example/a", "top_journals", "N", RK, svc.register)
    assert not added and "switched off" in note


def test_a_damaged_sources_file_never_stops_a_run(svc):
    svc.settings.learning_dir.mkdir(parents=True, exist_ok=True)
    (svc.settings.learning_dir / "review_sources.yaml").write_text("sources: [[[", encoding="utf-8")
    assert load_sources(svc.settings) == []
    assert merge_into_register(svc.settings, svc.register) is svc.register


# ---- the digest --------------------------------------------------------------------------------

def feedback(svc, run_key, change_type, reason="", detail=None, card_id="C1"):
    svc.store.add_feedback(run_key, change_type, card_id=card_id, reason=reason, reviewer="Neeta Kini",
                           detail=detail or {})


def context(name="", category="", domain="", team=""):
    return {"context": {"name": name, "category": category, "domain": domain, "team": team}}


def need_a_repeat(svc, hits=3, editions=2):
    """The pattern rule is what these tests are about, so they set it rather than follow config/run.yaml."""
    cfg = svc.settings.run.learning
    cfg.min_hits, cfg.min_editions = hits, editions


def test_one_review_teaches_at_once_when_the_thresholds_are_one(svc):
    need_a_repeat(svc, 1, 1)
    feedback(svc, RK, "remove", "not relevant", context(name="SBI", category="top_banks"))
    digest = build(svc)
    assert [x["value"] for x in digest["avoid"]["names"]] == ["SBI"]
    assert digest["avoid"]["names"][0] == {"value": "SBI", "hits": 1, "editions": 1}
    assert digest["boosts"]["names"]["SBI"] < 0


def test_the_nudge_from_one_review_is_still_capped(svc):
    need_a_repeat(svc, 1, 1)
    svc.settings.run.learning.max_boost = 0.5
    for _ in range(40):
        feedback(svc, RK, "remove", "not relevant", context(name="SBI", category="top_banks"))
    assert abs(finding_boost(build(svc), "SBI", "top_banks", "sbi.co.in")) <= 0.5


def test_a_change_that_was_not_accepted_teaches_nothing_even_at_one(svc):
    need_a_repeat(svc, 1, 1)
    feedback(svc, RK, "remove", "not relevant", context(name="SBI") | {"accepted": False})
    assert build(svc)["avoid"]["names"] == []


def test_nothing_is_learned_from_one_week(svc):
    need_a_repeat(svc)
    for _ in range(5):
        feedback(svc, RK, "remove", "not relevant", context(name="SBI", category="top_banks"))
    digest = build(svc)
    assert digest["avoid"]["names"] == [], "five removals in one edition is still one week's opinion"


def test_a_pattern_across_editions_is_learned(svc):
    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "remove", "not relevant", context(name="SBI", category="top_banks"))
    digest = build(svc)
    assert [x["value"] for x in digest["avoid"]["names"]] == ["SBI"]
    assert digest["avoid"]["names"][0]["hits"] == 3 and digest["avoid"]["names"][0]["editions"] == 3
    assert digest["boosts"]["names"]["SBI"] < 0


def test_a_change_that_was_not_accepted_teaches_nothing(svc):
    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "remove", "not relevant", context(name="SBI") | {"accepted": False})
    digest = build(svc)
    assert digest["avoid"]["names"] == []
    assert digest["counts"]["not accepted"] == 3, "it is still logged, for diagnosis"


def test_approving_and_publishing_teach_nothing(svc):
    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "approve", card_id="")
        feedback(svc, run_key, "publish", card_id="")
    digest = build(svc)
    assert digest["counts"] == {} and digest["notes"] == []
    assert digest["boosts"] == {"names": {}, "categories": {}, "sources": {}}


def test_the_reviewer_taking_a_removal_back_is_the_opposite_signal(svc):
    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "include", detail=context(name="MAS"))
    assert [x["value"] for x in build(svc)["prefer"]["names"]] == ["MAS"]


def test_removal_reasons_become_notes_for_the_writer(svc):
    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "remove", "too long", context(name="RBI"))
    notes = build(svc)["notes"]
    assert any("too long" in n and "two sentences" in n for n in notes)


def test_the_reviewers_own_edits_are_kept_as_style(svc):
    feedback(svc, RK, "edit_sentence", detail={"accepted": True, "before": "A very long sentence.", "after": "Short."})
    assert build(svc)["style"] == [{"before": "A very long sentence.", "after": "Short."}]


def test_only_the_recent_editions_are_read(svc):
    need_a_repeat(svc, 3, 2)
    svc.settings.run.learning.editions = 2
    for run_key in ("2026-11-01", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "remove", "not relevant", context(name="SBI"))
    assert build(svc)["editions"] == ["2026-12-20", "2026-12-13"]
    assert build(svc)["avoid"]["names"] == [], "only two of the three removals are in range"


def test_the_boost_never_passes_its_cap(svc):
    svc.settings.run.learning.max_boost = 1.0
    for run_key in (f"2026-{m:02d}-01" for m in range(1, 9)):
        feedback(svc, run_key, "remove", "not relevant", context(name="SBI", category="top_banks", domain="x.example"))
    digest = build(svc)
    assert all(abs(v) <= 1.0 for field in digest["boosts"].values() for v in field.values())
    # name, category and source together still cannot move a Finding by more than the cap
    assert finding_boost(digest, "SBI", "top_banks", "x.example") == -1.0


def test_the_digest_files_are_written_and_read_back(svc):
    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "remove", "not relevant", context(name="SBI"))
    paths = write_digest(svc)
    assert paths["preferences"].exists() and paths["readable"].exists() and paths["proposals"].exists()
    assert "SBI" in paths["readable"].read_text(encoding="utf-8")
    assert load(svc.settings)["avoid"]["names"][0]["value"] == "SBI"


def test_no_digest_file_means_no_preferences(svc):
    assert load(svc.settings) == {}
    assert for_writer_view({}) == {}


def test_a_damaged_digest_file_means_no_preferences(svc):
    svc.settings.learning_dir.mkdir(parents=True, exist_ok=True)
    (svc.settings.learning_dir / "preferences.json").write_text("{ not json", encoding="utf-8")
    assert load(svc.settings) == {}


def test_switching_learning_off_hides_the_digest(svc):
    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "remove", "not relevant", context(name="SBI"))
    write_digest(svc)
    svc.settings.run.learning.enabled = False
    assert load(svc.settings) == {}


def test_the_writer_is_shown_guidance_not_counts_or_boosts(svc):
    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "remove", "not relevant", context(name="SBI"))
    view = for_writer_view(build(svc))
    assert "SBI" in view["avoid_names"] and view["notes"]
    assert "boosts" not in view and "counts" not in view


# ---- the local server ----------------------------------------------------------------------------

class _NoIndex:
    """The Send route never touches the vault index."""
    docs: list = []
    semantic = False

    def refresh(self):
        return {"notes": 0, "semantic": False}

    def facets(self):
        return {}


@pytest.fixture
def server(svc):
    from clari5.vaultsearch import make_handler

    send_token(svc.settings)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(_NoIndex(), "vault", svc.settings))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield svc, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=5)


def post(base, body, token="", origin="null"):
    req = urllib.request.Request(base + "/review", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-Clari5-Token": token,
                                          "Origin": origin})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, json.loads(r.read())


def test_the_send_button_puts_a_change_list_in_the_inbox(server):
    svc, base = server
    status, body = post(base, raw(change_list({"type": "remove", "card_id": "C20261220-1"})),
                        send_token(svc.settings))
    assert status == 200 and body["ok"] and body["file"].startswith("changes-2026-12-20-v1-")
    assert len(pending_files(svc.settings)) == 1


def test_a_page_without_the_token_cannot_post_a_review(server):
    svc, base = server
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, raw(change_list({"type": "remove", "card_id": "C1"})), "a guess")
    assert e.value.code == 403
    assert pending_files(svc.settings) == []


def test_a_website_cannot_post_a_review(server):
    svc, base = server
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, raw(change_list({"type": "remove", "card_id": "C1"})), send_token(svc.settings),
             origin="https://example.com")
    assert e.value.code == 403
    assert pending_files(svc.settings) == []


def test_rubbish_sent_to_the_server_is_refused_not_saved(server):
    svc, base = server
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, b"{}", send_token(svc.settings))
    assert e.value.code == 400
    assert pending_files(svc.settings) == []


def test_the_server_refuses_any_path_but_review(server):
    svc, base = server
    req = urllib.request.Request(base + "/search", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 404


def test_check_change_list_is_the_same_rule_everywhere():
    with pytest.raises(InboxError):
        check_change_list({"run_key": RK})
    assert check_change_list(change_list({"type": "remove"}))["run_key"] == RK


# ---- what must never leave the project ----------------------------------------------------------

def test_what_the_reviews_taught_never_reaches_the_extraction_model(svc):
    """The digest is Clari5's own judgement, like the profile and the customer list: Claude steps only."""
    from clari5.extraction import build_messages
    from clari5.parse import DocumentText
    from clari5.rules.build import prompt_body

    for run_key in ("2026-12-06", "2026-12-13", "2026-12-20"):
        feedback(svc, run_key, "remove", "not relevant", context(name="SBI", domain="sbi.bank.in"))
    digest = build(svc)
    assert digest["notes"], "there is something to leak in the first place"

    sent = json.dumps(build_messages(prompt_body(), DocumentText("a page"), "RBI", ["Reserve Bank of India"],
                                     date(2026, 12, 13), date(2026, 12, 20)))
    for note in digest["notes"]:
        assert note not in sent
    for item in digest["avoid"]["names"]:
        assert f"removed {item['hits']}" not in sent


def test_a_learned_source_is_searched_with_public_words_only(svc):
    add_source(svc.settings, "https://fraudweekly.example/a", "top_journals", "Neeta Kini", RK, svc.register)
    [entry] = register_entries(svc.settings)
    query = " ".join(entry.search_queries(2))
    assert query == "site:fraudweekly.example fraud OR AML OR payments OR regulation"
    assert "Neeta Kini" not in query, "the reviewer's name is not a search term"
