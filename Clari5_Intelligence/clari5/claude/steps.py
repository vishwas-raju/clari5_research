"""The lead step and the writing phase (architecture spec §6, §8 Review and publish).

Writing phase:
1. Writer (Claude) writes draft Cards from Findings that passed the filter (at most 25).
2. Code gates: citations, value fill, numbers, link, dates, status, paid label, customer names.
3. Checker (Claude), 10 sentences at a time: supported / not supported / unclear.
4. A failed sentence gets ONE rewrite from the same Findings (one writer session), then gates and
   checker again. If it fails again it is removed and listed with the reason.
5. Labels are set by code. Actions stay proposals.
"""

from __future__ import annotations

import math

from clari5.fetch import CapReached
from clari5.gates.cards import CardDraft, FindingView, check_card
from clari5.gates.dates import BACKGROUND
from clari5.gates.filter import background_over_limit
from clari5.gates.names import card_labels
from clari5.gates.numbers import parse_numbers, same_number
from clari5.run.budget import Budget
from datetime import date


class StepFailed(RuntimeError):
    pass


def _spend_step(svc, key: str) -> None:
    Budget(svc.store, key, svc.rules.caps).spend("claude_steps")


def _run_step(svc, key: str, role: str, step: str, prompt: str):
    try:
        _spend_step(svc, key)
    except CapReached as e:
        raise StepFailed("claude_steps cap reached") from e
    res = svc.claude.run(role, step, prompt, key, svc)
    svc.store.log_usage(key, "claude", detail=f"{step} ok={res.ok}")
    if res.refused:
        for r in res.refused:
            svc.store.log(key, f"{step}: tool refused {r}", "warning")
    if not res.ok:
        raise StepFailed(f"{step} failed: {res.error}")
    return res


# ---- prompts (the agent files hold the standing rules) -----------------------------------------

def lead_prompt(svc, key: str) -> str:
    run = svc.store.get_run(key)
    return (f"Weekly lead step for run {key}. Window {run['window_start']} to {run['window_end']}.\n"
            f"Topics: {', '.join(svc.rules.lead_topics)}.\n"
            "Use the research1 skill in its Clari5 lead-step mode to find recent public pages for each topic. Check each URL. "
            "Store each useful page with the write_lead tool (HTTPS URL, topic, confidence). Do not write summaries.")


def writer_prompt(svc, key: str) -> str:
    return (f"Write the draft Cards for run {key}. Call get_profile, then get_reviewer_preferences, then "
            "list_findings. "
            f"Select at most {svc.rules.limits.max_cards} Findings that matter most to Clari5 and write one Card each "
            "with write_draft_card. Every sentence cites its Finding IDs like [F12]. Use value references like "
            "{{value:F12:0}} for every number; never type a number. Propose up to 3 actions per Card, each with a team.")


def rewrite_prompt(svc, key: str) -> str:
    return (f"Rewrite step for run {key}. Call list_rework. For each sentence, write one new sentence from the same "
            "Findings with rewrite_sentence, fixing the stated problem. Cite Finding IDs; use value references for numbers. "
            "If a sentence cannot be supported, write a shorter sentence that the quotes support.")


def checker_prompt(svc, key: str, batch: int) -> str:
    return (f"Check batch {batch} for run {key}. Call list_sentences with batch={batch}. For each sentence, decide "
            "if its quotes support it and call record_check with supported, not supported or unclear.")


# ---- lead step ---------------------------------------------------------------------------------

def run_lead_step(svc, key: str) -> None:
    _run_step(svc, key, "lead", "lead", lead_prompt(svc, key))


# ---- writing phase ---------------------------------------------------------------------------------

def _finding_views(svc, key: str) -> dict[str, FindingView]:
    views = {}
    for f in svc.store.findings(key):
        if f["state"] not in ("to_writer", "promoted", "on_card"):
            continue
        snap = svc.store.get_snapshot(f["snapshot_hash"]) if f["snapshot_hash"] else None
        views[f["id"]] = FindingView(
            id=f["id"], quotes=[q["text"] for q in f["quotes"]], number_texts=f["number_texts"],
            date_texts=[t for t in (f["event_date_text"], f["published_text"]) if t],
            url=f["url"], published=date.fromisoformat(f["published_date"]) if f["published_date"] else None,
            event_date=date.fromisoformat(f["event_date"]) if f["event_date"] else None, status=f["status"],
            deadline=date.fromisoformat(f["deadline"]) if f["deadline"] else None,
            paid=bool(f["paid"]), preview_only=bool(f["preview_only"]),
            has_snapshot=bool(snap) and not snap.get("removed") and not f["source_removed"],
        )
    return views


