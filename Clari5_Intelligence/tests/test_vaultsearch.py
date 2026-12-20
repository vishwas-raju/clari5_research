"""Vault search: indexing, filters, incremental refresh, origin check (no model download)."""

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import numpy as np

from clari5.vaultsearch import VaultIndex, make_handler

CONCEPTS = [("freeze", "hold", "suspend"), ("mule", "money-mover"), ("vietnam", "saigon")]


def fake_embed(texts):
    """Tiny concept embedder: synonyms share a dimension, so 'hold' matches 'freeze' with no shared word."""
    out = np.zeros((len(texts), len(CONCEPTS)), dtype=np.float32)
    for i, t in enumerate(texts):
        for j, words in enumerate(CONCEPTS):
            out[i, j] = sum(t.lower().count(w) for w in words)
    return out


def note(vault, rel, category, edition, title, body):
    p = vault / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\ntype: clari5-finding\nedition: '{edition}'\ncategory: {category}\nname: X\ntags:\n- clari5/finding\n---\n\n"
                 f"# {title}\n\n{body}\n", encoding="utf-8")


def make(tmp_path):
    v = tmp_path / "vault"
    note(v, "A/F1.md", "Regulatory", "2026-12-13", "Banks may hold mule accounts", "The central bank lets lenders hold suspect accounts.")
    note(v, "A/F2.md", "Top Banks", "2026-12-13", "Vietnam AI rules", "A draft circular covers AI vendors in Saigon.")
    note(v, "B/F3.md", "Regulatory", "2026-12-20", "Cash caps", "Business cash payments are capped.")
    return v, VaultIndex(v, tmp_path / "idx", fake_embed, None)


def test_plain_language_finds_note_without_shared_words(tmp_path):
    v, ix = make(tmp_path)
    res = ix.search("freeze money-mover accounts")
    assert res[0]["path"] == "A/F1.md" and ix.semantic


def test_filters(tmp_path):
    v, ix = make(tmp_path)
    assert {r["category"] for r in ix.search("cash accounts banks", category="Regulatory")} == {"Regulatory"}
    assert [r["path"] for r in ix.search("cash caps payments", edition="2026-12-20")] == ["B/F3.md"]
    assert ix.facets()["categories"]["Regulatory"] == 2


def test_new_and_deleted_notes_picked_up_and_only_new_embedded(tmp_path):
    v, ix = make(tmp_path)
    assert ix.refresh()["embedded"] == 3
    assert ix.refresh()["embedded"] == 0  # nothing changed since
    note(v, "B/F4.md", "Fraud Trends", "2026-12-20", "Scam wave", "Social engineering scams rise.")
    info = ix.refresh()
    assert info["notes"] == 4 and info["embedded"] == 1
    (v / "B/F3.md").unlink()
    assert ix.refresh()["removed"] == 1
    # cache survives a restart and nothing is re-embedded
    again = VaultIndex(v, tmp_path / "idx", fake_embed, None)
    assert again.refresh()["embedded"] == 0


def test_each_card_in_an_edition_note_is_its_own_result(tmp_path):
    v, ix = make(tmp_path)
    (v / "E").mkdir()
    (v / "E/2026-12-20.md").write_text(
        "---\ntype: clari5-edition\nedition: '2026-12-20'\n---\n\n# Clari5 Weekly Intelligence 2026-12-20\n\n## Cards (2)\n\n"
        "### Insider fraud cases at Indian banks surface\n\n*Fraud Trends | India | confidence Medium*\n\n"
        "- An employee used other officials' passwords to move customer funds.\n\n"
        "### Cash caps for business\n\n*Regulatory | India | confidence High*\n\n- Business cash payments are capped.\n\n"
        "## Findings (0)\n\n| # | Category |\n", encoding="utf-8")
    res = ix.search("Insider fraud cases at Indian banks", edition="2026-12-20")
    assert res[0]["type"] == "clari5-card" and res[0]["title"] == "Insider fraud cases at Indian banks surface"
    assert res[0]["category"] == "Fraud Trends" and res[0]["path"] == "E/2026-12-20.md"  # opens the real note
    assert [r["title"] for r in ix.search("cash", kind="clari5-card")] == ["Cash caps for business"]
    assert ix.refresh()["embedded"] == 0  # Cards are cached like notes


