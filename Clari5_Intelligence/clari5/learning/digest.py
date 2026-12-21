"""What the accepted review changes add up to, as a small preferences file.

Built by plain code, never by a model, from the feedback log of the last ``learning.editions`` editions.
Only an accepted change counts: one that failed a gate or the checker stays in the log for diagnosis but
teaches nothing. A pattern is reported only after ``learning.min_hits`` occurrences across at least
``learning.min_editions`` editions, so one unusual week cannot steer the next Report.

What comes out:

* ``notes``     - short rules of thumb shown to the writer step.
* ``style``     - a few of the reviewer's own before/after edits.
* ``boosts``    - a capped nudge to the order Findings are offered in. It reorders only: it can never
                  admit a Finding the gates kept out, nor hide one they let through.
* ``proposals`` - register and taxonomy ideas for a person to apply by hand.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

PREFERENCES_NAME = "preferences.json"
READABLE_NAME = "preferences.md"
PROPOSALS_NAME = "proposals.md"
MAX_STYLE_EXAMPLES = 5
MAX_NOTES = 8
MAX_PER_LIST = 12
DIGEST_VERSION = 1

# Change types written by the Review page. Everything else in the feedback log (approve, publish, reissue)
# is an edition event, not a review change, and teaches nothing.
REVIEW_TYPES = {"include", "remove", "edit_title", "edit_sentence", "reorder", "recategorise", "promote",
                "missed_item", "action"}


def _detail(row) -> dict:
    raw = row.get("detail")
    if isinstance(raw, dict):
        return raw
    try:
        out = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return out if isinstance(out, dict) else {}


def _accepted(detail: dict) -> bool:
    """Only changes the gates and the checker let through. A row with no verdict (an immediate change such
    as a removal) counts as accepted; ``accepted: False`` never does."""
    return detail.get("accepted", True) is not False


class _Tally:
    """Counts hits and the editions they came from, so a single week cannot make a pattern."""

    def __init__(self) -> None:
        self.hits: dict[str, int] = defaultdict(int)
        self.editions: dict[str, set] = defaultdict(set)

    def add(self, value: str, run_key: str) -> None:
        if not value:
            return
        self.hits[value] += 1
        self.editions[value].add(run_key)

    def strong(self, min_hits: int, min_editions: int) -> list[tuple[str, int, int]]:
        out = [(v, n, len(self.editions[v])) for v, n in self.hits.items()
               if n >= min_hits and len(self.editions[v]) >= min_editions]
        out.sort(key=lambda x: (-x[1], x[0]))
        return out[:MAX_PER_LIST]


def _recent_runs(store, limit: int) -> list[str]:
    rows = store.all("SELECT DISTINCT run_key FROM feedback ORDER BY run_key DESC")
    return [r["run_key"] for r in rows][:max(1, limit)]


def build(svc) -> dict:
    """Read the feedback log and return the digest. Writes nothing."""
    cfg = svc.settings.run.learning
    store = svc.store
    runs = _recent_runs(store, cfg.editions)
    rows = [r for r in store.feedback() if r["run_key"] in set(runs)]

    drop_name, drop_category, drop_domain = _Tally(), _Tally(), _Tally()
    lift_name, lift_category, lift_domain = _Tally(), _Tally(), _Tally()
    reasons, moves = _Tally(), _Tally()
    teams_yes, teams_no = _Tally(), _Tally()
    style: list[dict] = []
    counts: dict[str, int] = defaultdict(int)

    for row in rows:
        kind = row["change_type"]
        if kind not in REVIEW_TYPES:
            continue   # approve, publish and reissue are edition events, not review changes
        detail = _detail(row)
        if not _accepted(detail):
            counts["not accepted"] += 1
            continue
        counts[kind] += 1
        run_key = row["run_key"]
        ctx = detail.get("context") or {}
        name, category, domain = ctx.get("name", ""), ctx.get("category", ""), ctx.get("domain", "")
        reason = (row.get("reason") or "").strip().lower()
        if kind == "remove":
            if reason in ("not relevant", ""):
                drop_name.add(name, run_key)
                drop_category.add(category, run_key)
                drop_domain.add(domain, run_key)
            reasons.add(reason or "no reason given", run_key)
        elif kind == "include":          # a removal the reviewer took back: the opposite signal
            lift_name.add(name, run_key)
        elif kind == "recategorise":
            if category and detail.get("category"):
                moves.add(f"{category} -> {detail['category']}", run_key)
        elif kind == "reorder":
            try:
                position = int(detail.get("position", 0))
            except (TypeError, ValueError):
                position = 0
            if position and position <= 3:
                lift_name.add(name, run_key)
                lift_category.add(category, run_key)
            elif position:
                drop_category.add(category, run_key)
        elif kind in ("promote", "missed_item"):
            lift_category.add(detail.get("category", "") or category, run_key)
            lift_domain.add(domain, run_key)
        elif kind == "action":
            team = ctx.get("team", "")
            (teams_yes if detail.get("status") == "accepted" else teams_no).add(team, run_key)
        elif kind in ("edit_sentence", "edit_title") and detail.get("before") and detail.get("after"):
            if len(style) < MAX_STYLE_EXAMPLES:
                style.append({"before": str(detail["before"])[:400], "after": str(detail["after"])[:400]})

    def strong(t: _Tally) -> list[dict]:
        return [{"value": v, "hits": n, "editions": e} for v, n, e in t.strong(cfg.min_hits, cfg.min_editions)]

    digest = {
        "digest_version": DIGEST_VERSION,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "reviewer change lists only",
        "editions": runs,
        "rule": f"a pattern needs {cfg.min_hits} accepted changes across {cfg.min_editions} editions",
        "counts": dict(sorted(counts.items())),
        "avoid": {"names": strong(drop_name), "categories": strong(drop_category), "sources": strong(drop_domain)},
        "prefer": {"names": strong(lift_name), "categories": strong(lift_category), "sources": strong(lift_domain)},
        "category_moves": strong(moves),
        "removal_reasons": strong(reasons),
        "actions": {"useful_teams": strong(teams_yes), "not_useful_teams": strong(teams_no)},
        "style": style,
    }
    digest["notes"] = _notes(digest, cfg)
    digest["max_boost"] = float(cfg.max_boost)
    digest["boosts"] = _boosts(digest, cfg)
    return digest


def _notes(digest: dict, cfg) -> list[str]:
    """Short rules of thumb, in the reviewer's own terms. These are what the writer step reads."""
    notes: list[str] = []
    for item in digest["removal_reasons"]:
        reason, hits = item["value"], item["hits"]
        if reason == "too long":
            notes.append(f"Cards were removed {hits} times as too long: keep what_happened to two sentences.")
        elif reason == "not relevant":
            notes.append(f"{hits} Cards were removed as not relevant: prefer items that change what a bank must do.")
        elif reason == "wrong date":
            notes.append(f"{hits} Cards were removed for a wrong date: use the Finding's own date text, nothing else.")
        elif reason == "wrong fact":
            notes.append(f"{hits} Cards were removed for a wrong fact: say only what a quote states.")
    for item in digest["avoid"]["names"][:4]:
        notes.append(f"The reviewer removed {item['hits']} Cards about {item['value']}: "
                     "include it only when it is clearly new.")
    for item in digest["prefer"]["categories"][:3]:
        notes.append(f"{item['value']} was moved up or added {item['hits']} times: cover it when the Findings allow.")
    for item in digest["category_moves"][:3]:
        notes.append(f"The reviewer moved Cards {item['value']} {item['hits']} times.")
    for item in digest["actions"]["not_useful_teams"][:2]:
        notes.append(f"Actions for {item['value']} were marked not useful {item['hits']} times.")
    return notes[:MAX_NOTES]


