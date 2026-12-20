"""The Store: SQLite (WAL, FTS5) plus snapshot files named by content hash."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from clari5.clock import Clock, SystemClock
from clari5.doctext import DocumentText

SCHEMA = Path(__file__).with_name("schema.sql")

JSON_COLS = {
    "usage", "notes", "prerun", "versions", "names", "record", "regions", "quotes", "number_texts", "numbers",
    "sources", "banner", "sentences", "filled", "finding_ids", "labels", "accounts", "compliance", "queries",
    "detail_json", "seen_items", "gate_report", "my_tags",
}
BOOL_COLS = {"date_uncertain", "vendor_claim", "analyst_view", "paid", "preview_only", "instruction_flag",
             "source_removed", "removed", "incomplete", "archived", "ok", "changed_since_last"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dump(v: Any) -> Any:
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, ensure_ascii=False, default=str)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, bool):
        return int(v)
    return v


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k, v in d.items():
        if k in JSON_COLS and isinstance(v, str):
            try:
                d[k] = json.loads(v)
            except json.JSONDecodeError:
                pass
        elif k in BOOL_COLS and v is not None:
            d[k] = bool(v)
    return d


class Store:
    def __init__(self, path: Path, snapshots_dir: Path, clock: Clock | None = None):
        self.path = Path(path)
        self.snapshots_dir = Path(snapshots_dir)
        self.clock = clock or SystemClock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, timeout=5.0, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA.read_text(encoding="utf-8"))
        self._migrate()

    # columns added after the first live run; CREATE TABLE IF NOT EXISTS does not add them to an old Store
    MIGRATIONS = {"url_state": {"processed_run": "TEXT", "text_hash": "TEXT", "refused_code": "TEXT",
                                "refused_at": "TEXT"}}

    def _migrate(self) -> None:
        for table, cols in self.MIGRATIONS.items():
            have = {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols.items():
                if col not in have:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")

    @classmethod
    def open(cls, settings, clock: Clock | None = None) -> "Store":
        return cls(settings.store_path, settings.snapshots_dir, clock)

    def close(self) -> None:
        self.db.close()

    # ---- low level ----------------------------------------------------------
    def now(self) -> str:
        return self.clock.now().isoformat(timespec="seconds")

    def x(self, sql: str, params: Iterable = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.db.execute(sql, tuple(_dump(p) for p in params))

    def all(self, sql: str, params: Iterable = ()) -> list[dict]:
        with self._lock:
            return [_row(r) for r in self.db.execute(sql, tuple(_dump(p) for p in params)).fetchall()]

    def one(self, sql: str, params: Iterable = ()) -> dict | None:
        with self._lock:
            return _row(self.db.execute(sql, tuple(_dump(p) for p in params)).fetchone())

    def insert(self, table: str, values: dict, replace: bool = False) -> int:
        cols = ", ".join(values)
        qs = ", ".join("?" for _ in values)
        verb = "INSERT OR REPLACE" if replace else "INSERT"
        return self.x(f"{verb} INTO {table} ({cols}) VALUES ({qs})", values.values()).lastrowid

    def update(self, table: str, key: dict, values: dict) -> None:
        sets = ", ".join(f"{k} = ?" for k in values)
        where = " AND ".join(f"{k} = ?" for k in key)
        self.x(f"UPDATE {table} SET {sets} WHERE {where}", [*values.values(), *key.values()])

    def transaction(self):
        store = self

        class _Tx:
            def __enter__(self_):
                store._lock.acquire()
                try:
                    store.db.execute("BEGIN IMMEDIATE")
                except BaseException:
                    store._lock.release()  # a failed BEGIN (e.g. database locked) must not keep the lock
                    raise
                return store

            def __exit__(self_, exc_type, exc, tb):
                try:
                    try:
                        store.db.execute("ROLLBACK" if exc_type else "COMMIT")
                    except BaseException:
                        if store.db.in_transaction:  # a failed COMMIT must not leave the shared connection mid-transaction
                            store.db.execute("ROLLBACK")
                        raise
                finally:
                    store._lock.release()
                return False

        return _Tx()

    def log(self, run_key: str, message: str, level: str = "info") -> None:
        self.insert("events", {"run_key": run_key, "level": level, "message": message, "at": self.now()})

    def events(self, run_key: str) -> list[dict]:
        return self.all("SELECT * FROM events WHERE run_key = ? ORDER BY id", [run_key])

    # ---- runs ----------------------------------------------------------------
    def get_run(self, run_key: str) -> dict | None:
        return self.one("SELECT * FROM runs WHERE run_key = ?", [run_key])

    def create_run(self, run_key: str, window_start: date, window_end: date, started_by: str, versions: dict) -> dict:
        self.insert("runs", {
            "run_key": run_key, "window_start": window_start, "window_end": window_end, "state": "research",
            "started_by": started_by, "started_at": self.now(), "versions": versions,
            "usage": {"kimi_tokens": 0, "kimi_calls": 0, "search_calls": 0, "fetches": 0, "claude_steps": 0},
        })
        return self.get_run(run_key)

    def set_run_state(self, run_key: str, state: str, finished: bool = False) -> None:
        vals: dict[str, Any] = {"state": state}
        if finished:
            vals["finished_at"] = self.now()
        self.update("runs", {"run_key": run_key}, vals)

    def merge_run_json(self, run_key: str, column: str, values: dict) -> dict:
        with self._lock:
            run = self.get_run(run_key)
            cur = dict(run[column] or {})
            cur.update(values)
            self.update("runs", {"run_key": run_key}, {column: cur})
            return cur

    def add_usage(self, run_key: str, **counts: int) -> dict:
        with self._lock:
            run = self.get_run(run_key)
            usage = dict(run["usage"] or {})
            for k, v in counts.items():
                usage[k] = usage.get(k, 0) + v
            self.update("runs", {"run_key": run_key}, {"usage": usage})
            return usage

    def last_successful_run(self, before: str) -> dict | None:
        return self.one(
            "SELECT * FROM runs WHERE run_key < ? AND state = 'draft_ready' ORDER BY run_key DESC LIMIT 1", [before]
        )

    def log_usage(self, run_key: str, kind: str, tokens_in: int = 0, tokens_out: int = 0, model: str = "",
                  prompt_version: str = "", detail: str = "") -> None:
        self.insert("usage_log", {"run_key": run_key, "kind": kind, "tokens_in": tokens_in, "tokens_out": tokens_out,
                                  "model": model, "prompt_version": prompt_version, "detail": detail, "at": self.now()})

    # ---- batches ---------------------------------------------------------------
    def add_batch(self, b: dict) -> None:
        self.insert("batches", {**b, "updated_at": self.now()}, replace=True)

    def batches(self, run_key: str) -> list[dict]:
        return self.all("SELECT * FROM batches WHERE run_key = ? ORDER BY pass, grp, seq", [run_key])

    def set_batch_state(self, batch_id: str, state: str, reason: str = "") -> None:
        self.update("batches", {"id": batch_id}, {"state": state, "reason": reason, "updated_at": self.now()})

    # ---- leads -----------------------------------------------------------------
    def add_lead(self, run_key: str, url: str, topic: str, confidence: str) -> int | None:
        try:
            return self.insert("leads", {"run_key": run_key, "url": url, "topic": topic, "confidence": confidence,
                                         "created_at": self.now()})
        except sqlite3.IntegrityError:
            return None

    def leads(self, run_key: str) -> list[dict]:
        return self.all("SELECT * FROM leads WHERE run_key = ? ORDER BY id", [run_key])

    # ---- snapshots ---------------------------------------------------------------
    def snapshot_path(self, h: str, ext: str = "") -> Path:
        return self.snapshots_dir / h[:2] / f"{h}{ext}"

    def put_snapshot(self, raw: bytes, url: str, final_url: str, content_type: str, kind: str, host: str) -> str:
        h = sha256_bytes(raw)
        ext = {"pdf": ".pdf", "html": ".html", "feed": ".xml", "json": ".json"}.get(kind, ".bin")
        path = self.snapshot_path(h, ext)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        with self._lock:  # check and insert as one step: six batch threads can store the same page
            if not self.one("SELECT hash FROM snapshots WHERE hash = ?", [h]):
                self.insert("snapshots", {"hash": h, "url": url, "final_url": final_url, "content_type": content_type,
                                          "kind": kind, "fetched_at": self.now(),
                                          "path": str(path.relative_to(self.snapshots_dir)), "host": host})
        return h

    def get_snapshot(self, h: str) -> dict | None:
        return self.one("SELECT * FROM snapshots WHERE hash = ?", [h])

    def read_snapshot(self, h: str) -> bytes:
        s = self.get_snapshot(h)
        return (self.snapshots_dir / s["path"]).read_bytes()

    def set_text(self, h: str, doc: DocumentText) -> None:
        p = self.snapshot_path(h, ".txt.json")
        p.parent.mkdir(parents=True, exist_ok=True)
        doc.save(p)
        self.update("snapshots", {"hash": h}, {"text_path": str(p.relative_to(self.snapshots_dir)), "title": doc.title})

    def get_text(self, h: str) -> DocumentText | None:
        s = self.get_snapshot(h)
        if not s or not s.get("text_path") or s.get("removed"):
            return None
        p = self.snapshots_dir / s["text_path"]
        return DocumentText.load(p) if p.exists() else None

    # ---- url state ---------------------------------------------------------------
    def url_state(self, url: str) -> dict | None:
        return self.one("SELECT * FROM url_state WHERE url = ?", [url])

    def set_url_state(self, url: str, **vals: Any) -> None:
        with self._lock:  # read-merge-write as one step so two threads do not lose each other's fields
            cur = self.url_state(url) or {"url": url, "seen_items": []}
            cur.update(vals)
            self.insert("url_state", cur, replace=True)

    def log_page(self, run_key: str, name_id: str, url: str, code: str, snapshot_hash: str | None = None,
                 detail: str = "") -> None:
        self.insert("pages", {"run_key": run_key, "name_id": name_id, "url": url, "result_code": code,
                              "snapshot_hash": snapshot_hash, "detail": detail, "at": self.now()})

    def pages(self, run_key: str, name_id: str | None = None) -> list[dict]:
        if name_id:
            return self.all("SELECT * FROM pages WHERE run_key = ? AND name_id = ? ORDER BY id", [run_key, name_id])
        return self.all("SELECT * FROM pages WHERE run_key = ? ORDER BY id", [run_key])

    # ---- findings ----------------------------------------------------------------
    def add_finding(self, f: dict) -> str:
        with self.transaction():
            seq = self.insert("findings", {**f, "id": None, "created_at": self.now()})
            fid = f"F{seq}"
            self.update("findings", {"seq": seq}, {"id": fid})
            quotes = " ".join(q["text"] for q in f.get("quotes", []))
            self.insert("findings_fts", {"id": fid, "name": f.get("name", ""), "title": f.get("title", ""),
                                         "claim": f.get("claim", ""), "quotes": quotes})
        return fid

    def get_finding(self, fid: str) -> dict | None:
        return self.one("SELECT * FROM findings WHERE id = ?", [fid])

    def findings(self, run_key: str, state: str | None = None) -> list[dict]:
        if state:
            return self.all("SELECT * FROM findings WHERE run_key = ? AND state = ? ORDER BY seq", [run_key, state])
        return self.all("SELECT * FROM findings WHERE run_key = ? ORDER BY seq", [run_key])

    def update_finding(self, fid: str, **vals: Any) -> None:
        self.update("findings", {"id": fid}, vals)

    def findings_for_dupes(self, name_id: str, since: str) -> list[dict]:
        return self.all(
            "SELECT * FROM findings WHERE name_id = ? AND created_at >= ? AND state != 'duplicate' ORDER BY seq",
            [name_id, since],
        )

    def add_dup_log(self, run_key: str, finding: str, other: str, kind: str, score: float) -> None:
        self.insert("dup_log", {"run_key": run_key, "finding": finding, "other": other, "kind": kind, "score": score})

    def search(self, query: str, since_run_key: str | None = None, include_archive: bool = False,
               limit: int = 50) -> list[dict]:
        """Key-word search over Findings. Items not on a checked Card are labelled Not reviewed."""
        terms = " ".join(f'"{t}"' for t in query.replace('"', " ").split() if t)
        if not terms:
            return []
        rows = self.all(
            "SELECT f.*, e.archived AS edition_archived FROM findings_fts s JOIN findings f ON f.id = s.id "
            "LEFT JOIN editions e ON e.run_key = f.run_key WHERE findings_fts MATCH ? ORDER BY f.seq DESC LIMIT ?",
            [terms, limit * 4],
        )
        out = []
        on_card = self.card_finding_ids()
        for r in rows:
            archived = bool(r.get("edition_archived"))
            if archived and not include_archive:
                continue
            if not archived and since_run_key and r["run_key"] < since_run_key:
                continue
            r["reviewed"] = r["id"] in on_card
            r["archived"] = archived
            out.append(r)
            if len(out) >= limit:
                break
        return out

    # ---- coverage ------------------------------------------------------------------
    def set_coverage(self, run_key: str, name_id: str, result_code: str, coverage: str, pages_tried: int = 0,
                     pages_read: int = 0, queries: list | None = None, detail: str = "") -> None:
        self.insert("coverage", {"run_key": run_key, "name_id": name_id, "result_code": result_code,
                                 "coverage": coverage, "pages_tried": pages_tried, "pages_read": pages_read,
                                 "queries": queries or [], "detail": detail}, replace=True)

    def coverage(self, run_key: str) -> list[dict]:
        return self.all("SELECT * FROM coverage WHERE run_key = ? ORDER BY name_id", [run_key])

    def coverage_for(self, run_key: str, name_id: str) -> dict | None:
        return self.one("SELECT * FROM coverage WHERE run_key = ? AND name_id = ?", [run_key, name_id])

    # ---- editions, cards, actions ------------------------------------------------------
    def get_edition(self, run_key: str) -> dict | None:
        return self.one("SELECT * FROM editions WHERE run_key = ?", [run_key])

    def upsert_edition(self, run_key: str, **vals: Any) -> dict:
        cur = self.get_edition(run_key)
        if cur is None:
            self.insert("editions", {"run_key": run_key, "state": "Draft", "created_at": self.now(),
                                     "updated_at": self.now(), **vals})
        else:
            self.update("editions", {"run_key": run_key}, {**vals, "updated_at": self.now()})
        return self.get_edition(run_key)

    def editions(self, include_archived: bool = True) -> list[dict]:
        sql = "SELECT * FROM editions" + ("" if include_archived else " WHERE archived = 0") + " ORDER BY run_key DESC"
        return self.all(sql)

    def add_card(self, card: dict) -> str:
        self.insert("cards", card, replace=True)
        return card["id"]

    def cards(self, run_key: str, include_removed: bool = False) -> list[dict]:
        sql = "SELECT * FROM cards WHERE run_key = ?" + ("" if include_removed else " AND state != 'removed'")
        return self.all(sql + " ORDER BY position", [run_key])

    def get_card(self, card_id: str) -> dict | None:
        return self.one("SELECT * FROM cards WHERE id = ?", [card_id])

    def update_card(self, card_id: str, **vals: Any) -> None:
        self.update("cards", {"id": card_id}, vals)

    def card_finding_ids(self, run_key: str | None = None) -> set[str]:
        rows = self.all("SELECT finding_ids FROM cards WHERE state = 'checked'" + (" AND run_key = ?" if run_key else ""),
                        [run_key] if run_key else [])
        return {fid for r in rows for fid in r["finding_ids"]}

    def add_action(self, run_key: str, card_id: str, text: str, team: str = "", priority: int = 3) -> int:
        return self.insert("actions", {"run_key": run_key, "card_id": card_id, "text": text, "team": team,
                                       "priority": priority})

    def actions(self, run_key: str) -> list[dict]:
        return self.all("SELECT a.* FROM actions a JOIN cards c ON c.id = a.card_id "
                        "WHERE a.run_key = ? AND c.state = 'checked' ORDER BY a.priority, c.position, a.id", [run_key])

    def update_action(self, action_id: int, **vals: Any) -> None:
        self.update("actions", {"id": action_id}, vals)

    def add_removed(self, run_key: str, card_id: str, sentence: str, reason: str) -> None:
        self.insert("removed_sentences", {"run_key": run_key, "card_id": card_id, "sentence": sentence, "reason": reason})

    def removed(self, run_key: str) -> list[dict]:
        return self.all("SELECT * FROM removed_sentences WHERE run_key = ? ORDER BY id", [run_key])

    def add_check(self, run_key: str, card_id: str, sentence: int, rnd: int, verdict: str, note: str = "") -> None:
        self.insert("checks", {"run_key": run_key, "card_id": card_id, "sentence": sentence, "round": rnd,
                               "verdict": verdict, "note": note})

    def checks(self, run_key: str) -> list[dict]:
        return self.all("SELECT * FROM checks WHERE run_key = ? ORDER BY id", [run_key])

    # ---- feedback and alerts -------------------------------------------------------------
    def add_feedback(self, run_key: str, change_type: str, card_id: str = "", reason: str = "", reviewer: str = "",
                     detail: dict | None = None) -> None:
        self.insert("feedback", {"run_key": run_key, "card_id": card_id, "change_type": change_type, "reason": reason,
                                 "reviewer": reviewer, "detail": json.dumps(detail or {}), "at": self.now()})

    def feedback(self, run_key: str | None = None) -> list[dict]:
        if run_key:
            return self.all("SELECT * FROM feedback WHERE run_key = ? ORDER BY id", [run_key])
        return self.all("SELECT * FROM feedback ORDER BY id")

    def add_alert(self, run_key: str, kind: str, message: str, channel: str, ok: bool) -> None:
        self.insert("alerts", {"run_key": run_key, "kind": kind, "message": message, "channel": channel, "ok": ok,
                               "at": self.now()})

    def alerts(self, run_key: str | None = None) -> list[dict]:
        if run_key is None:
            return self.all("SELECT * FROM alerts ORDER BY id")
        return self.all("SELECT * FROM alerts WHERE run_key = ? ORDER BY id", [run_key])

    # ---- legal takedown ----------------------------------------------------------------------
    def delete_source(self, domain: str, by: str = "") -> int:
        """Delete stored copies from one source domain. Findings stay, marked source removed."""
        domain = domain.lower().removeprefix("www.")
        snaps = self.all("SELECT * FROM snapshots WHERE removed = 0 AND (host = ? OR host LIKE ?)", [domain, f"%.{domain}"])
        files = 0
        with self.transaction():
            for s in snaps:
                for rel in (s["path"], s.get("text_path")):
                    if rel:
                        p = self.snapshots_dir / rel
                        if p.exists():
                            os.chmod(p, stat.S_IWRITE)
                            p.unlink()
                            files += 1
                self.update("snapshots", {"hash": s["hash"]}, {"removed": 1})
                self.x("UPDATE findings SET source_removed = 1 WHERE snapshot_hash = ?", [s["hash"]])
                # The quoted source text must stop being searchable too, not just the stored copy.
                self.x("UPDATE findings_fts SET quotes = '' WHERE id IN "
                       "(SELECT id FROM findings WHERE snapshot_hash = ?)", [s["hash"]])
            self.insert("takedowns", {"domain": domain, "files": files, "by": by, "at": self.now()})
        return files

    def lookback_since(self, days: int) -> str:
        return (self.clock.now() - timedelta(days=days)).isoformat(timespec="seconds")
