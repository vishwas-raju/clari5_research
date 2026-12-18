"""Obsidian notes (product spec §8, D11). Read-only export: the next export overwrites these notes.

Every Finding in the Store is exported once. A duplicate Finding gets no note of its own: its link is
listed under "Also reported by" on the Finding it duplicates. Findings whose source was taken down
(``delete-source``) are left out.

<vault>/Clari5 Weekly/Clari5 Weekly.md            index: editions and names
<vault>/Clari5 Weekly/Editions/<run_key>.md      one note per edition: Cards, Findings, coverage
<vault>/Clari5 Weekly/Findings/<run_key>/<id>.md one note per Finding: claim, quotes, numbers, source, links
<vault>/Clari5 Weekly/Names/<name>.md            one note per name: all its Findings, by edition

Notes this export no longer writes (a Finding that became a duplicate, a removed source) are deleted,
so the folder never keeps a stale copy. Only files carrying the export header are ever deleted.

Two-way sync: what the user writes in a note is read back into the Store (``vault_notes``) before each
export, and written into the note again, so it survives every export:
  - the "My notes" section at the end of every Finding, name and edition note;
  - on Finding notes, the properties ``relevant`` (yes/no), ``my_tags`` and ``follow_up`` (a date).
Everything else in a note is generated and rewritten. A Finding's claim, quotes and numbers are never
changed from the vault: they must match the saved page. Notes on a Finding that became a duplicate move
to the Finding it duplicates.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import yaml

from clari5.headlines import one_line, short_label
from clari5.render import STATE_WORDS, build_data

ROOT = "Clari5 Weekly"
HEADER = "<!-- Written by clari5. Only \"My notes\" and the relevant, my_tags and follow_up properties are kept; the rest is rewritten by each export. -->"
OLD_HEADERS = ("<!-- Written by clari5. Edits here are overwritten by the next export. -->",)
MY_NOTES = "## My notes"
MY_NOTES_HINT = "<!-- Yours: write below. Kept in the Store and in this note across exports. -->"
USER_PROPS = ("relevant", "my_tags", "follow_up")


def _ours(text: str) -> bool:
    return HEADER in text or any(h in text for h in OLD_HEADERS)


# ---- reading the user's part back -----------------------------------------------------------------
def _split(text: str) -> tuple[dict, str]:
    """(frontmatter, body) of a note; an unreadable frontmatter gives {}."""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end > 0:
            try:
                props = yaml.safe_load(text[4:end]) or {}
            except yaml.YAMLError:
                props = {}
            return (props if isinstance(props, dict) else {}), text[end + 5:]
    return {}, text


def _my_notes(body: str) -> str:
    at = body.find("\n" + MY_NOTES + "\n")
    if at < 0:
        return ""
    rest = body[at + len(MY_NOTES) + 2:]
    return rest.replace(MY_NOTES_HINT, "", 1).strip()


def _relevant(v) -> str:
    if v is True or str(v).strip().lower() in ("yes", "y", "true"):
        return "yes"
    if v is False or str(v).strip().lower() in ("no", "n", "false"):
        return "no"
    return ""


def _tags(v) -> list[str]:
    if isinstance(v, str):
        v = v.split(",")
    if not isinstance(v, list):
        return []
    return list(dict.fromkeys(str(t).strip().lstrip("#") for t in v if t is not None and str(t).strip()))


def _follow_up(v) -> str:
    if isinstance(v, date):
        return v.isoformat()
    try:
        return date.fromisoformat(str(v).strip()).isoformat() if v not in (None, "") else ""
    except ValueError:
        return ""


def _user_part(kind: str, text: str) -> dict:
    props, body = _split(text)
    out = {"notes": _my_notes(body)}
    if kind == "finding":
        out.update(relevant=_relevant(props.get("relevant")), my_tags=_tags(props.get("my_tags")),
                   follow_up=_follow_up(props.get("follow_up")))
    return out


EMPTY = {"relevant": "", "my_tags": [], "follow_up": "", "notes": ""}


def _saved(store) -> dict[tuple[str, str], dict]:
    return {(r["kind"], r["key"]): r for r in store.all("SELECT * FROM vault_notes")}


def _put(store, kind: str, key: str, vals: dict) -> None:
    row = {**EMPTY, **vals}
    if row == EMPTY:
        store.x("DELETE FROM vault_notes WHERE kind = ? AND key = ?", [kind, key])
    else:
        store.insert("vault_notes", {"kind": kind, "key": key, **row, "updated_at": store.now()}, replace=True)


def sync(svc) -> dict:
    """Read what the user wrote in the vault into the Store. Returns counts of changed notes."""
    store = svc.store
    root = svc.settings.vault_dir / ROOT
    saved = _saved(store)
    changed = {"finding": 0, "name": 0, "edition": 0, "moved": 0}
    if root.exists():
        for p in root.rglob("*.md"):
            text = p.read_text(encoding="utf-8", errors="replace")
            if not _ours(text):
                continue
            props, _ = _split(text)
            kind = {"clari5-finding": "finding", "clari5-name": "name", "clari5-edition": "edition"}.get(props.get("type"))
            key = {"finding": props.get("id"), "name": props.get("name"), "edition": str(props.get("edition") or "")}.get(kind)
            if not kind or not key:
                continue
            mine = _user_part(kind, text)
            old = {k: v for k, v in (saved.get((kind, key)) or EMPTY).items() if k in EMPTY}
            new = {**old, **mine}
            if new != {**EMPTY, **old}:
                _put(store, kind, key, new)
                changed[kind] += 1

    # notes on a Finding that is now a duplicate move to the Finding it duplicates
    for r in store.all("SELECT v.*, f.duplicate_of FROM vault_notes v JOIN findings f ON f.id = v.key "
                       "WHERE v.kind = 'finding' AND f.state = 'duplicate' AND f.duplicate_of IS NOT NULL"):
        tgt = {k: v for k, v in (_saved(store).get(("finding", r["duplicate_of"])) or EMPTY).items() if k in EMPTY}
        tags = r["my_tags"] if isinstance(r["my_tags"], list) else json.loads(r["my_tags"] or "[]")
        merged = {
            "relevant": tgt["relevant"] or r["relevant"],
            "my_tags": list(dict.fromkeys([*tgt["my_tags"], *tags])),
            "follow_up": min(x for x in (tgt["follow_up"], r["follow_up"]) if x) if (tgt["follow_up"] or r["follow_up"]) else "",
            "notes": "\n\n".join(x for x in (tgt["notes"], f"(from {r['key']}, now a duplicate)\n{r['notes']}" if r["notes"] else "") if x),
        }
        _put(store, "finding", r["duplicate_of"], merged)
        store.x("DELETE FROM vault_notes WHERE kind = 'finding' AND key = ?", [r["key"]])
        changed["moved"] += 1
    return changed


def _user_md(kind: str, key: str, saved: dict) -> list[str]:
    notes = (saved.get((kind, key)) or {}).get("notes") or ""
    return ["", MY_NOTES, MY_NOTES_HINT, *( [notes] if notes else [] ), ""]


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|#^\[\]]', "-", name).strip() or "unnamed"


def _front(props: dict) -> str:
    return "---\n" + yaml.safe_dump(props, sort_keys=False, allow_unicode=True) + "---\n"


def _card_md(c: dict) -> list[str]:
    lines = [f"### {c['title']}", ""]
    meta = [c["category_label"], ", ".join(c["regions"]) or "Global", f"confidence {c['confidence']}"]
    if c["labels"]:
        meta.append(" · ".join(c["labels"]))
    lines.append("*" + " | ".join(meta) + "*")
    lines.append("")
    for s in c["what_happened"] + c["why_it_matters"] + c["regulatory"]:
        lines.append(f"- {s['text']}")
    lines.append("")
    for e in c["evidence"]:
        for q in e["quotes"]:
            lines.append(f"> {q}")
        dates = ", ".join(x for x in (f"published {e['published_date']}" if e["published_date"] else "",
                                      f"event {e['event_date']}" if e["event_date"] else "") if x)
        paid = " · Paid source: for internal purpose only" if e["paid"] else ""
        lines.append(f"> — [{e['name']}]({e['url']}) {dates}{paid}")
        lines.append("")
    for a in c["actions"]:
        lines.append(f"- [ ] {a['text']} ({a['team']}{', ' + a['owner'] if a['owner'] else ''}"
                     f"{', due ' + a['due'] if a['due'] else ''}) — {a['label']}")
    lines.append("")
    return lines


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ")


def _host(url: str) -> str:
    m = re.match(r"https?://(?:www\.)?([^/]+)", url or "")
    return m.group(1) if m else (url or "source")


def _exported(store) -> list[dict]:
    """Every Finding except duplicates and those whose source was taken down, oldest edition first."""
    return store.all("SELECT * FROM findings WHERE state != 'duplicate' AND source_removed = 0 "
                     "ORDER BY run_key, seq")


def _finding_md(f: dict, label: str, cards: list[tuple[str, str]], saved: dict) -> str:
    dates = [f"published {f['published_date']}" if f["published_date"] else "",
             f"event {f['event_date']}" if f["event_date"] else ""]
    props = {"type": "clari5-finding", "id": f["id"], "edition": f["run_key"], "name": f["name"],
             "category": short_label(label), "state": STATE_WORDS.get(f["state"], f["state"]),
             "status": f["status"], "event_date": f["event_date"], "published_date": f["published_date"],
             "date_uncertain": f["date_uncertain"], "deadline": f["deadline"], "relevance": f["relevance"],
             "source_rank": f["source_rank"], "url": f["url"],
             "tags": ["clari5/finding", f"clari5/category/{f['category']}"]}
    mine = saved.get(("finding", f["id"])) or EMPTY
    props.update(relevant=mine["relevant"], my_tags=list(mine["my_tags"]), follow_up=mine["follow_up"])
    lines = [_front(props), HEADER, "", f"# {one_line(f['claim'] or f['title'])}", ""]
    if f["instruction_flag"]:
        lines += ["> [!warning] Flagged: the page text looked like an instruction. Read it as data only.", ""]
    if f["date_uncertain"]:
        said = f["event_date_text"] or f["published_text"] or ""
        lines += [f"> [!note] Uncertain date{': the page says ' + repr(said) if said else ''}.", ""]
    if f["paid"]:
        lines += ["> [!note] Paid source: for internal purpose only.", ""]
    if f["vendor_claim"] or f["analyst_view"]:
        lines += ["> [!note] " + ("Vendor claim." if f["vendor_claim"] else "Analyst view."), ""]
    lines += [f["claim"], "", "## Quotes", ""]
    for q in f["quotes"]:
        lines += [f"> {_cell(q['text'])}", ""]
    if f["numbers"]:
        lines += ["## Numbers", ""] + [f"- {n['text']}" for n in f["numbers"]] + [""]
    lines += ["## Source", "", f"- [{_host(f['url'])}]({f['url']})" + (" · " + ", ".join(d for d in dates if d)
                                                                       if any(dates) else "")]
    if f["title"]:
        lines.append(f"- Page title: {_cell(f['title'])}")
    also = list(dict.fromkeys(s["url"] for s in f["sources"] if s.get("url") and s["url"] != f["url"]))
    if also:
        lines += ["- Also reported by:"] + [f"    - [{_host(u)}]({u})" for u in also]
    lines += ["", "## Links", "", f"- Edition: [[{f['run_key']}]]", f"- Name: [[{_safe(f['name'])}]]"]
    lines += [f"- Card: {title} ([[{rk}]])" for rk, title in cards]
    lines += _user_md("finding", f["id"], saved)
    return "\n".join(lines)


def _edition_md(store, rk: str, data: dict | None, findings: list[dict], labels: dict[str, str], saved: dict) -> str:
    e = (data or {}).get("edition") or {}
    props = {"type": "clari5-edition", "edition": rk, "window_start": e.get("window_start"),
             "window_end": e.get("window_end"), "version": e.get("version"), "state": e.get("state", "No edition"),
             "approved_by": e.get("approved_by"), "findings": len(findings), "tags": ["clari5/edition"]}
    body = [_front(props), HEADER, "", f"# Clari5 Weekly Intelligence {rk}", ""]
    for b in e.get("banner") or []:
        body.append(f"> [!warning] {b}")
    if e.get("reissue_note"):
        body.append(f"> [!note] Reissued: {e['reissue_note']}")
    names = sorted({f["name"] for f in findings})
    body += ["", "## Names", ""] + [f"- [[{_safe(n)}]]" for n in names] + [""]
    cards = (data or {}).get("cards") or []
    body += [f"## Cards ({len(cards)})", ""]
    for c in cards:
        body += _card_md(c)
    body += [f"## Findings ({len(findings)})", "", "| # | Category | Topic | Headline | Finding |", "|---|---|---|---|---|"]
    body += [f"| {n} | {short_label(labels.get(f['category'], f['category']))} | [[{_safe(f['name'])}]] | "
             f"{_cell(one_line(f['claim'] or f['title']))} | [[{f['id']}]] |" for n, f in enumerate(findings, 1)]
    cov = (data or {}).get("coverage") or []
    if cov:
        body += ["", "## Coverage", "", "| Name | Group | Result | Code |", "|---|---|---|---|"]
        body += [f"| {_cell(c['name'])} | {c['group']} | {c['word']} | {c['result_code']} |" for c in cov]
    body += _user_md("edition", rk, saved)
    return "\n".join(body)


def _name_md(name: str, findings: list[dict], labels: dict[str, str], cards: dict, saved: dict) -> str:
    keys = sorted({f["run_key"] for f in findings}, reverse=True)
    props = {"type": "clari5-name", "name": name, "findings": len(findings), "last_edition": keys[0],
             "tags": ["clari5/name"]}
    lines = [_front(props), HEADER, "", f"# {name}", "", f"Latest edition: [[{keys[0]}]]", ""]
    for rk in keys:
        lines += [f"## [[{rk}]]", ""]
        for f in (x for x in findings if x["run_key"] == rk):
            on = "; ".join(f"Card: {t}" for _, t in cards.get(f["id"], []))
            mine = saved.get(("finding", f["id"])) or EMPTY
            flags = [*(["relevant: " + mine["relevant"]] if mine["relevant"] else []),
                     *(["#" + t.replace(" ", "-") for t in mine["my_tags"]]),
                     *(["follow up " + mine["follow_up"]] if mine["follow_up"] else [])]
            lines.append(f"- [[{f['id']}]] {one_line(f['claim'] or f['title'])} · "
                         f"{short_label(labels.get(f['category'], f['category']))}" + (f" · {on}" if on else "")
                         + (" · " + " ".join(flags) if flags else ""))
        lines.append("")
    lines += _user_md("name", name, saved)
    return "\n".join(lines)


def export_vault(svc) -> Path:
    """Write every edition, Finding and name in the Store to the vault; delete notes no longer written."""
    store = svc.store
    sync(svc)  # the user's edits in the vault go into the Store first, so this export keeps them
    saved = _saved(store)
    labels = {c.id: c.label for c in svc.rules.categories}
    root = svc.settings.vault_dir / ROOT
    written: set[Path] = set()

    def write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
        written.add(path.resolve())

    findings = _exported(store)
    editions = {e["run_key"] for e in store.all("SELECT run_key FROM editions")}
    keys = sorted(editions | {f["run_key"] for f in findings})

    cards: dict[str, list[tuple[str, str]]] = {}
    for c in store.all("SELECT run_key, title, finding_ids FROM cards WHERE state = 'checked' ORDER BY run_key, position"):
        for fid in c["finding_ids"]:
            cards.setdefault(fid, []).append((c["run_key"], c["title"]))

    for f in findings:
        write(root / "Findings" / f["run_key"] / f"{f['id']}.md", _finding_md(f, labels.get(f["category"], f["category"]),
                                                                          cards.get(f["id"], []), saved))
    for rk in keys:
        data = build_data(svc, rk) if rk in editions else None
        write(root / "Editions" / f"{rk}.md", _edition_md(store, rk, data, [f for f in findings if f["run_key"] == rk], labels, saved))
    by_name: dict[str, list[dict]] = {}
    for f in findings:
        by_name.setdefault(f["name"], []).append(f)
    for name, fs in by_name.items():
        write(root / "Names" / f"{_safe(name)}.md", _name_md(name, fs, labels, cards, saved))

    index = [_front({"type": "clari5-index", "editions": len(keys), "names": len(by_name), "findings": len(findings),
                     "tags": ["clari5/index"]}), HEADER, "", "# Clari5 Weekly", "",
             f"{len(findings)} Findings from {len(keys)} editions about {len(by_name)} names.", "", "## Editions", ""]
    index += [f"- [[{rk}]] ({sum(1 for f in findings if f['run_key'] == rk)} Findings)" for rk in reversed(keys)]
    index += ["", "## Names", ""] + [f"- [[{_safe(n)}]] ({len(fs)})" for n, fs in sorted(by_name.items())]
    write(root / f"{ROOT}.md", "\n".join(index) + "\n")

    # remove notes this export did not write; only our own (with the header), never a hand-made note
    for p in root.rglob("*.md"):
        if p.resolve() not in written and _ours(p.read_text(encoding="utf-8", errors="replace")):
            p.unlink()
    for d in sorted((d for d in root.rglob("*") if d.is_dir()), key=lambda d: len(d.parts), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    return root


def write_vault(svc, run_key: str) -> Path:
    """Export the whole Store to the vault; returns the edition's note."""
    root = export_vault(svc)
    return root / "Editions" / f"{run_key}.md"
