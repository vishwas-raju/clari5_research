"""Edition files: the JSON data file and the single offline HTML Report (architecture spec §8, D10).

The data file is the one source for the HTML Report, the deck and the vault notes. Only Cards in
state ``checked`` appear as Cards; everything else is listed (removed, flagged, Store index).
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from clari5 import PROJECT_DIR
from clari5.gates.cards import CITE_RE, VALUE_RE
from clari5.headlines import build as build_headlines

TEMPLATES = PROJECT_DIR / "templates"
DATA_VERSION = 1

COVERAGE_WORDS = {
    "found": ("Found", "green"),
    "nothing_new": ("Nothing new", "grey"),
    "no_change": ("Nothing new", "grey"),
    "failed": ("Failed", "red"),
    "not_checked": ("Not checked", "amber"),
    "partial": ("Partial", "blue"),
    "not_searched": ("Not searched", "purple"),
}

# which register kinds feed each category, for "No new items" + coverage
CATEGORY_KINDS = {
    "top_journals": ["journal"], "top_analysts": ["analyst"], "top_banks": ["bank"],
    "top_competitors": ["competitor"], "emerging_players": ["emerging"], "regulatory": ["regulator"],
    "beyond_banking": ["beyond_banking"], "fraud_trends": ["security"], "product_innovation": ["competitor"],
    "new_ideas": [],
}

STATE_WORDS = {"to_writer": "Passed to writer", "store_only": "Store only", "on_card": "On a Card",
               "duplicate": "Duplicate", "promoted": "Promoted"}


def tidy(text: str) -> str:
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def edition_dir(settings, run_key: str, archived: bool = False) -> Path:
    return settings.editions_dir / ("archive" if archived else "active") / run_key


def _sentence_fids(text: str) -> list[str]:
    ids = CITE_RE.findall(text) + [m.group(1) for m in VALUE_RE.finditer(text)]
    return list(dict.fromkeys(ids))


TAXONOMY = PROJECT_DIR / "config" / "taxonomy.yaml"


def load_taxonomy(path: Path = TAXONOMY) -> dict[str, dict[str, re.Pattern]]:
    """``{"segments": {label: regex}, "topics": {label: regex}}`` from config/taxonomy.yaml (whole words)."""
    import yaml

    if not Path(path).exists():
        return {"segments": {}, "topics": {}}
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    out = {}
    for kind in ("segments", "topics"):
        out[kind] = {label: re.compile(r"(?<![\w-])(" + "|".join(re.escape(w) for w in words) + r")(?![\w-])",
                                       re.I if not all(w.isupper() and len(w) <= 3 for w in words) else 0)
                     for label, words in (raw.get(kind) or {}).items() if words}
    return out


def classify(text: str, taxonomy: dict) -> dict[str, list[str]]:
    """Segments and topics whose words appear in ``text``. Short all-capital words (AI, ED) match only in capitals."""
    res = {}
    for kind, labels in taxonomy.items():
        hits = []
        for label, rx in labels.items():
            for m in rx.finditer(text):
                w = m.group(0)
                if len(w) <= 3 and w.upper() == w.upper() and not w.isupper() and w.upper() in {"AI", "ED", "API"}:
                    continue  # "ai", "ed" inside ordinary words or lower-case text: not the acronym
                hits.append(label)
                break
        res[kind] = hits
    return res


def _evidence(store, fid: str) -> dict | None:
    f = store.get_finding(fid)
    if not f:
        return None
    return {
        "finding_id": f["id"], "name": f["name"], "quotes": [q["text"] for q in f["quotes"]],
        "pages": [q.get("page") for q in f["quotes"]], "url": f["url"], "published_date": f["published_date"],
        "event_date": f["event_date"], "date_uncertain": f["date_uncertain"], "paid": f["paid"],
        "preview_only": f["preview_only"], "snapshot": f["snapshot_hash"], "status": f["status"],
        "source_removed": f["source_removed"], "other_sources": f["sources"],
    }


def fill_refs(text: str, number_texts: "callable") -> str:
    """Fill ``{{value:F:i}}`` references with the Finding's number text. Everything else is left as it is
    (``[F..]`` citations stay in the data file; the page hides them).

    ``number_texts(fid)`` returns the Finding's number texts (or None). A reference that cannot be filled
    is left unchanged; the page shows it as ``[value]``, never raw.
    """
    if not isinstance(text, str) or "{{" not in text:
        return text

    def repl(m: re.Match) -> str:
        texts = number_texts(m.group(1)) or []
        idx = int(m.group(2))
        return texts[idx] if idx < len(texts) else m.group(0)

    return VALUE_RE.sub(repl, text)


def _store_numbers(store):
    def get(fid: str):
        f = store.get_finding(fid)
        return (f or {}).get("number_texts") or []
    return get


def fill_compliance(compliance: dict | None, number_texts) -> dict:
    """Compliance notes are written by the writer with value references like sentences; fill them the same way."""
    out = dict(compliance or {})
    for k in ("change", "by_when", "status", "module"):
        if isinstance(out.get(k), str):
            out[k] = fill_refs(out[k], number_texts)
    return out


def _card_data(svc, card: dict, actions: list[dict]) -> dict:
    store, rules = svc.store, svc.rules
    sentences = []
    filled = card.get("filled") or []
    for i, s in enumerate(card["sentences"]):
        if s.get("removed"):
            continue
        text = filled[i] if i < len(filled) and filled[i] else CITE_RE.sub("", s["text"])
        sentences.append({"index": i, "kind": s.get("kind", "what"), "text": tidy(text),
                          "finding_ids": _sentence_fids(s["text"])})
    evidence = [e for e in (_evidence(store, fid) for fid in card["finding_ids"]) if e]
    deadline = None
    for fid in card["finding_ids"]:
        f = store.get_finding(fid)
        if f and f["deadline"]:
            deadline = min(deadline, f["deadline"]) if deadline else f["deadline"]
    return {
        "id": card["id"], "position": card["position"], "category": card["category"],
        "category_label": rules.category_label(card["category"]), "title": tidy(card["title"]),
        "what_happened": [s for s in sentences if s["kind"] == "what"],
        "why_it_matters": [s for s in sentences if s["kind"] == "why"],
        "regulatory": [s for s in sentences if s["kind"] == "regulatory"],
        "labels": card["labels"], "status_label": card["status_label"], "regions": card["regions"],
        "accounts": card["accounts"], "vertical": card["vertical"] or "", "tag": card["tag"],
        "confidence": card["confidence"], "tile_type": card["tile_type"], "competitor_fit": card["competitor_fit"],
        "module": card["module"], "compliance": fill_compliance(card["compliance"], _store_numbers(store)), "deadline": deadline,
        "changed_since_last": card["changed_since_last"], "created_by": card["created_by"],
        "evidence": evidence,
        "dates": sorted({e["event_date"] or e["published_date"] for e in evidence if e["event_date"] or e["published_date"]}),
        "actions": [{"id": a["id"], "text": a["text"], "team": a["team"], "owner": a["owner"], "due": a["due"],
                     "priority": a["priority"], "status": a["status"],
                     "label": rules.labels.proposal if a["status"] == "proposed" else a["status"]}
                    for a in actions if a["card_id"] == card["id"]],
    }


def _tag_cards(cards: list[dict]) -> None:
    tax = load_taxonomy()
    for c in cards:
        text = " ".join([c["title"], *(s["text"] for s in c["what_happened"] + c["why_it_matters"] + c["regulatory"]),
                         *(e["name"] for e in c["evidence"]), *(q for e in c["evidence"] for q in e["quotes"])])
        got = classify(text, tax)
        c["segments"], c["topics"] = got.get("segments", []), got.get("topics", [])
        if not c["vertical"]:
            c["vertical"] = c["segments"][0] if c["segments"] else ""


def _counted(cards: list[dict], key: str) -> list[dict]:
    from collections import Counter

    n = Counter(v for c in cards for v in c[key])
    return [{"value": v, "count": k} for v, k in sorted(n.items(), key=lambda x: (-x[1], x[0]))]


def build_data(svc, run_key: str) -> dict:
    store, rules = svc.store, svc.rules
    run = store.get_run(run_key) or {}
    edition = store.get_edition(run_key) or {"state": "Draft", "version": 1, "banner": [], "reissue_note": "",
                                             "approved_by": None, "approved_at": None, "published_at": None,
                                             "archived": False}
    notes = run.get("notes") or {}
    actions = store.actions(run_key)
    cards = [_card_data(svc, c, actions) for c in store.cards(run_key) if c["state"] == "checked"]
    cards.sort(key=lambda c: c["position"])
    _tag_cards(cards)

    names = {e.id: e for e in svc.register.entries}
    coverage = []
    for c in sorted(store.coverage(run_key), key=lambda c: (names[c["name_id"]].pass_ if c["name_id"] in names else "Z",
                                                            c["name_id"])):
        e = names.get(c["name_id"])
        word, colour = COVERAGE_WORDS.get(c["coverage"], (c["coverage"], "grey"))
        coverage.append({"name_id": c["name_id"], "name": e.name if e else c["name_id"],
                         "group": e.group if e else "lead", "kind": e.kind if e else "lead",
                         "regions": e.regions if e else [], "coverage": c["coverage"], "word": word, "colour": colour,
                         "result_code": c["result_code"], "pages_tried": c["pages_tried"], "pages_read": c["pages_read"],
                         "queries": c["queries"], "detail": c["detail"]})

    menu = [{"id": v.id, "label": v.label, "type": "view"} for v in rules.views]
    for cat in rules.categories:
        in_cat = [c["id"] for c in cards if c["category"] == cat.id]
        kinds = CATEGORY_KINDS.get(cat.id, [])
        cov = [{"name": c["name"], "word": c["word"], "colour": c["colour"]} for c in coverage if c["kind"] in kinds]
        menu.append({"id": cat.id, "label": cat.label, "type": "category", "cards": in_cat,
                     "empty_text": "" if in_cat else "No new items", "coverage": cov})

    tiles = [{"card_id": c["id"], "type": c["tile_type"], "title": c["title"],
              "text": (c["what_happened"] or [{"text": ""}])[0]["text"]} for c in cards if c["tile_type"]]
    tiles = tiles[:6]

    rk = date.fromisoformat(run_key)
    all_actions = [{**a, "card_id": c["id"], "card_title": c["title"]} for c in cards for a in c["actions"]]
    all_actions.sort(key=lambda a: (a["status"] != "accepted", a["priority"], a["card_id"]))
    deadlines = []
    for c in cards:
        d = c["deadline"] or (c["compliance"] or {}).get("by_when_date")
        if d and d >= run_key:
            deadlines.append({"card_id": c["id"], "rule": c["title"], "status": c["status_label"] or "Not stated",
                              "deadline": d, "days_left": (date.fromisoformat(d) - rk).days})
    deadlines.sort(key=lambda x: x["deadline"])
    # the table shows one row per Card (actions on a Card merge), so the cap of 5 counts Cards, not actions
    top_cards = []
    for a in all_actions:
        if a["card_id"] not in top_cards:
            top_cards.append(a["card_id"])
    top_cards = set(top_cards[:5])
    brief = {"actions": [a for a in all_actions if a["card_id"] in top_cards], "deadlines": deadlines,
             "changed": [{"card_id": c["id"], "title": c["title"], "category_label": c["category_label"],
                          "note": "added by reviewer" if c["created_by"] in ("promoted", "reviewer_link") else ""}
                         for c in cards if c["changed_since_last"] or c["created_by"] in ("promoted", "reviewer_link")]}

    on_card = {fid for c in cards for fid in [e["finding_id"] for e in c["evidence"]]}
    findings = store.findings(run_key)
    store_index = [{"finding_id": f["id"], "title": f["title"] or f["claim"][:120], "name": f["name"],
                    "date": f["event_date"] or f["published_date"] or "", "state": STATE_WORDS.get(f["state"], f["state"]),
                    "url": f["url"], "category": f["category"], "regions": f["regions"],
                    "label": rules.labels.not_reviewed}
                   for f in findings if f["id"] not in on_card and f["state"] != "duplicate"]
    flagged = [{"finding_id": f["id"], "name": f["name"], "url": f["url"], "claim": f["claim"],
                "reason": "page text looked like an instruction"} for f in findings if f["instruction_flag"]]
    floor = svc.settings.run.research.uncertain_date_floor if getattr(svc, "settings", None) else "2026-01-01"
    too_old = {f["id"] for f in findings if f["date_uncertain"] and any(
        d and str(d) < floor for d in (f["event_date"], f["published_date"]))}
    findings = [f for f in findings if f["id"] not in too_old or f["id"] in on_card]
    store_index = [s for s in store_index if s["finding_id"] not in too_old]
    uncertain = [{"finding_id": f["id"], "name": f["name"], "url": f["url"],
                  "date_text": f["event_date_text"] or f["published_text"] or ""} for f in findings if f["date_uncertain"]]

    banner = list(edition.get("banner") or [])
    if notes.get("incomplete_regulator_batches"):
        banner.append("The run did not finish its regulator batches: "
                      + ", ".join(notes["incomplete_regulator_batches"]) + ". Some regulators were not searched.")
    if notes.get("lead_failed"):
        banner.append(f"The lead step did not run: {notes['lead_failed']}. Lead topics may be thin this week.")
    if notes.get("search_unavailable"):
        banner.append("The search API was not available. Feeds and listing pages only.")
    if notes.get("stopped_because"):
        banner.append(f"Research stopped early: {notes['stopped_because']}.")

    regions = sorted({r for c in cards for r in c["regions"]})
    return {
        "data_version": DATA_VERSION,
        "edition": {
            "run_key": run_key, "window_start": run.get("window_start"), "window_end": run.get("window_end"),
            "state": edition["state"], "version": edition["version"], "approved_by": edition.get("approved_by"),
            "approved_at": edition.get("approved_at"), "published_at": edition.get("published_at"),
            "archived": bool(edition.get("archived")), "reissue_note": edition.get("reissue_note") or "",
            "generated_at": store.now(), "incomplete": bool(notes.get("incomplete_regulator_batches")),
            "banner": banner,
        },
        "versions": {**(run.get("versions") or {}), **getattr(svc, "versions", {})},
        "menu": menu, "tiles": tiles, "brief": brief, "cards": cards, "coverage": coverage,
        "removed": [{"card_id": r["card_id"], "sentence": tidy(VALUE_RE.sub("[value]", CITE_RE.sub("", r["sentence"]))),
                     "reason": r["reason"]} for r in store.removed(run_key)],
        "removed_cards": [{"card_id": c["id"], "title": c["title"], "reason": c["removed_reason"]}
                          for c in store.cards(run_key, include_removed=True) if c["state"] == "removed"],
        "flagged": flagged, "uncertain_dates": uncertain, "store_index": store_index,
        "headlines": build_headlines(findings, [c.id for c in rules.categories]),
        "usage": run.get("usage") or {}, "leads": [{"url": l["url"], "topic": l["topic"], "confidence": l["confidence"]}
                                                   for l in store.leads(run_key)],
        "filters": {"regions": regions, "accounts": sorted({a for c in cards for a in c["accounts"]}),
                    "verticals": sorted({c["vertical"] for c in cards if c["vertical"]}), "tags": rules.tags,
                    "segments": _counted(cards, "segments"), "topics": _counted(cards, "topics"),
                    "confidences": [x for x in ("High", "Medium", "Low", "Conflict") if any(c["confidence"] == x for c in cards)],
                    "modules": sorted({c["module"] for c in cards if c["module"]})},
        "feedback_reasons": rules.feedback_reasons,
        "reviewer": svc.settings.run.people.reviewer,
        "categories": [{"id": c.id, "label": c.label} for c in rules.categories],
    }


def _env() -> Environment:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html", "j2"]))
    return env


def send_config(svc) -> dict:
    """What the Report's Send button needs: where to post a change list and the token for this data folder.

    It is rendered into the page, not into the data file, so the data file stays the record of the edition
    alone. Without it the page still works and the reviewer downloads the file as before.
    """
    try:
        from clari5.learning import send_token

        settings = svc.settings
        settings.learning_dir.mkdir(parents=True, exist_ok=True)
        return {"url": "http://127.0.0.1:8765/review", "token": send_token(settings)}
    except Exception:  # pragma: no cover - the Report must render even if the token cannot be written
        return {}


def render_html(data: dict, send: dict | None = None) -> str:
    return _env().get_template("report.html.j2").render(data=data, e=data["edition"], send=send or {})


def write_edition(svc, run_key: str, data: dict | None = None) -> dict:
    data = data or build_data(svc, run_key)
    out = edition_dir(svc.settings, run_key)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"clari5-weekly-{run_key}-v{data['edition']['version']}"
    data_path = out / f"{stem}.json"
    html_path = out / f"{stem}.html"
    data_path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    html_path.write_text(render_html(data, send_config(svc)), encoding="utf-8")
    from clari5.headlines import save

    save(svc.store, run_key, data.get("headlines", []))
    return {"html": html_path, "data": data_path, "dir": out}


def rerender_html(data_path: Path, number_texts=None, send: dict | None = None) -> Path:
    """Write the HTML Report again from an existing data file, e.g. after a template change.

    The data file stays the source; only value references left unfilled in compliance notes are
    filled (when ``number_texts`` is given) and the data file is updated to match. ``send`` is the
    ``send_config`` result; without it the page has no Send button.
    """
    data_path = Path(data_path)
    data = json.loads(data_path.read_text(encoding="utf-8"))
    if number_texts is not None:
        changed = False
        for c in data.get("cards", []):
            filled = fill_compliance(c.get("compliance"), number_texts)
            if filled != (c.get("compliance") or {}):
                c["compliance"], changed = filled, True
        if changed:
            data_path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    html_path = data_path.with_suffix(".html")
    html_path.write_text(render_html(data, send), encoding="utf-8")
    return html_path


def render_draft(svc, run_key: str) -> dict:
    """After the writing phase: create the Draft edition and write its files."""
    run = svc.store.get_run(run_key) or {}
    notes = run.get("notes") or {}
    ed = svc.store.get_edition(run_key)
    if ed is None:
        svc.store.upsert_edition(run_key, state="Draft", incomplete=bool(notes.get("incomplete_regulator_batches")))
    mark_changed_since_last(svc, run_key)
    paths = write_edition(svc, run_key)
    svc.store.log(run_key, f"draft Report written: {paths['html'].name}")
    try:  # the vault is a convenience copy: a failure here must not fail the run
        from clari5.vault import export_vault

        export_vault(svc)
    except Exception as exc:  # noqa: BLE001
        svc.store.log(run_key, f"vault export failed: {exc}", "warning")
    return paths


def mark_changed_since_last(svc, run_key: str) -> None:
    """A Card is 'changed since last week' unless an earlier edition had a Card on the same Finding or its duplicates."""
    prev_ids: set[str] = set()
    for row in svc.store.all("SELECT finding_ids FROM cards WHERE run_key < ? AND state = 'checked'", [run_key]):
        ids = row["finding_ids"]
        prev_ids.update(json.loads(ids) if isinstance(ids, str) else (ids or []))
    for c in svc.store.cards(run_key):
        related = set(c["finding_ids"])
        for fid in c["finding_ids"]:
            for d in svc.store.all("SELECT other FROM dup_log WHERE finding = ?", [fid]):
                related.add(d["other"])
        svc.store.update_card(c["id"], changed_since_last=not (related & prev_ids))