def _boosts(digest: dict, cfg) -> dict:
    """A capped nudge per name, category and source. Order only: never admission."""
    cap = float(cfg.max_boost)

    def side(items: list[dict], sign: float) -> dict:
        out = {}
        for item in items:
            step = min(cap, cap * item["hits"] / max(1, cfg.min_hits * 2))
            out[item["value"]] = round(sign * step, 3)
        return out

    boosts = {}
    for field in ("names", "categories", "sources"):
        merged = side(digest["prefer"][field], 1.0)
        for value, delta in side(digest["avoid"][field], -1.0).items():
            merged[value] = round(max(-cap, min(cap, merged.get(value, 0.0) + delta)), 3)
        boosts[field] = {k: v for k, v in merged.items() if v}
    return boosts


# ---- files ---------------------------------------------------------------------------------------

def preferences_path(settings) -> Path:
    return settings.learning_dir / PREFERENCES_NAME


def write(svc, digest: dict | None = None) -> dict[str, Path]:
    """Write the digest, a readable copy and the proposals for a person to apply by hand."""
    digest = digest if digest is not None else build(svc)
    settings = svc.settings
    settings.learning_dir.mkdir(parents=True, exist_ok=True)
    paths = {"preferences": preferences_path(settings),
             "readable": settings.learning_dir / READABLE_NAME,
             "proposals": settings.learning_dir / PROPOSALS_NAME}
    paths["preferences"].write_text(json.dumps(digest, indent=1, ensure_ascii=False), encoding="utf-8")
    paths["readable"].write_text(_readable(digest), encoding="utf-8")
    paths["proposals"].write_text(_proposals(svc, digest), encoding="utf-8")
    return paths


def load(settings) -> dict:
    """The digest as the writer step and the Finding order see it. Missing or damaged means no preferences."""
    if not settings.run.learning.enabled:
        return {}
    path = preferences_path(settings)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def for_writer(settings) -> dict:
    """The part of the digest the writer step is shown: rules of thumb and the reviewer's own edits."""
    return for_writer_view(load(settings))


