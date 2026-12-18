"""Slide deck from approved Cards only (product spec §8, D11).

Six slides: Title, 5 actions, Changes, Regulation, Competitors, Coverage. Each Card line links to
its source; paid sources keep "Paid source: for internal purpose only". Store items are never used.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from clari5.render import build_data, edition_dir

NAVY = RGBColor(0x13, 0x24, 0x3F)
GREY = RGBColor(0x5D, 0x66, 0x78)
RED = RGBColor(0xB4, 0x23, 0x18)
MAX_LINES = 8


class DeckError(Exception):
    pass


def _slide(prs, title: str):
    s = prs.slides.add_slide(prs.slide_layouts[5])  # title only
    s.shapes.title.text = title
    s.shapes.title.text_frame.paragraphs[0].font.size = Pt(28)
    s.shapes.title.text_frame.paragraphs[0].font.color.rgb = NAVY
    box = s.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(12.1), Inches(5.6))
    tf = box.text_frame
    tf.word_wrap = True
    return s, tf


def _line(tf, first: bool, text: str, url: str | None = None, link_text: str = "source", note: str = "",
          note_red: bool = False, size: int = 15):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.space_after = Pt(6)
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    if url and url.startswith("https://"):
        r2 = p.add_run()
        r2.text = f"  {link_text}"
        r2.font.size = Pt(size - 3)
        r2.hyperlink.address = url
    if note:
        r3 = p.add_run()
        r3.text = f"  [{note}]"
        r3.font.size = Pt(size - 4)
        r3.font.color.rgb = RED if note_red else GREY
    return p


def _card_line(tf, first: bool, c: dict, extra: str = "") -> None:
    ev = c["evidence"][0] if c["evidence"] else {}
    notes = [l for l in c["labels"] if l.startswith("Paid source")]
    other = [l for l in c["labels"] if l in ("Draft", "Final", "Vendor claim", "Analyst view", "Preview only")]
    text = c["title"] + (f" — {extra}" if extra else "")
    _line(tf, first, text, ev.get("url"), ev.get("name") or "source",
          "; ".join(notes + other), note_red=bool(notes))


def _empty(tf, text: str) -> None:
    _line(tf, True, text, size=14)


def build_deck(svc, run_key: str, path: Path | None = None) -> Path:
    ed = svc.store.get_edition(run_key)
    if not ed or ed["state"] not in ("Approved", "Published"):
        raise DeckError("a deck is made only from an Approved or Published edition")
    data = build_data(svc, run_key)
    cards = data["cards"]  # checked Cards only; Store items are not in this list
    e = data["edition"]
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    # 1. Title
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Clari5 Weekly Intelligence"
    s.placeholders[1].text = (f"Edition {run_key} (window {e['window_start']} to {e['window_end']}), version {e['version']}\n"
                              f"Approved by {e['approved_by'] or '-'}. Internal use only. Not legal advice.")
    if e["banner"]:
        s.placeholders[1].text += "\n" + " ".join(e["banner"])

    # 2. Five actions
    _, tf = _slide(prs, "Top 5 actions")
    acts = data["brief"]["actions"][:5]
    if not acts:
        _empty(tf, "No actions this week.")
    for i, a in enumerate(acts):
        c = next(x for x in cards if x["id"] == a["card_id"])
        who = ", ".join(x for x in (a["team"], a["owner"], f"due {a['due']}" if a["due"] else "") if x)
        _line(tf, i == 0, f"{a['text']} ({who})", (c["evidence"][0]["url"] if c["evidence"] else None),
              c["title"], "proposal" if a["status"] == "proposed" else "")

    # 3. Changes since last week
    _, tf = _slide(prs, "What changed since last week")
    changed = [c for c in cards if c["changed_since_last"]][:MAX_LINES]
    if not changed:
        _empty(tf, "Nothing changed since last week.")
    for i, c in enumerate(changed):
        _card_line(tf, i == 0, c, c["category_label"])

    # 4. Regulation
    _, tf = _slide(prs, "Regulation and deadlines")
    regs = [c for c in cards if c["category"] == "regulatory"][:MAX_LINES]
    if not regs:
        _empty(tf, "No new items.")
    for i, c in enumerate(regs):
        comp = c["compliance"] or {}
        extra = ", ".join(x for x in (c["status_label"], f"by {comp['by_when']}" if comp.get("by_when") else "",
                                      comp.get("module") or c["module"]) if x)
        _card_line(tf, i == 0, c, extra)

    # 5. Competitors
    _, tf = _slide(prs, "Competitors and emerging players")
    comps = [c for c in cards if c["category"] in ("top_competitors", "emerging_players", "product_innovation")][:MAX_LINES]
    if not comps:
        _empty(tf, "No new items.")
    for i, c in enumerate(comps):
        _card_line(tf, i == 0, c, f"Clari5 fit: {c['competitor_fit']}" if c["competitor_fit"] else "")

    # 6. Coverage
    _, tf = _slide(prs, "Coverage")
    counts: dict[str, int] = {}
    for c in data["coverage"]:
        counts[c["word"]] = counts.get(c["word"], 0) + 1
    _line(tf, True, " · ".join(f"{w}: {n}" for w, n in counts.items()) or "No coverage recorded.")
    for c in [c for c in data["coverage"] if c["coverage"] in ("failed", "not_checked", "not_searched")][:MAX_LINES - 1]:
        _line(tf, False, f"{c['name']}: {c['word']} ({c['result_code']})", size=13)

    out = path or edition_dir(svc.settings, run_key) / f"clari5-weekly-{run_key}-v{e['version']}.pptx"
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    return out
