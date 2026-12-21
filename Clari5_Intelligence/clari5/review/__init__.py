"""Review flow (product spec §8, architecture §8 Review and publish).

States: Draft -> InReview -> Approved -> Published -> Archived. InReview may go back to Draft.
Published may go back to Draft for a reissue (needs a one-line note).

A change list (from the Report page) is applied by code. Edited or promoted text goes through the
same code gates and the checker; an edit that fails is not accepted and the old text stays.
Every change is written to the feedback log. Each apply produces a new Draft version.
"""

from __future__ import annotations

import re

import json
from dataclasses import dataclass, field
from pathlib import Path

from clari5.gates.cards import CITE_RE, VALUE_RE
from clari5.gates.numbers import parse_numbers, same_number

TRANSITIONS = {
    "Draft": {"InReview", "Approved"},
    "InReview": {"Draft", "Approved"},
    "Approved": {"Published", "Draft"},
    "Published": {"Draft", "Archived"},
    "Archived": set(),
}
CHANGE_TYPES = {"include", "remove", "edit_title", "edit_sentence", "reorder", "recategorise", "promote", "action",
                "missed_item"}


class ReviewError(Exception):
    pass


@dataclass
class ApplyResult:
    version: int = 0
    accepted: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    paths: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.rejected


def _edition(svc, key: str) -> dict:
    ed = svc.store.get_edition(key)
    if not ed:
        raise ReviewError(f"no edition for {key}")
    return ed


def _move(svc, key: str, to: str, **vals) -> dict:
    ed = _edition(svc, key)
    if to not in TRANSITIONS.get(ed["state"], set()):
        raise ReviewError(f"cannot move edition {key} from {ed['state']} to {to}")
    svc.store.log(key, f"edition {ed['state']} -> {to}")
    return svc.store.upsert_edition(key, state=to, **vals)


def _rerender(svc, key: str) -> dict:
    from clari5.render import write_edition

    return write_edition(svc, key)


def start_review(svc, key: str) -> dict:
    ed = _move(svc, key, "InReview")
    _rerender(svc, key)
    return ed


def back_to_draft(svc, key: str) -> dict:
    ed = _move(svc, key, "Draft")
    _rerender(svc, key)
    return ed


def approve(svc, key: str, reviewer: str, accept_incomplete: bool = False) -> dict:
    reviewer = (reviewer or "").strip()
    if not reviewer:
        raise ReviewError("approve needs the reviewer's name")
    ed = _edition(svc, key)
    if ed["incomplete"] and not accept_incomplete:
        raise ReviewError("the run did not finish its regulator batches; this edition cannot be approved as complete "
                          "(approve with --accept-incomplete to publish it with the red banner)")
    ed = _move(svc, key, "Approved", approved_by=reviewer, approved_at=svc.store.now())
    svc.store.add_feedback(key, "approve", reviewer=reviewer, detail={"incomplete": bool(ed["incomplete"])})
    _rerender(svc, key)
    return ed


def publish(svc, key: str, by: str = "") -> dict:
    ed = _edition(svc, key)
    if ed["state"] != "Approved":
        raise ReviewError(f"only an Approved edition can be published (state is {ed['state']})")
    ed = _move(svc, key, "Published", published_at=svc.store.now())
    paths = _rerender(svc, key)
    try:
        from clari5.deck import build_deck
        from clari5.vault import write_vault

        paths["deck"] = build_deck(svc, key)
        paths["vault"] = write_vault(svc, key)
    except ImportError:  # pragma: no cover - deck and vault are part of v1
        pass
    svc.store.add_feedback(key, "publish", reviewer=by or ed.get("approved_by") or "")
    return {"edition": ed, "paths": paths}


def reopen(svc, key: str, note: str, by: str = "") -> dict:
    """Published -> Draft for a reissue. The note is shown as one line on the reissued Report."""
    note = " ".join((note or "").split())
    if not note:
        raise ReviewError("a reissue needs a one-line note saying what changed")
    ed = _edition(svc, key)
    if ed["state"] != "Published":
        raise ReviewError("only a Published edition can be reissued")
    ed = _move(svc, key, "Draft", reissue_note=note[:300], version=ed["version"] + 1, approved_by=None,
               approved_at=None)
    svc.store.add_feedback(key, "reissue", reason=note[:300], reviewer=by)
    _rerender(svc, key)
    return ed