def for_writer_view(digest: dict) -> dict:
    """The same, from a digest already in hand. Counts, boosts and reviewer names stay out of the prompt."""
    if not digest:
        return {}
    return {
        "source": "the reviewer's accepted changes to earlier Reports",
        "editions": digest.get("editions", []),
        "notes": digest.get("notes", []),
        "style_examples": digest.get("style", []),
        "prefer_categories": [x["value"] for x in digest.get("prefer", {}).get("categories", [])],
        "avoid_names": [x["value"] for x in digest.get("avoid", {}).get("names", [])],
        "not_useful_action_teams": [x["value"] for x in digest.get("actions", {}).get("not_useful_teams", [])],
    }


def finding_boost(digest: dict, name: str, category: str, domain: str) -> float:
    """The nudge for one Finding: its name, category and source together, never past the cap.

    Relevance runs 1 to 5, so a cap of 1 can reorder Findings of neighbouring relevance and no more. It
    cannot admit a Finding the gates kept out, and it cannot hide one they let through.
    """
    boosts = (digest or {}).get("boosts") or {}
    cap = abs(float((digest or {}).get("max_boost", 1.0) or 0.0))
    total = 0.0
    for field, value in (("names", name), ("categories", category), ("sources", domain)):
        if value:
            total += float((boosts.get(field) or {}).get(value, 0.0) or 0.0)
    return max(-cap, min(cap, total))


def _rows(title: str, items: list[dict]) -> str:
    if not items:
        return ""
    lines = "\n".join(f"- {i['value']} ({i['hits']} changes in {i['editions']} editions)" for i in items)
    return f"\n### {title}\n{lines}\n"


def _readable(digest: dict) -> str:
    out = [f"# What the reviews have taught\n",
           f"Built {digest.get('built_at', '')} from the reviewer's change lists only.\n",
           f"Editions read: {', '.join(digest.get('editions') or []) or 'none yet'}.\n",
           f"Rule: {digest.get('rule', '')}.\n"]
    if digest.get("notes"):
        out.append("\n## Shown to the writer\n" + "\n".join(f"- {n}" for n in digest["notes"]) + "\n")
    out.append("\n## Patterns\n")
    for title, key in (("Removed as not relevant: names", ("avoid", "names")),
                       ("Removed as not relevant: categories", ("avoid", "categories")),
                       ("Removed as not relevant: sources", ("avoid", "sources")),
                       ("Moved up or added: names", ("prefer", "names")),
                       ("Moved up or added: categories", ("prefer", "categories")),
                       ("Moved up or added: sources", ("prefer", "sources"))):
        out.append(_rows(title, digest.get(key[0], {}).get(key[1], [])))
    out.append(_rows("Category moves", digest.get("category_moves", [])))
    out.append(_rows("Reasons given for removal", digest.get("removal_reasons", [])))
    if digest.get("style"):
        out.append("\n## The reviewer's own edits\n")
        for ex in digest["style"]:
            out.append(f"- before: {ex['before']}\n  after:  {ex['after']}\n")
    if digest.get("counts"):
        out.append("\n## Changes read\n" + "\n".join(f"- {k}: {v}" for k, v in digest["counts"].items()) + "\n")
    return "".join(out)


def _proposals(svc, digest: dict) -> str:
    """Changes code will not make: they touch config a person owns."""
    from clari5.learning.sources import load_sources

    out = ["# Proposals from the reviews\n",
           "Code does not apply these. config/register.yaml, config/taxonomy.yaml and config/rules.yaml stay "
           "hand-edited.\n"]
    learned = load_sources(svc.settings)
    if learned:
        out.append("\n## Learned sources now watched\n")
        for s in learned:
            state = "retired to the rotating tier" if s.retired else "watched every week"
            out.append(f"- {s.domain} ({state}; added in {s.added_run or 'an earlier edition'} by "
                       f"{s.added_by or 'the reviewer'}; {s.removals} removals). Consider a proper entry in "
                       f"config/register.yaml.\n")
    retired = [s for s in learned if s.retired]
    if retired:
        out.append("\n## Consider removing\n")
        for s in retired:
            out.append(f"- {s.domain}: {s.removals} Cards from it were removed. Delete it from "
                       f"data/learning/review_sources.yaml to stop watching it.\n")
    if digest.get("category_moves"):
        out.append("\n## Category keywords to review (config/taxonomy.yaml)\n")
        for m in digest["category_moves"]:
            out.append(f"- Cards were moved {m['value']} {m['hits']} times.\n")
    if digest.get("avoid", {}).get("names"):
        out.append("\n## Names the reviewer keeps removing (config/register.yaml)\n")
        for item in digest["avoid"]["names"]:
            out.append(f"- {item['value']}: {item['hits']} removals in {item['editions']} editions. "
                       f"Consider moving it to tier 2.\n")
    if len(out) == 2:
        out.append("\nNothing to propose yet.\n")
    return "".join(out)