def _bank_names(svc) -> list[str]:
    return [n for e in svc.register.entries if e.kind == "bank" for n in e.all_names]


def _labels_for(svc, key: str, finding_ids: list[str]) -> tuple[list[str], str]:
    rows = [svc.store.get_finding(x) for x in finding_ids]
    rows = [r for r in rows if r]
    wc_order = ["background", "late", "edge_of_window", "in_window"]
    klass = min((r["window_class"] for r in rows), key=lambda k: wc_order.index(k) if k in wc_order else 9, default="in_window")
    statuses = {r["status"] for r in rows}
    status = "draft" if statuses == {"draft"} else ("final" if "final" in statuses else "none")
    labels = card_labels(
        rules=svc.rules,
        vendor_claim=any(r["vendor_claim"] for r in rows),
        analyst_view=any(r["analyst_view"] for r in rows),
        paid=any(r["paid"] for r in rows),
        preview_only=any(r["preview_only"] for r in rows),
        window_class=klass,
        date_uncertain=any(r["date_uncertain"] for r in rows),
        status=status,
    )
    if any(r["relevance_reason"] == "vulnerability" for r in rows):
        labels.append(svc.rules.labels.vulnerability)
    return labels, klass


def gate_cards(svc, key: str, final_round: bool) -> None:
    """Run code gates on all draft Cards. Failed sentences get a rework note, or are removed in the final round."""
    views = _finding_views(svc, key)
    banks = _bank_names(svc)
    for card in svc.store.cards(key):
        if card["state"] == "removed":
            continue
        labels, _klass = _labels_for(svc, key, card["finding_ids"])
        sentences = card["sentences"]
        idx = [i for i, s in enumerate(sentences) if not s.get("removed")]
        draft = CardDraft(card["id"], [sentences[i]["text"] for i in idx], labels=labels,
                          status_label=card["status_label"])
        rep = check_card(draft, views, svc.customers, banks, svc.rules)
        failed_local = rep.failed_sentences()
        card_level = [f for f in rep.failures if f.sentence is None]
        filled = list(card.get("filled") or [""] * len(sentences))
        filled += [""] * (len(sentences) - len(filled))
        for j, i in enumerate(idx):
            s = sentences[i]
            filled[i] = rep.filled[j]
            if j in failed_local:
                reason = "; ".join(f.reason for f in rep.failures if f.sentence == j)
                s["gates_ok"] = False
                if final_round or s.get("rewritten"):
                    s["removed"] = True
                    svc.store.add_removed(key, card["id"], s["text"], f"code gate: {reason}")
                else:
                    s["rework"] = f"code gate: {reason}"
            else:
                s["gates_ok"] = True
        # title numbers must also come from the cited Findings
        allowed = [n for fid in card["finding_ids"] if fid in views
                   for t in (*views[fid].quotes, *views[fid].number_texts) for n in parse_numbers(t)]
        title_bad = [n.text for n in parse_numbers(card["title"]) if not any(same_number(n, a) for a in allowed)]
        vals = {"sentences": sentences, "filled": filled, "labels": labels, "gate_report":
                [{"gate": f.gate, "sentence": f.sentence, "reason": f.reason} for f in rep.failures]}
        if card_level or title_bad:
            reason = "; ".join([f.reason for f in card_level] + [f"title number {t} not in a cited quote" for t in title_bad])
            vals.update(state="removed", removed_reason=f"code gate: {reason}")
            svc.store.add_removed(key, card["id"], card["title"], f"Card removed: {reason}")
        elif all(s.get("removed") for s in sentences):
            vals.update(state="removed", removed_reason="every sentence was removed")
        svc.store.update_card(card["id"], **vals)


