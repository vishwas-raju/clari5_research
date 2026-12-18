"""Headlines: one line per Finding in an edition, with its topic and link.

Kept in the Store's ``headlines`` table and in the Report data file, where the Headlines view
shows them as a table with a category filter.
"""

from __future__ import annotations

import csv
import io
import re

MAX_HEADLINE = 140


def one_line(text: str, limit: int = MAX_HEADLINE) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + "…"


def build(findings: list[dict], category_order: list[str]) -> list[dict]:
    """Headlines for the Findings shown in an edition.

    Duplicates and Findings flagged as instructions are left out. Order: category as in the menu,
    then newest first.
    """
    rank = {c: i for i, c in enumerate(category_order)}
    keep = [f for f in findings if f["state"] != "duplicate" and not f["instruction_flag"]]
    keep.sort(key=lambda f: str(f["event_date"] or f["published_date"] or ""), reverse=True)
    keep.sort(key=lambda f: rank.get(f["category"], len(rank)))
    return [{"n": n, "category": f["category"], "topic": f["name"], "headline": one_line(f["claim"] or f["title"]),
             "link": f["url"], "finding_id": f["id"]} for n, f in enumerate(keep, 1)]


def save(store, run_key: str, items: list[dict]) -> None:
    """Replace the run's rows in the headlines table."""
    with store.transaction():
        store.x("DELETE FROM headlines WHERE run_key = ?", [run_key])
        for h in items:
            store.insert("headlines", {"run_key": run_key, **h})


def rows(store, run_key: str | None = None, category: str | None = None) -> list[dict]:
    sql, params = "SELECT * FROM headlines WHERE 1 = 1", []
    if run_key:
        sql, params = sql + " AND run_key = ?", [*params, run_key]
    if category:
        sql, params = sql + " AND category = ?", [*params, category]
    return store.all(sql + " ORDER BY run_key, n", params)


def short_label(label: str) -> str:
    """Category label without the leading "Top": "Top Banks" -> "Banks"."""
    return re.sub(r"^Top\s+", "", label)


def to_markdown(items: list[dict], labels: dict[str, str]) -> str:
    def cell(s: str) -> str:
        return (s or "").replace("|", "\\|")

    out: list[str] = []
    for run_key in dict.fromkeys(r["run_key"] for r in items):
        part = [r for r in items if r["run_key"] == run_key]
        out += [f"# Headlines: {run_key} ({len(part)})\n", "| # | Category | Topic | Headline | Link |",
                "|---|---|---|---|---|"]
        out += [f"| {r['n']} | {short_label(labels.get(r['category'], r['category']))} | {cell(r['topic'])} | "
                f"{cell(r['headline'])} | {r['link']} |" for r in part]
        out.append("")
    return "\n".join(out)


def to_csv(items: list[dict], labels: dict[str, str]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["run_key", "n", "category", "topic", "headline", "link"])
    for r in items:
        w.writerow([r["run_key"], r["n"], short_label(labels.get(r["category"], r["category"])), r["topic"],
                    r["headline"], r["link"]])
    return buf.getvalue()