def test_question_filler_is_not_searched():
    from clari5.vaultsearch import understand
    assert understand("are there any updates on Insider fraud cases at Indian banks", {})["query"] == "Insider fraud cases at Indian banks"


def test_keyword_only_without_embedder(tmp_path):
    v = tmp_path / "vault"
    note(v, "F1.md", "Regulatory", "2026-12-13", "Mule rules", "Mule accounts held.")
    ix = VaultIndex(v, tmp_path / "idx", None, None)
    assert not ix.refresh()["semantic"] and ix.search("mule")[0]["path"] == "F1.md"


def test_http_search_and_origin_check(tmp_path):
    v, ix = make(tmp_path)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ix, "vault"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        with urllib.request.urlopen(base + "/search?q=freeze+accounts") as r:
            body = json.load(r)
        assert body["vault"] == "vault" and body["results"][0]["path"] == "A/F1.md"
        bad = urllib.request.Request(base + "/search?q=x", headers={"Origin": "https://evil.example"})
        try:
            urllib.request.urlopen(bad)
            raise AssertionError("expected 403")
        except urllib.error.HTTPError as e:
            assert e.code == 403
        ok = urllib.request.Request(base + "/health", headers={"Origin": "null"})
        assert json.load(urllib.request.urlopen(ok))["notes"] == 3
    finally:
        srv.shutdown()
        srv.server_close()


def test_exact_wording_beats_loose_topic_match(tmp_path):
    v, ix = make(tmp_path)
    note(v, "B/F5.md", "Regulatory", "2026-12-20", "Other hold rule",
         "Lenders may hold accounts of suspected mule operators for ten days, then must report it to police.")
    ix = VaultIndex(v, tmp_path / "idx2", fake_embed, None)
    res = ix.search("Lenders may hold accounts of suspected mule operators for ten days")
    assert res[0]["path"] == "B/F5.md"


def test_long_note_is_found_by_text_past_the_old_cutoff(tmp_path):
    v = tmp_path / "vault"
    filler = " ".join(f"Sentence number {i} about something dull." for i in range(200))
    note(v, "L.md", "Regulatory", "2026-12-13", "Long note", filler + " Zebra crossings reopen on Tuesday.")
    note(v, "S.md", "Regulatory", "2026-12-13", "Short note", "Nothing relevant here.")
    ix = VaultIndex(v, tmp_path / "idx", fake_embed, None)
    top = ix.search("zebra crossings reopen")[0]
    assert top["path"] == "L.md" and "Zebra" in top["snippet"]


def test_reranker_reorders_top_results(tmp_path):
    v, _ = make(tmp_path)
    calls = []

    def rerank(q, passages):
        calls.append(len(passages))
        return [5.0 if "restored" in p else -5.0 for p in passages]

    note(v, "B/F8.md", "Banks", "2026-12-16", "Kotak outage", "Kotak suspended net banking after a cloud incident.")
    note(v, "B/F9.md", "Banks", "2026-12-16", "Kotak recovery", "Kotak restored net banking on Monday.")
    ix = VaultIndex(v, tmp_path / "idxr", fake_embed, rerank)
    assert ix.search("Kotak net banking")[0]["path"] == "B/F9.md" and calls


def test_menu_label_top_banks_matches_note_category_banks(tmp_path):
    v, ix = make(tmp_path)
    note(v, "A/F9.md", "Banks", "2026-12-13", "Kotak shuts channels", "Kotak suspended net banking after suspicious cloud activity.")
    res = VaultIndex(v, tmp_path / "idxk", fake_embed, None).search("suspicious cloud activity", category="Top Banks")
    assert res[0]["path"] == "A/F9.md" and all(r["category"] in ("Banks", "Top Banks") for r in res)
