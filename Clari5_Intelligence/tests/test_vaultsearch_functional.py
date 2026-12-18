"""Hard functional tests of the search service: scope, every filter, odd queries, snippets, HTTP behaviour.

Fake models only (no downloads). The real-vault retrieval quality is measured by tests/eval_search_queries.py.
"""

import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from clari5.vaultsearch import VaultIndex, make_handler
from test_vaultsearch import fake_embed


def finding(vault, rel, category, edition, title, body, tags=("clari5/finding",), links=""):
    p = vault / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    tag_lines = "".join(f"- {t}\n" for t in tags)
    p.write_text(f"---\ntype: clari5-finding\nedition: '{edition}'\ncategory: {category}\nname: N\ntags:\n{tag_lines}---\n\n"
                 f"<!-- Written by clari5. -->\n\n# {title}\n\n{body}\n\n## Source\n\n- [site.com](https://site.com/x) · published {edition}\n"
                 f"\n## Links\n\n{links}\n\n## My notes\n", encoding="utf-8")


@pytest.fixture
def ix(tmp_path):
    v = tmp_path / "vault"
    finding(v, "A/F1.md", "Regulatory", "2026-12-13", "Mule hold rule", "Banks may hold suspected mule accounts for ten days.",
            tags=("clari5/finding", "clari5/category/regulatory"), links="- Card: Zebra unicorn card ([[2026-12-13]])")
    finding(v, "A/F2.md", "Banks", "2026-12-13", "Kotak outage", "Kotak suspended net banking after suspicious cloud activity.")
    finding(v, "B/F3.md", "Banks", "2026-12-16", "Kotak restored", "Kotak restored UPI and net banking on Monday.")
    finding(v, "B/F4.md", "Journals", "2026-12-16", "Open banking study", "Open banking has a null effect on transaction depth.")
    finding(v, "B/F5.md", "Competitors", "2026-12-16", "SEON agents", "SEON launched agents that match human accuracy [[F4|see this]] and [link](https://x.y).")
    (v / "E").mkdir()
    (v / "E/2026-12-16.md").write_text("---\ntype: clari5-edition\nedition: '2026-12-16'\n---\n\n# Edition overview\n\n"
                                       "Kotak restored UPI, open banking, SEON agents, mule accounts, everything.\n", encoding="utf-8")
    index = VaultIndex(v, tmp_path / "idx", fake_embed, None)
    index.refresh()
    return index


def paths(res):
    return [r["path"] for r in res]


# ---- scope and filters ---------------------------------------------------------------------------
def test_edition_scope_never_leaks(ix):
    res = ix.search("Kotak net banking", edition="2026-12-13")
    assert res and all(r["edition"] == "2026-12-13" for r in res)
    res = ix.search("Kotak net banking", edition="2026-12-16")
    assert res and all(r["edition"] == "2026-12-16" for r in res)


def test_whole_vault_when_no_edition(ix):
    assert {r["edition"] for r in ix.search("Kotak net banking")} >= {"2026-12-13", "2026-12-16"}


def test_unknown_edition_gives_nothing(ix):
    assert ix.search("Kotak", edition="1999-01-01") == []


@pytest.mark.parametrize("cat", ["Banks", "banks", "BANKS", "Top Banks", "top banks", " Top Banks "])
def test_category_variants_all_match_banks(ix, cat):
    res = ix.search("Kotak", category=cat)
    assert res and all(r["category"] == "Banks" for r in res)


def test_category_filters_out_others(ix):
    assert all(r["category"] == "Regulatory" for r in ix.search("mule hold banking", category="Regulatory"))
    assert ix.search("Kotak", category="Fraud Trends") == []
    assert ix.search("Kotak", category="Nonexistent") == []


def test_top_journals_alias(ix):
    assert paths(ix.search("open banking", category="Top Journals")) == ["B/F4.md"]


def test_category_and_edition_combined(ix):
    res = ix.search("Kotak", category="Top Banks", edition="2026-12-16")
    assert paths(res) == ["B/F3.md"]


def test_tag_and_type_filters(ix):
    assert paths(ix.search("mule hold", tag="clari5/category/regulatory")) == ["A/F1.md"]
    assert ix.search("mule hold", tag="nope") == []
    assert all(r["type"] == "clari5-edition" for r in ix.search("everything overview", kind="clari5-edition"))
    assert all(r["type"] == "clari5-finding" for r in ix.search("Kotak", kind="clari5-finding"))