# ---- change list -------------------------------------------------------------------------

def load_change_list(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("changes"), list):
        raise ReviewError("not a change list: expected {run_key, edition_version, reviewer, changes: [...]}")
    return data


def _title_numbers_ok(svc, title: str, finding_ids: list[str]) -> list[str]:
    allowed = []
    for fid in finding_ids:
        f = svc.store.get_finding(fid)
        if f:
            for t in [q["text"] for q in f["quotes"]] + f["number_texts"]:
                allowed += parse_numbers(t)
    return [n.text for n in parse_numbers(title) if not any(same_number(n, a) for a in allowed)]


def _reposition(svc, key: str, card_id: str, position: int) -> None:
    cards = [c for c in svc.store.cards(key) if c["state"] == "checked"]
    cards.sort(key=lambda c: c["position"])
    moving = next((c for c in cards if c["id"] == card_id), None)
    if not moving:
        raise ReviewError(f"{card_id} is not a checked Card")
    cards.remove(moving)
    cards.insert(max(0, min(len(cards), position - 1)), moving)
    for i, c in enumerate(cards, 1):
        if c["position"] != i:
            svc.store.update_card(c["id"], position=i)


def _with_citations(text: str, original: str) -> str:
    """A reviewer edit keeps the Finding IDs of the sentence it replaces, unless it names its own."""
    if CITE_RE.search(text) or VALUE_RE.search(text):
        return text
    cites = "".join(f"[{fid}]" for fid in dict.fromkeys(CITE_RE.findall(original)))
    return f"{text.rstrip()} {cites}".strip()


def _promote(store, key: str, fid: str, cat: str, created_by: str) -> str:
    """A draft Card from one Finding; it goes through the Card gates and the checker like any other."""
    f = store.get_finding(fid)
    n = len(store.cards(key, include_removed=True)) + 1
    new_id = f"C{key.replace('-', '')}-{n}"
    store.add_card({
        "id": new_id, "run_key": key, "position": 999, "category": cat,
        "title": (f["title"] or f["claim"])[:160],
        "sentences": [{"text": f"{f['claim']} [{fid}]", "kind": "what", "reviewer_edit": True}],
        "finding_ids": [fid], "regions": f["regions"], "tag": "Parking Lot", "confidence": "Medium",
        "state": "draft", "created_by": created_by,
        "status_label": {"draft": "Draft", "final": "Final"}.get(f["status"], ""),
    })
    store.update_finding(fid, state="promoted")
    return new_id


