import sqlite3
import threading
import time
from datetime import date

from clari5.doctext import DocumentText, TextSpan
from clari5.store import Store

from helpers import finding_row


def test_wal_and_tables(store):
    assert store.one("PRAGMA journal_mode")["journal_mode"] == "wal"
    names = {r["name"] for r in store.all("SELECT name FROM sqlite_master WHERE type IN ('table')")}
    for t in ("runs", "batches", "leads", "snapshots", "findings", "cards", "actions", "coverage", "editions",
              "feedback", "alerts", "findings_fts"):
        assert t in names


def test_run_lifecycle_and_usage(store):
    run = store.create_run("2026-12-20", date(2026, 12, 13), date(2026, 12, 20), "scheduler", {"rules": "v1"})
    assert run["state"] == "research" and run["window_start"] == "2026-12-13"
    store.add_usage("2026-12-20", kimi_tokens=1200, search_calls=2)
    usage = store.add_usage("2026-12-20", kimi_tokens=300)
    assert usage["kimi_tokens"] == 1500 and usage["search_calls"] == 2
    store.set_run_state("2026-12-20", "draft_ready", finished=True)
    assert store.last_successful_run("2026-12-27")["run_key"] == "2026-12-20"
    assert store.last_successful_run("2026-12-20") is None


def test_snapshot_named_by_hash_and_text(store):
    h = store.put_snapshot(b"<html>hi</html>", "https://a.org/x", "https://a.org/x", "text/html", "html", "a.org")
    assert len(h) == 64
    assert store.snapshot_path(h, ".html").exists()
    assert store.put_snapshot(b"<html>hi</html>", "https://a.org/y", "https://a.org/y", "text/html", "html", "a.org") == h
    store.set_text(h, DocumentText("hi", title="T", spans=[TextSpan(0, 2, None)]))
    assert store.get_text(h).text == "hi"
    assert store.get_snapshot(h)["title"] == "T"


def test_finding_ids_quotes_and_positions(store):
    fid = store.add_finding(finding_row())
    assert fid == "F1"
    f = store.get_finding(fid)
    assert f["quotes"][0]["page"] == "unknown"
    assert store.findings("2026-12-20", "to_writer")[0]["id"] == "F1"


def test_coverage_one_per_name(store):
    store.set_coverage("2026-12-20", "rbi", "found", "found", 3, 2)
    store.set_coverage("2026-12-20", "rbi", "unchanged", "nothing_new", 3, 3)
    cov = store.coverage("2026-12-20")
    assert len(cov) == 1 and cov[0]["coverage"] == "nothing_new"


def test_store_locked_for_a_moment_waits(tmp_path, clock):
    s = Store(tmp_path / "s.db", tmp_path / "snap", clock)
    other = sqlite3.connect(tmp_path / "s.db", timeout=5, isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")

    def release():
        time.sleep(1.0)
        other.execute("COMMIT")

    t = threading.Thread(target=release)
    t.start()
    s.log("2026-12-20", "write while locked")  # waits for the lock, then succeeds
    t.join()
    assert s.events("2026-12-20")[0]["message"] == "write while locked"
    other.close()
    s.close()


def test_search_not_reviewed_and_archive(store):
    f1 = store.add_finding(finding_row(run_key="2026-11-01", claim="UPI fraud rings target mule accounts"))
    f2 = store.add_finding(finding_row(run_key="2026-12-20", claim="New UPI fraud alert from NPCI"))
    store.upsert_edition("2026-11-01", archived=1, state="Archived")
    store.upsert_edition("2026-12-20")
    store.add_card({"id": "C1", "run_key": "2026-12-20", "position": 1, "category": "fraud_trends", "title": "t",
                    "sentences": [], "finding_ids": [f2], "state": "checked"})
    res = store.search("UPI fraud")
    assert [r["id"] for r in res] == [f2] and res[0]["reviewed"] is True
    res = store.search("UPI fraud", include_archive=True)
    assert {r["id"] for r in res} == {f1, f2}
    old = [r for r in res if r["id"] == f1][0]
    assert old["reviewed"] is False and old["archived"] is True
    store.search('"; DROP TABLE findings; --')  # quoted terms are safe
    assert store.one("SELECT count(*) AS n FROM findings")["n"] == 2


def test_search_active_window(store):
    store.add_finding(finding_row(run_key="2026-10-01", claim="mule account rules"))
    store.add_finding(finding_row(run_key="2026-12-20", claim="mule account rules updated"))
    assert len(store.search("mule", since_run_key="2026-11-19")) == 1


def test_source_takedown(store):
    h = store.put_snapshot(b"paid article", "https://www.risk.net/a", "https://www.risk.net/a", "text/html", "html", "risk.net")
    store.set_text(h, DocumentText("paid article"))
    keep = store.put_snapshot(b"rbi page", "https://rbi.org.in/a", "https://rbi.org.in/a", "text/html", "html", "rbi.org.in")
    fid = store.add_finding(finding_row(snapshot_hash=h))
    n = store.delete_source("www.risk.net", by="legal owner")
    assert n == 2
    assert not list(store.snapshot_path(h).parent.glob(h + "*"))
    assert store.snapshot_path(keep, ".html").exists()
    assert store.get_finding(fid)["source_removed"] is True
    assert store.get_text(h) is None
    assert store.one("SELECT * FROM takedowns")["domain"] == "risk.net"


def test_takedown_removes_quotes_from_search(store):
    h = store.put_snapshot(b"paid article", "https://www.risk.net/a", "https://www.risk.net/a", "text/html", "html", "risk.net")
    store.add_finding(finding_row(snapshot_hash=h, claim="plain claim", quotes=[{"text": "zebrafish secret", "snapshot": h}]))
    assert store.search("zebrafish")
    store.delete_source("risk.net", by="legal")
    assert not store.search("zebrafish")


def test_transaction_releases_lock_when_begin_fails(store):
    import threading
    store.db.execute("BEGIN")  # make the next BEGIN fail
    try:
        try:
            with store.transaction():
                pass
        except Exception:
            pass
    finally:
        store.db.execute("ROLLBACK")
    got = []
    t = threading.Thread(target=lambda: got.append(store._lock.acquire(timeout=1)))
    t.start(); t.join()
    assert got == [True]


def test_indexes_exist_for_lookup_keys(store):
    names = {r["name"] for r in store.all("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"ix_findings_snapshot", "ix_usage_run_model", "ix_dup_log_finding"} <= names


def test_set_url_state_keeps_earlier_fields(store):
    store.set_url_state("https://x.test/a", processed_run="2026-12-20")
    store.set_url_state("https://x.test/a", text_hash="abc")
    st = store.url_state("https://x.test/a")
    assert st["processed_run"] == "2026-12-20" and st["text_hash"] == "abc"