def run_checker(svc, key: str, rnd: int) -> None:
    from clari5.tools_server.tools import EvidenceTools

    svc.store.merge_run_json(key, "notes", {"check_round": rnd})
    tools = EvidenceTools(svc.store, svc.rules, svc.profile, "checker", key)
    left = len(tools.pending_sentences())
    max_batches = math.ceil(left / svc.rules.limits.checker_batch) + 2   # room for a batch the checker left part-done
    b = 0
    while left and b < max_batches:
        _run_step(svc, key, "checker", f"checker-{rnd}-{b}", checker_prompt(svc, key, b))
        now = len(tools.pending_sentences())
        if now >= left:   # no verdict recorded in this batch: stop, the rest get "no verdict from the checker"
            svc.store.log(key, f"checker round {rnd}: batch {b} recorded no verdict; {now} sentences left unchecked",
                          "warning")
            break
        left, b = now, b + 1


def apply_verdicts(svc, key: str, rnd: int, final_round: bool) -> int:
    """Mark supported sentences checked; others get one rewrite, or are removed. Returns rework count."""
    verdicts = {}
    for c in svc.store.checks(key):
        if c["round"] == rnd:
            verdicts[(c["card_id"], c["sentence"])] = (c["verdict"], c["note"])
    rework = 0
    for card in svc.store.cards(key):
        if card["state"] == "removed":
            continue
        changed = False
        for i, s in enumerate(card["sentences"]):
            if s.get("removed") or s.get("checked") or not s.get("gates_ok"):
                continue
            verdict, note = verdicts.get((card["id"], i), ("unclear", "no verdict from the checker"))
            changed = True
            if verdict == "supported":
                s["checked"] = True
            elif final_round or s.get("rewritten"):
                s["removed"] = True
                svc.store.add_removed(key, card["id"], s["text"], f"checker: {verdict}" + (f" ({note})" if note else ""))
            else:
                s["rework"] = f"checker: {verdict}" + (f" ({note})" if note else "")
                s["gates_ok"] = False
                rework += 1
        if changed:
            vals = {"sentences": card["sentences"]}
            if all(x.get("removed") for x in card["sentences"]):
                vals.update(state="removed", removed_reason="every sentence was removed")
            svc.store.update_card(card["id"], **vals)
    return rework


def finish_cards(svc, key: str) -> None:
    """Checked Cards get state 'checked'; their Findings become 'on_card'. Background is capped at 5."""
    cards = [c for c in svc.store.cards(key) if c["state"] != "removed"]
    classes = [_labels_for(svc, key, c["finding_ids"])[1] for c in cards]
    over = set(background_over_limit(classes, svc.rules))
    pos = 0
    for i, c in enumerate(cards):
        live = [s for s in c["sentences"] if not s.get("removed")]
        if i in over:
            svc.store.update_card(c["id"], state="removed", removed_reason="more than 5 Background items")
            continue
        if live and all(s.get("checked") for s in live):
            pos += 1
            svc.store.update_card(c["id"], state="checked", position=pos)
            for fid in c["finding_ids"]:
                svc.store.update_finding(fid, state="on_card")
        else:
            svc.store.update_card(c["id"], state="removed", removed_reason="not every sentence was checked")


def run_writing(svc, key: str) -> None:
    store = svc.store
    if not store.cards(key):
        _run_step(svc, key, "writer", "writer", writer_prompt(svc, key))
    # round 1: gates, checker; failures get one rewrite
    gate_cards(svc, key, final_round=False)
    needs_rework = any(s.get("rework") for c in store.cards(key) for s in c["sentences"])
    run_checker(svc, key, 1)
    rework = apply_verdicts(svc, key, 1, final_round=False)
    if needs_rework or rework:
        _run_step(svc, key, "writer", "writer-rewrite", rewrite_prompt(svc, key))
        # sentences not rewritten keep their rework note: remove them
        for card in store.cards(key):
            changed = False
            for s in card["sentences"]:
                if s.get("rework") and not s.get("rewritten"):
                    s["removed"] = True
                    store.add_removed(key, card["id"], s["text"], f"{s['rework']}; not rewritten")
                    s["rework"] = ""
                    changed = True
            if changed:
                store.update_card(card["id"], sentences=card["sentences"])
        gate_cards(svc, key, final_round=True)
        run_checker(svc, key, 2)
        apply_verdicts(svc, key, 2, final_round=True)
    finish_cards(svc, key)
    store.log(key, f"writing done: {len(store.cards(key))} checked Cards, {len(store.removed(key))} removed items")