def _norm(s: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[\s,]+", " ", s).strip()


def _matches_point(f: dict, point: str) -> bool:
    p = _norm(point)
    if not p:
        return True
    hay = [f.get("claim") or "", f.get("title") or ""] + [q["text"] for q in f.get("quotes") or []] + [
        str(t) for t in f.get("number_texts") or []] + [str(n.get("text", "")) for n in f.get("numbers") or []]
    compact = p.replace(" ", "")
    return any(p in _norm(h) or compact in _norm(h).replace(" ", "") for h in hay)


def _read_missed_link(svc, key: str, ch: dict) -> tuple[bool, str, str, str]:
    """A link a reviewer added. Read it (fetch, parse, extract, gates), pick the Finding that holds the data point.
    Returns (ok, note, finding_id, category)."""
    from clari5.fetch.safety import check_url

    url = str(ch.get("url", "")).strip()[:2000]
    point = str(ch.get("data_point", "")).strip()[:300]
    if not url.startswith("https://"):
        return False, "the link must start with https://", "", ""
    chk = check_url(url, svc.resolver)
    if not chk.ok:
        return False, f"link refused: {chk.reason}", "", ""
    store = svc.store

    def candidates():
        return [f for f in store.findings(key) if f["url"] in (url, url.rstrip("/"))
                and f["state"] not in ("on_card", "duplicate", "promoted", "rejected")]

    found = candidates()
    code = "already read"
    if not found:
        if svc.extract_model is None:
            return False, "no extraction model is set up to read the link", "", ""
        from clari5.run.controller import RunController

        code, _entry = RunController(svc).read_link(key, url)
        found = candidates()
        if not found:
            return False, f"no Finding from the link (page result: {code})", "", ""
    pick = [f for f in found if _matches_point(f, point)]
    if not pick:
        return False, f"the data point {point!r} is not in any Finding from the link; not added", "", ""
    f = max(pick, key=lambda x: (x.get("relevance") or 0))
    cat = ch.get("category") or f.get("category")
    if cat not in svc.rules.category_ids:
        cat = f.get("category") if f.get("category") in svc.rules.category_ids else svc.rules.category_ids[0]
    return True, f"{url} read ({code}); Finding {f['id']} added as a Card", f["id"], cat


def _note_source_removal(svc, url: str) -> str:
    """A Card from a source the reviewer added earlier was removed as not relevant. Enough of those and the
    source retires. Learning is optional: a failure here never stops a change list from being applied."""
    try:
        from clari5.learning.sources import note_removal

        return note_removal(svc.settings, url)
    except Exception as e:  # pragma: no cover - learning must never block the review
        svc.store.log("", f"learned sources: removal not recorded ({e})", "warning")
        return ""


def _watch_reviewer_link(svc, key: str, url: str, category: str, reviewer: str) -> str:
    """The reviewer's link passed the gates and the checker, so its site is watched from the next run on."""
    try:
        from clari5.learning.sources import add_source

        _added, note = add_source(svc.settings, url, category, reviewer, key, svc.register)
        return note
    except Exception as e:  # pragma: no cover - learning must never block the review
        svc.store.log(key, f"learned sources: {url} not watched ({e})", "warning")
        return ""


def _card_context(store, card_id: str) -> dict:
    """What the Card was about, saved with the change so the digest still reads it once the edition is
    archived: the watched name, the category and the site the evidence came from. No Card text."""
    try:
        if not card_id:
            return {}
        card = store.get_card(card_id)
        if not card:
            return {}
        from clari5.learning.sources import domain_of

        finding = store.get_finding(card["finding_ids"][0]) if card["finding_ids"] else None
        return {"category": card["category"], "name": (finding or {}).get("name", ""),
                "domain": domain_of((finding or {}).get("url", "")), "created_by": card["created_by"]}
    except Exception:  # pragma: no cover - a change must apply even when its context cannot be read
        return {}


def _card_url(store, card_id: str) -> str:
    """Where the Card's first Finding came from, for the learned-source check."""
    try:
        card = store.get_card(card_id) if card_id else None
        if not card or not card["finding_ids"]:
            return ""
        return (store.get_finding(card["finding_ids"][0]) or {}).get("url", "") or ""
    except Exception:  # pragma: no cover - a removal must apply even when its source cannot be read
        return ""


def apply_changes(svc, change_list: dict) -> ApplyResult:
    from clari5.claude.steps import gate_cards, run_checker

    store = svc.store
    key = change_list.get("run_key", "")
    reviewer = (change_list.get("reviewer") or "").strip()
    ed = _edition(svc, key)
    if ed["state"] not in ("Draft", "InReview"):
        raise ReviewError(f"changes apply only to a Draft or InReview edition (state is {ed['state']})")
    if int(change_list.get("edition_version", ed["version"])) != ed["version"]:
        raise ReviewError(f"the change list is for version {change_list.get('edition_version')}, "
                          f"the edition is at version {ed['version']}: download a new change list")
    # Check every entry before writing anything, so a bad entry cannot leave half a list applied.
    for n, ch in enumerate(change_list.get("changes", []), 1):
        if not isinstance(ch, dict):
            raise ReviewError(f"change {n} is not an object; nothing was applied")
        for field in {"edit_sentence": ("index",), "action": ("action_id",), "reorder": ("position",)}.get(
                ch.get("type"), ()):
            if field in ch:
                try:
                    int(ch[field])
                except (TypeError, ValueError):
                    raise ReviewError(f"change {n} ({ch.get('type')}): {field} must be a number, got "
                                      f"{ch[field]!r}; nothing was applied") from None
    res = ApplyResult()
    pending: list[tuple[str, int, dict]] = []   # (card_id, sentence index, previous sentence state or None)
    promoted: list[str] = []

    def log(ch: dict, card_id: str = "", ok: bool = True, note: str = "", context: dict | None = None):
        store.add_feedback(key, ch["type"], card_id=card_id, reason=ch.get("reason", "") or "", reviewer=reviewer,
                           detail={k: v for k, v in ch.items() if k not in ("type", "reason")} | {"accepted": ok,
                                                                                                    "note": note}
                           | {"context": context if context is not None else _card_context(store, card_id)})
        (res.accepted if ok else res.rejected).append(f"{ch['type']} {card_id}: {note}".strip(": "))

    for ch in change_list["changes"]:
        t = ch.get("type")
        if t not in CHANGE_TYPES:
            res.rejected.append(f"unknown change type {t!r}")
            continue
        cid = ch.get("card_id", "")
        card = store.get_card(cid) if cid else None
        if t in ("include", "remove", "edit_title", "edit_sentence", "reorder", "recategorise") and (
                not card or card["run_key"] != key):
            log(ch, cid, False, "unknown Card")
            continue
        if t == "remove":
            context = _card_context(store, cid)
            url = _card_url(store, cid)
            store.update_card(cid, state="removed", removed_reason=f"reviewer: {ch.get('reason') or 'removed'}")
            note = ""
            if (ch.get("reason") or "").strip().lower() in ("not relevant", ""):
                note = _note_source_removal(svc, url)
            log(ch, cid, True, note, context)
        elif t == "include":
            if card["state"] == "removed" and card["removed_reason"].startswith("reviewer"):
                store.update_card(cid, state="checked", removed_reason="")
                log(ch, cid)
            elif card["state"] == "checked":
                log(ch, cid, True, "already included")
            else:
                log(ch, cid, False, f"cannot include: {card['removed_reason'] or card['state']}")
        elif t == "edit_title":
            text = " ".join(str(ch.get("text", "")).split())[:160]
            bad = _title_numbers_ok(svc, text, card["finding_ids"])
            if len(text) < 5:
                log(ch, cid, False, "title too short")
            elif bad:
                log(ch, cid, False, f"number gate: {', '.join(bad)} not in a cited quote")
            else:
                store.update_card(cid, title=text)
                log(ch, cid)
        elif t == "edit_sentence":
            i = int(ch.get("index", -1))
            sents = card["sentences"]
            if not (0 <= i < len(sents)) or sents[i].get("removed"):
                log(ch, cid, False, "unknown sentence")
                continue
            prev = dict(sents[i])
            text = _with_citations(" ".join(str(ch.get("text", "")).split())[:600], prev["text"])
            sents[i] = {**prev, "text": text, "checked": False, "gates_ok": False, "rework": "",
                        "reviewer_edit": True}
            store.update_card(cid, sentences=sents)
            pending.append((cid, i, prev))
        elif t == "reorder":
            try:
                _reposition(svc, key, cid, int(ch.get("position", 0)))
                log(ch, cid)
            except (ReviewError, ValueError) as e:
                log(ch, cid, False, str(e))
        elif t == "recategorise":
            cat = ch.get("category", "")
            if cat not in svc.rules.category_ids:
                log(ch, cid, False, "unknown category")
            else:
                store.update_card(cid, category=cat)
                log(ch, cid)
        elif t == "promote":
            fid = ch.get("finding_id", "")
            f = store.get_finding(fid)
            cat = ch.get("category") or (f or {}).get("category")
            if not f or f["run_key"] != key or f["state"] in ("on_card", "duplicate", "promoted") or cat not in svc.rules.category_ids:
                log(ch, fid, False, "cannot promote this Finding")
                continue
            new_id = _promote(store, key, fid, cat, "promoted")
            promoted.append(new_id)
            pending.append((new_id, 0, None))
            store.add_feedback(key, "promote", card_id=new_id, reason=ch.get("reason", ""), reviewer=reviewer,
                               detail={"finding_id": fid, "category": cat,
                                       "context": _card_context(store, new_id)})
        elif t == "action":
            aid = int(ch.get("action_id", 0))
            act = store.one("SELECT * FROM actions WHERE id = ? AND run_key = ?", [aid, key])
            status = ch.get("status", "accepted")
            if not act or status not in ("accepted", "not useful", "proposed"):
                log(ch, "", False, "unknown action or status")
                continue
            vals = {"status": status}
            if "owner" in ch:
                vals["owner"] = str(ch["owner"])[:80]
            if "due" in ch:
                vals["due"] = str(ch["due"])[:20]
            store.update_action(aid, **vals)
            log(ch, act["card_id"], True, "", _card_context(store, act["card_id"]) | {"team": act["team"]})
        elif t == "missed_item":
            ok, note, fid, cat = _read_missed_link(svc, key, ch)
            if not ok:
                log(ch, "", False, note)
                continue
            new_id = _promote(store, key, fid, cat, "reviewer_link")
            promoted.append(new_id)
            pending.append((new_id, 0, None))
            log(ch, new_id, True, note)

    if pending:
        _check_pending(svc, key, pending, promoted, res, reviewer, gate_cards, run_checker)

    version = ed["version"] + 1
    store.upsert_edition(key, state="Draft", version=version)
    res.version = version
    res.paths = _rerender(svc, key)
    store.log(key, f"change list applied by {reviewer or 'unknown'}: {len(res.accepted)} accepted, "
                   f"{len(res.rejected)} not accepted; now version {version}")
    return res


def _check_pending(svc, key, pending, promoted, res, reviewer, gate_cards, run_checker) -> None:
    store = svc.store
    # 1. code gates (no rewrite for reviewer text: a failure means the edit is not accepted)
    gate_cards(svc, key, final_round=False)
    failed: dict[tuple[str, int], str] = {}
    for cid, i, _prev in pending:
        c = store.get_card(cid)
        s = c["sentences"][i]
        if c["state"] == "removed":
            failed[(cid, i)] = c["removed_reason"]
        elif s.get("rework") or not s.get("gates_ok"):
            failed[(cid, i)] = s.get("rework") or "code gate"
    # 2. checker on what passed the gates
    to_check = [(cid, i) for cid, i, _ in pending if (cid, i) not in failed]
    verdicts: dict[tuple[str, int], str] = {}
    if to_check:
        if svc.claude is None:
            for k in to_check:
                failed[k] = "checker not available"
        else:
            run = store.get_run(key) or {}
            rnd = int((run.get("notes") or {}).get("check_round", 1)) + 1
            # only reviewer text is pending; previously checked sentences are skipped by the tool
            run_checker(svc, key, rnd)
            for c in store.checks(key):
                if c["round"] == rnd:
                    verdicts[(c["card_id"], c["sentence"])] = c["verdict"]
            for k in to_check:
                v = verdicts.get(k, "unclear")
                if v != "supported":
                    failed[k] = f"checker: {v}"
    # 3. accept or roll back
    for cid, i, prev in pending:
        c = store.get_card(cid)
        sents = c["sentences"]
        if (cid, i) in failed:
            why = failed[(cid, i)]
            if prev is None:  # promoted Card
                store.update_card(cid, state="removed", removed_reason=f"promoted Card failed: {why}")
                store.update_finding(c["finding_ids"][0], state="store_only")
                note = f"promoted Card not added: {why}"
            else:
                sents[i] = prev
                store.update_card(cid, sentences=sents, state="checked", removed_reason="")
                note = f"edit not accepted: {why}"
            store.add_feedback(key, "edit_sentence" if prev else "promote_result", card_id=cid, reviewer=reviewer,
                               detail={"index": i, "accepted": False, "note": note})
            res.rejected.append(f"{cid} sentence {i}: {note}")
        else:
            sents[i].update(checked=True, rework="")
            vals = {"sentences": sents}
            if prev is None:
                pos = len([x for x in store.cards(key) if x["state"] == "checked"]) + 1
                vals.update(state="checked", position=pos)
                store.update_finding(c["finding_ids"][0], state="on_card")
                if c["created_by"] == "reviewer_link":
                    finding = store.get_finding(c["finding_ids"][0]) or {}
                    note = _watch_reviewer_link(svc, key, finding.get("url", ""), c["category"], reviewer)
                    if note:
                        store.log(key, f"learned source: {note}")
                        res.accepted.append(f"{cid}: {note}")
            store.update_card(cid, **vals)
            if prev is not None:
                store.add_feedback(key, "edit_sentence", card_id=cid, reviewer=reviewer,
                                   detail={"index": i, "accepted": True, "before": prev["text"],
                                           "after": sents[i]["text"], "context": _card_context(store, cid)})
            res.accepted.append(f"{cid} sentence {i}")
    # gate_cards may have flagged unrelated sentences only if they changed; clear stale rework notes
    for c in store.cards(key):
        if any(s.get("rework") for s in c["sentences"]):
            for s in c["sentences"]:
                s["rework"] = ""
            store.update_card(c["id"], sentences=c["sentences"])
