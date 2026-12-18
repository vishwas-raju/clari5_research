import pytest
from pptx import Presentation

from clari5.deck import DeckError, build_deck
from clari5.review import approve, publish
from clari5.vault import write_vault

from runctl.harness import card_call, run_week, supported

RK = "2026-12-20"
SCRIPT = {
    "writer": [
        card_call("RBI sets mule account rules", ["RBI issued final directions on mule accounts [F1]."], ["F1"],
                  status_label="Final", actions=[{"text": "Map the rule to fraud alerts", "team": "Product"}]),
        card_call("MAS consults on scam liability", ["MAS issued a consultation paper on shared responsibility for scams [F2]."],
                  ["F2"], status_label="Draft"),
    ],
    "checker-1-0": [supported("C20261220-1"), supported("C20261220-2")],
}


@pytest.fixture
def svc(tmp_path):
    s = run_week(tmp_path, SCRIPT)
    s.store.update_finding("F2", paid=True)
    s.store.update_card("C20261220-2", labels=["Draft", "Paid source: for internal purpose only"])
    return s


def deck_text(path):
    prs = Presentation(path)
    texts, links = [], []
    for slide in prs.slides:
        for sh in slide.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        texts.append(r.text)
                        if r.hyperlink.address:
                            links.append(r.hyperlink.address)
    return prs, " ".join(texts), links


def test_deck_only_after_approval(svc):
    with pytest.raises(DeckError):
        build_deck(svc, RK)


def test_publish_makes_deck_with_six_slides_links_and_paid_label(svc):
    approve(svc, RK, "Neeta Kini")
    out = publish(svc, RK)
    prs, text, links = deck_text(out["paths"]["deck"])
    assert len(prs.slides) == 6
    titles = [s.shapes.title.text for s in prs.slides]
    assert titles[1:] == ["Top 5 actions", "What changed since last week", "Regulation and deadlines",
                          "Competitors and emerging players", "Coverage"]
    assert "https://www.rbi.org.in/p/1" in links and "https://www.mas.gov.sg/news/1" in links
    assert "Paid source: for internal purpose only" in text
    assert "Map the rule to fraud alerts" in text


def test_store_items_not_in_deck(svc):
    # F3 (SBI) reached the writer but is on no Card: it must not appear
    assert svc.store.get_finding("F3")["state"] == "to_writer"
    approve(svc, RK, "Neeta Kini")
    _, text, links = deck_text(build_deck(svc, RK))
    assert "SBI" not in text and "fraud shield" not in text
    assert "https://sbi.bank.in/news/1" not in links


def test_vault_notes_link_and_are_overwritten(svc):
    approve(svc, RK, "Neeta Kini")
    publish(svc, RK)
    root = svc.settings.vault_dir / "Clari5 Weekly"
    ed = (root / "Editions" / f"{RK}.md").read_text(encoding="utf-8")
    assert "[[RBI]]" in ed and "[[MAS]]" in ed and "https://www.rbi.org.in/p/1" in ed
    assert "published 2026-12-" in ed or "event 2026-12-15" in ed
    rbi = (root / "Names" / "RBI.md").read_text(encoding="utf-8")
    assert f"[[{RK}]]" in rbi and "RBI sets mule account rules" in rbi
    (root / "Names" / "RBI.md").write_text("hand edit", encoding="utf-8")
    write_vault(svc, RK)
    assert "hand edit" not in (root / "Names" / "RBI.md").read_text(encoding="utf-8")


def test_vault_has_every_finding_once_and_no_stale_notes(svc):
    root = svc.settings.vault_dir / "Clari5 Weekly"
    store = svc.store
    keep = store.all("SELECT id FROM findings WHERE state != 'duplicate' AND source_removed = 0")
    # the draft run already exported the vault
    notes = {p.stem for p in (root / "Findings").rglob("*.md")}
    assert notes == {f["id"] for f in keep}
    first = keep[0]["id"]
    note = next((root / "Findings").rglob(f"{first}.md")).read_text(encoding="utf-8")
    assert "## Quotes" in note and f"[[{RK}]]" in note and "## Source" in note

    # a Finding that turns into a duplicate loses its note; its link moves to the original
    other = keep[1]["id"]
    url = store.get_finding(other)["url"]
    store.update_finding(other, state="duplicate", duplicate_of=first)
    store.update_finding(first, sources=[{"url": url, "finding": other}])
    write_vault(svc, RK)
    assert not list((root / "Findings").rglob(f"{other}.md"))
    note = next((root / "Findings").rglob(f"{first}.md")).read_text(encoding="utf-8")
    assert url == store.get_finding(first)["url"] or "Also reported by" in note

    # a hand-made note in the vault is never deleted
    mine = root / "Names" / "my notes.md"
    mine.write_text("mine", encoding="utf-8")
    write_vault(svc, RK)
    assert mine.read_text(encoding="utf-8") == "mine"
    ed = (root / "Editions" / f"{RK}.md").read_text(encoding="utf-8")
    assert f"## Findings ({len(keep) - 1})" in ed and "## Coverage" in ed
    assert (root / "Clari5 Weekly.md").exists()