def test_limit_is_respected(ix):
    assert len(ix.search("Kotak net banking", limit=2)) == 2
    assert len(ix.search("Kotak net banking", limit=1)) == 1


# ---- odd queries ---------------------------------------------------------------------------------
@pytest.mark.parametrize("q", ["", "   ", "\n\t", "the of and", "?!", "***", "()", "[[", "\\"])
def test_empty_or_meaningless_queries_return_nothing_and_do_not_crash(ix, q):
    assert ix.search(q) == []


@pytest.mark.parametrize("q", ["Kotak (outage)", "Kotak [net]", "mule\\accounts", "50% of 'Kotak'", 'say "Kotak"', "Kotak; DROP TABLE",
                               "<script>alert(1)</script> Kotak", "KOTAK", "kotak!!!", "ǨÖTAK Kotak", "Kotak 銀行 банк"])
def test_special_characters_do_not_break_search(ix, q):
    res = ix.search(q)
    assert isinstance(res, list)


def test_very_long_query(ix):
    assert isinstance(ix.search("Kotak " * 2000), list)


def test_case_and_punctuation_insensitive(ix):
    assert paths(ix.search("KOTAK, NET-BANKING!!!"))[:2] != [] and "A/F2.md" in paths(ix.search("KOTAK, NET-BANKING!!!"))


# ---- what gets searched and shown ----------------------------------------------------------------
def test_links_section_is_not_searched(ix, tmp_path):
    # "Zebra unicorn" appears only in F1's "## Links" (the linked Card title), so keyword search must not find it
    kw = VaultIndex(tmp_path / "vault", tmp_path / "idx_kw", None, None)
    assert kw.search("zebra unicorn") == []
    assert paths(kw.search("mule"))[0] == "A/F1.md"


def test_exact_phrase_ranks_first(ix):
    assert ix.search("suspended net banking after suspicious cloud activity")[0]["path"] == "A/F2.md"


def test_wiki_and_markdown_links_cleaned_in_snippet(ix):
    snip = ix.search("SEON launched agents")[0]["snippet"]
    assert "[[" not in snip and "](" not in snip and "see this" in snip


def test_snippet_shows_the_matching_passage(ix):
    s = ix.search("net banking")[0]["snippet"]
    assert "net banking" in s.lower()


def test_edition_overview_ranks_below_real_findings_but_is_findable(ix):
    assert ix.search("Kotak restored UPI")[0]["type"] == "clari5-finding"
    assert any(r["type"] == "clari5-edition" for r in ix.search("Kotak restored UPI"))


def test_result_fields(ix):
    r = ix.search("Kotak")[0]
    assert set(r) >= {"path", "title", "category", "edition", "type", "name", "tags", "url", "score", "snippet"}


# ---- index maintenance ---------------------------------------------------------------------------
def test_new_note_found_without_restart_and_deleted_note_disappears(ix, tmp_path):
    v = tmp_path / "vault"
    finding(v, "C/F9.md", "Fraud Trends", "2026-12-20", "Brand new", "Quokka phishing wave hits regional lenders.")
    assert paths(ix.search("quokka phishing")) == ["C/F9.md"]
    (v / "C/F9.md").unlink()
    assert ix.search("quokka phishing") == []


def test_edited_note_is_reindexed(ix, tmp_path):
    p = tmp_path / "vault/A/F2.md"
    p.write_text(p.read_text(encoding="utf-8").replace("Kotak suspended", "Kotak halted"), encoding="utf-8")
    import os, time
    os.utime(p, (time.time() + 5, time.time() + 5))
    assert "A/F2.md" in paths(ix.search("Kotak halted net banking"))


def test_hidden_folders_are_ignored(ix, tmp_path):
    v = tmp_path / "vault"
    finding(v, ".obsidian/F0.md", "Banks", "2026-12-13", "Hidden", "Walrus secret config note.")
    assert ix.search("walrus secret") == []


def test_facets(ix):
    f = ix.facets()
    assert f["categories"]["Banks"] == 2 and list(f["editions"]) == sorted(f["editions"], reverse=True)


# ---- HTTP ----------------------------------------------------------------------------------------
@pytest.fixture
def server(ix):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ix, "vault"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def get(url, origin=None):
    req = urllib.request.Request(url, headers={"Origin": origin} if origin else {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e), dict(e.headers)


def test_http_search_params_and_scope(server):
    st, body, _ = get(server + "/search?" + urllib.parse.urlencode({"q": "Kotak", "category": "Top Banks", "edition": "2026-12-16"}))
    assert st == 200 and [r["path"] for r in body["results"]] == ["B/F3.md"] and body["vault"] == "vault"


@pytest.mark.parametrize("limit", ["0", "-5", "abc", "99999", ""])
def test_http_bad_limits_are_safe(server, limit):
    st, body, _ = get(server + "/search?q=Kotak&limit=" + limit)
    assert st == 200 and 1 <= len(body["results"]) <= 100


def test_http_missing_or_blank_q(server):
    assert get(server + "/search")[1]["results"] == []
    assert get(server + "/search?q=")[1]["results"] == []
    assert get(server + "/search?q=%20%20")[1]["results"] == []


def test_http_unicode_and_percent_encoding(server):
    st, body, _ = get(server + "/search?q=" + urllib.parse.quote("Kotak 銀行 %"))
    assert st == 200


def test_http_health_refresh_and_404(server):
    st, body, _ = get(server + "/health")
    assert st == 200 and body["ok"] and body["notes"] == 6 and "Banks" in body["categories"]
    assert get(server + "/refresh")[1]["notes"] == 6
    assert get(server + "/nope")[0] == 404


def test_http_origin_rules(server):
    assert get(server + "/search?q=Kotak", origin="null")[0] == 200
    assert get(server + "/search?q=Kotak", origin="http://localhost:3000")[0] == 200
    assert get(server + "/search?q=Kotak", origin="https://evil.example")[0] == 403
    assert get(server + "/search?q=Kotak", origin="http://127.0.0.1.evil.example")[0] == 403
    st, _, h = get(server + "/search?q=Kotak", origin="null")
    assert h.get("Access-Control-Allow-Origin") == "null"


def test_http_options_preflight(server):
    req = urllib.request.Request(server + "/search", method="OPTIONS", headers={"Origin": "null"})
    with urllib.request.urlopen(req) as r:
        assert r.status == 204 and r.headers["Access-Control-Allow-Private-Network"] == "true"
    bad = urllib.request.Request(server + "/search", method="OPTIONS", headers={"Origin": "https://evil.example"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(bad)
    assert e.value.code == 403


# ---- query understanding + suggestion chips ------------------------------------------------------
from clari5.vaultsearch import understand  # noqa: E402

FAC = {"categories": {"Banks": 1, "Regulatory": 1, "Journals": 1, "Fraud Trends": 1},
       "editions": {"2026-12-16": 1, "2026-12-14": 1, "2026-12-13": 1}}


def test_understand_reads_category_and_latest_edition():
    u = understand("show me Kotak outage news from the latest edition under Banks", FAC)
    assert (u["query"], u["category"], u["edition"]) == ("Kotak outage news", "Banks", "2026-12-16")


def test_understand_top_alias_previous_and_dates():
    assert understand("mule rules in top journals", FAC)["category"] == "Journals"
    assert understand("kyc in the previous edition", FAC)["edition"] == "2026-12-14"
    assert understand("mule accounts in 2026-12-13", FAC)["edition"] == "2026-12-13"
    assert understand("mule accounts in 2031-01-01", FAC)["edition"] == ""


def test_understand_does_not_filter_on_words_that_are_just_topics():
    u = understand("kotak bank outage??", FAC)
    assert u["category"] == "" and u["edition"] == "" and u["applied"] == []


def test_understand_name_pages_and_empty_leftover():
    assert understand("Kotak name pages", FAC)["type"] == "clari5-name"
    assert understand("under Banks", FAC)["query"]  # never ends up with an empty query


def test_http_understands_and_gives_chips(server):
    q = urllib.parse.quote("Kotak outage in Banks from the latest edition")
    st, body, _ = get(server + "/search?q=" + q)
    assert st == 200 and body["understood"]["category"] == "Banks" and body["understood"]["edition"] == "2026-12-16"
    assert all(r["category"] == "Banks" and r["edition"] == "2026-12-16" for r in body["results"])
    st, body, _ = get(server + "/search?q=Kotak")
    labels = [c["label"] for c in body["chips"]]
    assert "Only Banks" in labels and all(c["count"] > 0 for c in body["chips"])


def test_http_explicit_filter_beats_understood_and_smart_off(server):
    q = urllib.parse.quote("Kotak under Banks")
    _, body, _ = get(server + "/search?q=" + q + "&category=Journals")
    assert body["understood"]["category"] == "Journals"
    _, body, _ = get(server + "/search?q=" + q + "&smart=0")
    assert body["understood"]["applied"] == [] and body["understood"]["query"] == "Kotak under Banks"