def _edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_two_way_sync_keeps_my_notes_and_labels(svc):
    from clari5.vault import export_vault, sync

    root = svc.settings.vault_dir / "Clari5 Weekly"
    store = svc.store
    fid = store.all("SELECT id FROM findings WHERE state != 'duplicate' ORDER BY seq")[0]["id"]
    note = next((root / "Findings").rglob(f"{fid}.md"))
    _edit(note, "relevant: ''", "relevant: yes")
    _edit(note, "my_tags: []", "my_tags:\n- pitch\n- '#apac'")
    _edit(note, "follow_up: ''", "follow_up: 2027-01-10")
    _edit(note, "## My notes\n", "## My notes\n")
    note.write_text(note.read_text(encoding="utf-8") + "Ask sales about this.\n", encoding="utf-8")
    _edit(note, "## Quotes", "## Quotes\n\nI changed a generated line")
    ed = root / "Editions" / f"{RK}.md"
    ed.write_text(ed.read_text(encoding="utf-8") + "Good week.\n", encoding="utf-8")

    assert sync(svc)["finding"] == 1
    row = store.one("SELECT * FROM vault_notes WHERE kind = 'finding' AND key = ?", [fid])
    assert (row["relevant"], row["my_tags"], row["follow_up"], row["notes"]) == \
        ("yes", ["pitch", "apac"], "2027-01-10", "Ask sales about this.")
    assert sync(svc)["finding"] == 0  # nothing new: no churn

    export_vault(svc)
    text = note.read_text(encoding="utf-8")
    assert "relevant: 'yes'" in text and "- pitch" in text and "follow_up: '2027-01-10'" in text
    assert text.rstrip().endswith("Ask sales about this.")
    assert "I changed a generated line" not in text  # generated part is rewritten
    assert ed.read_text(encoding="utf-8").rstrip().endswith("Good week.")
    name = store.get_finding(fid)["name"]
    assert "relevant: yes" in (root / "Names" / f"{name}.md").read_text(encoding="utf-8")

    # deleting a note does not lose what was written: the next export brings it back
    note.unlink()
    export_vault(svc)
    assert next((root / "Findings").rglob(f"{fid}.md")).read_text(encoding="utf-8").rstrip().endswith("Ask sales about this.")

    # clearing the field clears it in the Store
    note = next((root / "Findings").rglob(f"{fid}.md"))
    note.write_text(note.read_text(encoding="utf-8").replace("Ask sales about this.", ""), encoding="utf-8")
    _edit(note, "relevant: 'yes'", "relevant: ''")
    _edit(note, "- pitch\n- apac", "")
    _edit(note, "follow_up: '2027-01-10'", "follow_up: ''")
    _edit(note, "my_tags:\n", "my_tags: []\n")
    sync(svc)
    assert store.one("SELECT * FROM vault_notes WHERE kind = 'finding' AND key = ?", [fid]) is None


def test_notes_on_a_finding_that_becomes_a_duplicate_move_to_the_original(svc):
    from clari5.vault import export_vault

    root = svc.settings.vault_dir / "Clari5 Weekly"
    store = svc.store
    a, b = [r["id"] for r in store.all("SELECT id FROM findings WHERE state != 'duplicate' ORDER BY seq")[:2]]
    nb = next((root / "Findings").rglob(f"{b}.md"))
    nb.write_text(nb.read_text(encoding="utf-8") + "Note on the copy.\n", encoding="utf-8")
    export_vault(svc)  # saved in the Store
    store.update_finding(b, state="duplicate", duplicate_of=a)
    export_vault(svc)
    assert not list((root / "Findings").rglob(f"{b}.md"))
    text = next((root / "Findings").rglob(f"{a}.md")).read_text(encoding="utf-8")
    assert f"(from {b}, now a duplicate)" in text and "Note on the copy." in text
