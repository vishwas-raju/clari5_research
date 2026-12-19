# Database audit: Clari5

> Read-only database audit of the code as written, 2026-12-20. No database was connected, no migration was run, and no data was touched. Mode: full. Scope: Clari5_Intelligence/clari5.
> Self-contained: every finding cites the file and line it is about, so an agent holding only this report and the code can act on it. Written with dbauditor (auditor-suite 1.3.2).

## Snapshot

- Project: Clari5 (commit aaa1450 on main; the only uncommitted files are the audit reports themselves)
- Stack: Python 3.12, standard-library `sqlite3` (no ORM, no migration tool), SQLite in WAL mode with an FTS5 virtual table; schema in `Clari5_Intelligence/clari5/store/schema.sql`, applied on every open by `Store.__init__`. Engine version not pinned in the repo; SQLite 3.35 or later assumed (the version bundled with Python 3.12).
- Size and coverage: 51 source files (50 Python, 1 SQL), about 9,100 lines under `Clari5_Intelligence/clari5`; read exhaustively for every file that touches the Store (store, run, review, render, headlines, vault, archive, tools_server, fetch, extraction/tiers, run/budget, config, clock).
- Maturity and exposure: internal single-team tool. A scheduled weekly batch (run controller plus a Claude-driven MCP "evidence" server as a second process) writes one local SQLite file; one reviewer approves and publishes editions from the CLI. Not network-exposed; one tenant.
- Active dimensions: INTEGRITY, INDEX, QUERY, DBSEC, SCHEMA, CONSTRAINTS, TXN, TYPES, MIGRATION, SEARCH, SCALE
- Not applicable: none
- Not assessed: none
- Excluded: at user request, all dependencies and environments (.venv, site-packages, uv.lock and other lockfiles, __pycache__, .pytest_cache), the live database and data folders (data/, data-test-optionA/), vault/, .git/ internals, and Clari5_Intelligence/.claude/skills/research1/. Dependency and driver-version checks: Excluded at user request. Tests (Clari5_Intelligence/tests) were not read.

## Map

Twenty tables plus `findings_fts`. The spine is `runs` (PK `run_key`, the Sunday date) -> `batches`, `leads`, `pages`, `coverage`, `findings` (PK `seq`, unique text `id` "F<seq>") -> `cards` (PK text id) -> `actions`, `checks`, `removed_sentences`; `editions` (PK `run_key`) and `headlines` (rebuilt per edition). `findings.snapshot_hash` points at `snapshots.hash` (content-addressed files on disk); `url_state` is per-URL fetch memory; `vault_notes` holds what the user typed in Obsidian. Every link is app-only: the DDL declares no foreign key at all, although the connection turns on `PRAGMA foreign_keys=ON` (`Clari5_Intelligence/clari5/store/__init__.py:70`). The card-to-finding link is a JSON list in `cards.finding_ids` (`Clari5_Intelligence/clari5/store/schema.sql:168`).

Write paths: one shared connection per process, guarded by an in-process `RLock` (`Clari5_Intelligence/clari5/store/__init__.py:65-66`); two processes write (controller and the MCP tools server, `Clari5_Intelligence/clari5/tools_server/__main__.py:100`). Only two explicit transactions exist: `add_finding` (row, id update, FTS insert; `Clari5_Intelligence/clari5/store/__init__.py:267`) and `headlines.save` (`Clari5_Intelligence/clari5/headlines.py:41`). Everything else is autocommit single statements, including multi-step helpers (`put_snapshot`, `set_url_state`, `upsert_edition`). Research runs 6 batch threads (`Clari5_Intelligence/config/run.yaml:16`). No money is stored; LLM spend is derived in memory from token counts in `usage_log` (`Clari5_Intelligence/clari5/extraction/tiers.py:66-68`).

Growth-bearing tables: `pages`, `events`, `usage_log`, `dup_log`, `findings`, `findings_fts`, `snapshots` (and the snapshot files); nothing is ever purged (`Clari5_Intelligence/clari5/archive/__init__.py:4`). Search surface: `findings_fts` (FTS5) written only inside `add_finding` and queried by `Store.search` (`Clari5_Intelligence/clari5/store/__init__.py:302`); the Obsidian `vaultsearch` module searches vault files, not the Store.

Flows traced: (1) extraction: `_process_candidate` -> `process_document` -> `store.add_finding` in BEGIN IMMEDIATE (`Clari5_Intelligence/clari5/run/extract_step.py:130`), then a separate autocommit read-modify-write of the duplicate's `sources` (`Clari5_Intelligence/clari5/run/extract_step.py:145-147`). (2) legal takedown: `delete_source` deletes snapshot files and flags rows, but quotes stay in `findings.quotes`, `findings_fts`, and `headlines` (`Clari5_Intelligence/clari5/store/__init__.py:416-432`). (3) reviewer change list: `apply_changes` writes each change immediately, calls the checker model, then rolls back rejected edits by hand, with no transaction and the version bumped only at the end (`Clari5_Intelligence/clari5/review/__init__.py:264-361`).

## Overall score

<!-- BEGIN GENERATED: score (score.sh --write fills this block; do not edit it by hand) -->
**Overall: 97/100, Grade A (exemplary)**

| Dimension | Score | Grade | Weight | Critical | High | Medium | Low | Suspected |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| INTEGRITY Referential Integrity and Relationships | 97 | A | 14.0% | 0 | 0 | 1 | 0 | 0 |
| INDEX Indexing Strategy | 99 | A | 13.0% | 0 | 0 | 0 | 1 | 0 |
| QUERY Query Performance and Access Patterns | 98 | A | 12.0% | 0 | 0 | 0 | 2 | 0 |
| DBSEC Security and Data Protection at the Database Layer | 100 | A | 12.0% | 0 | 0 | 0 | 0 | 0 |
| SCHEMA Schema Design and Data Modeling | 94 | A | 11.0% | 0 | 0 | 2 | 0 | 0 |
| CONSTRAINTS Constraints and Data Validation | 99 | A | 10.0% | 0 | 0 | 0 | 1 | 0 |
| TXN Transactions, Concurrency and Consistency | 90 | A | 9.0% | 0 | 0 | 3 | 1 | 0 |
| TYPES Data Types and Storage Efficiency | 100 | A | 7.0% | 0 | 0 | 0 | 0 | 0 |
| MIGRATION Migrations and Schema Evolution | 97 | A | 6.0% | 0 | 0 | 1 | 0 | 0 |
| SEARCH Search and Text Retrieval | 96 | A | 4.0% | 0 | 0 | 1 | 1 | 0 |
| SCALE Scalability, Growth and Operations | 96 | A | 2.0% | 0 | 0 | 1 | 1 | 0 |
| **Overall** | **97** | **A** | 100% | 0 | 0 | 9 | 7 | 0 |

Caps applied: none.
Findings: Critical 0, High 0, Medium 9, Low 7 (Suspected, not yet confirmed: 0).
Computed by score.sh from the findings below (rules: references/protocol.md, Scoring).
<!-- END GENERATED: score -->

Verdict: A small, cleanly parameterized SQLite store with no Critical or High defects, but its guarantees live in Python rather than in the schema: no foreign keys or CHECKs, a JSON list for the Card-to-Finding link, and only two real transactions. The concrete risks are concurrency in the 6-thread research run (a lock leak in `Store.transaction()`, check-then-insert races), a non-atomic reviewer change list, a legal takedown that leaves quotes searchable, and no versioned migrations or backup for the evidence store. The high score reflects the scale and exposure, not a strong schema.

Calibration: an internal, single-tenant weekly batch tool on one local SQLite file (WAL, two writer processes, 6 worker threads), storing public web text and no money or personal data; assumed volume thousands of rows a week, so index and growth findings are Low and integrity gaps Medium.

## What to fix first

<!-- BEGIN GENERATED: fix-first (score.sh --write) -->
No Critical or High findings are confirmed or likely. Start with the Schedule bucket under Remediation plan, and confirm the Verify first items.
<!-- END GENERATED: fix-first -->

## Strengths (preserve these)

- Every value reaches SQL as a bound parameter through one choke point (`Clari5_Intelligence/clari5/store/__init__.py:96-98`); dynamic identifiers come only from code constants.
- WAL mode and a 5 second `busy_timeout` on every connection (`Clari5_Intelligence/clari5/store/__init__.py:68-69`), the right setup for two writer processes.
- Finding creation is atomic: row, id, and FTS entry in one `BEGIN IMMEDIATE` transaction (`Clari5_Intelligence/clari5/store/__init__.py:267-273`).
- Headlines are replaced atomically per run (`Clari5_Intelligence/clari5/headlines.py:41-44`).
- Lead deduplication is enforced by `UNIQUE(run_key, url)` and the violation is handled as "already stored" (`Clari5_Intelligence/clari5/store/schema.sql:41`, `Clari5_Intelligence/clari5/store/__init__.py:203`).
- Every table has a primary key, and SQLite `INTEGER PRIMARY KEY` keys are 64-bit (`Clari5_Intelligence/clari5/store/schema.sql:85`).
- The duplicate lookup has an index shaped to it, `(name_id, created_at)` (`Clari5_Intelligence/clari5/store/schema.sql:129`).
- FTS5 input is phrase-quoted per term with embedded quotes stripped, so user text cannot inject FTS syntax (`Clari5_Intelligence/clari5/store/__init__.py:299`).

## Systemic patterns (root causes)

- SYS-1: the Store's helpers compose several autocommit statements and rely on an in-process lock instead of database transactions, so multi-step writes are neither atomic nor safe across the 6 worker threads and the second process. Members: TXN-001, TXN-002, TXN-003. Root fix: make `Store.transaction()` exception-safe and route every multi-statement helper (`put_snapshot`, `set_url_state`, `upsert_edition`, `add_card` plus actions, change-list application) through it, using `INSERT ... ON CONFLICT DO UPDATE` instead of read-then-replace.
- SYS-2: the schema states its invariants only in SQL comments and Python code (no foreign keys, no CHECKs, JSON lists for relations), and there is no versioned migration path to add them later. Members: INTEGRITY-001, SCHEMA-001, SCHEMA-002, CONSTRAINTS-001, MIGRATION-001. Root fix: introduce `PRAGMA user_version` migrations, then add foreign keys, CHECKs, and a `card_findings` junction table in one table-rebuild migration.

## Findings

### [TXN-001] Store.transaction() leaks the store lock when BEGIN IMMEDIATE fails, and leaves the shared connection mid-transaction when COMMIT fails
- Severity: Medium | Confidence: Likely | Effort: S | Dimension: TXN
- Location: `Clari5_Intelligence/clari5/store/__init__.py:124` (also `Clari5_Intelligence/clari5/store/__init__.py:128-132`)
- Evidence: `__enter__` runs `store._lock.acquire()` and then `store.db.execute("BEGIN IMMEDIATE")`; if BEGIN raises (`database is locked` after the 5 s busy timeout while the tools-server process holds the write lock), Python never calls `__exit__`, so the RLock stays held. In `__exit__`, a failing `COMMIT` raises after `finally` releases the lock, leaving the one shared connection inside an open transaction.
- Impact: with 6 research threads sharing one connection, every other thread blocks forever on `self._lock` at its next Store call and the weekly run hangs until the cut-off; after a failed COMMIT, later autocommit writes from other threads silently join the dangling transaction and the next `add_finding` fails with "cannot start a transaction within a transaction". Assumes cross-process lock contention actually reaches the busy timeout, which the code cannot show.
- Recommendation: in `__enter__`, wrap the BEGIN in `try: ... except: store._lock.release(); raise`; in `__exit__`, on COMMIT failure issue `ROLLBACK` (guarded by `store.db.in_transaction`) before releasing the lock. Consider a longer busy timeout for BEGIN IMMEDIATE.
- Verify the fix: a test that holds a write lock from a second connection, calls `store.add_finding` (expects OperationalError), then calls `store.log` from another thread and sees it complete; `store.db.in_transaction` is False after a forced COMMIT failure.
- References: CWE-667
- Related: SYS-1

### [TXN-002] put_snapshot and set_url_state check then write without holding the lock, under 6 concurrent batch workers
- Severity: Medium | Confidence: Likely | Effort: S | Dimension: TXN
- Location: `Clari5_Intelligence/clari5/store/__init__.py:220` (also `Clari5_Intelligence/clari5/store/__init__.py:250-253`, `Clari5_Intelligence/config/run.yaml:16`)
- Evidence: `put_snapshot` runs `if not self.one("SELECT hash FROM snapshots WHERE hash = ?", [h]):` and then a plain `INSERT` as two separately locked calls; `set_url_state` reads the row, merges in Python, and writes it back with `INSERT OR REPLACE`. Research runs `batches: 6` worker threads, and two register names can share a URL (regulator listing pages, KEV, OpenAlex).
- Impact: two threads storing the same page bytes both pass the check, the second `INSERT` raises `sqlite3.IntegrityError`, which nothing in `_run_batch` catches (only `CapReached`), so the batch thread fails and `pool.map` re-raises it into the run; two threads updating the same URL lose one update (for example `processed_run`/`text_hash`, so the page is re-extracted and paid for next week).
- Recommendation: make `put_snapshot` use `INSERT OR IGNORE INTO snapshots ...`; make `set_url_state` a single `INSERT INTO url_state (url, ...) VALUES (...) ON CONFLICT(url) DO UPDATE SET col = excluded.col` that writes only the columns passed in.
- Verify the fix: a test with two threads calling `put_snapshot` on the same bytes and two calling `set_url_state` on one URL with different fields ends with one snapshot row and both fields set.
- References: CWE-362
- Related: SYS-1

### [TXN-003] Reviewer change lists are applied change by change with no transaction, and a replay after a failure promotes the same Finding twice
- Severity: Medium | Confidence: Likely | Effort: M | Dimension: TXN
- Location: `Clari5_Intelligence/clari5/review/__init__.py:264` (also `Clari5_Intelligence/clari5/review/__init__.py:325`, `Clari5_Intelligence/clari5/review/__init__.py:361`)
- Evidence: `for ch in change_list["changes"]:` writes each change at once (`update_card`, `_promote`, `update_action`), then `_check_pending` calls the checker model and undoes rejected edits by hand; the edition version is bumped only at the end with `store.upsert_edition(key, state="Draft", version=version)`. The promote guard rejects only `f["state"] in ("on_card", "duplicate")`, not `promoted`.
- Impact: an exception or crash mid-list (checker failure, model timeout, a bad `int(...)` in a change) leaves some changes applied, reviewer sentences unchecked, and the version unchanged, so the same change list is accepted again: removals repeat harmlessly but each `promote` creates a second Card for the same Finding. Medium rather than High because one reviewer applies lists by hand and a failure is needed mid-list.
- Recommendation: validate the whole list first; apply the database changes in one `store.transaction()` and commit before the checker call; record the applied change-list (run_key, edition_version) in a table with a UNIQUE key so a replay is refused; add `"promoted"` to the promote guard at line 325.
- Verify the fix: a test that makes `run_checker` raise after a promote, then re-applies the same list, finds exactly one Card per promoted Finding and a clear "already applied" error.
- References: none
- Related: SYS-1

### [SEARCH-001] Legal takedown deletes snapshot files but leaves the source's quotes searchable in findings_fts, findings.quotes, and headlines
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: SEARCH
- Location: `Clari5_Intelligence/clari5/store/__init__.py:430` (also `Clari5_Intelligence/clari5/store/__init__.py:302-305`, `Clari5_Intelligence/clari5/store/__init__.py:272`)
- Evidence: `delete_source` only runs `self.x("UPDATE findings SET source_removed = 1 WHERE snapshot_hash = ?", [s["hash"]])`; the verbatim quotes written to `findings_fts` at line 272 and to `findings.quotes` stay, `headlines` keeps the link and claim until the next render, and `Store.search` (`SELECT f.*, e.archived ... WHERE findings_fts MATCH ?`) never filters `source_removed`.
- Impact: after `clari5 delete-source example.com`, `clari5 search` still returns that outlet's quoted text and URL, so the takedown removes the files but not the copied content (the vault export, by contrast, excludes such rows at `Clari5_Intelligence/clari5/vault/__init__.py:208`).
- Recommendation: in `delete_source`, inside one transaction, `DELETE FROM findings_fts WHERE id IN (SELECT id FROM findings WHERE snapshot_hash = ?)`, clear or redact `findings.quotes` text for those rows, and `DELETE FROM headlines WHERE finding_id IN (...)`; add `AND f.source_removed = 0` to the search query.
- Verify the fix: a test stores a Finding from `example.com`, runs `delete_source("example.com")`, and `store.search` on a word from its quote returns nothing.
- References: none
- Related: none

### [INTEGRITY-001] No foreign key exists anywhere in schema.sql, although every connection enables PRAGMA foreign_keys
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: INTEGRITY
- Location: `Clari5_Intelligence/clari5/store/schema.sql:191` (also `Clari5_Intelligence/clari5/store/schema.sql:98`, `Clari5_Intelligence/clari5/store/schema.sql:289`, `Clari5_Intelligence/clari5/store/__init__.py:70`)
- Evidence: reference columns such as `actions.card_id` (`card_id   TEXT NOT NULL,`), `checks.card_id`, `findings.run_key`, `findings.snapshot_hash`, `cards.run_key`, and `headlines.finding_id` are plain TEXT with no `REFERENCES`; the connection runs `PRAGMA foreign_keys=ON`, which therefore enforces nothing.
- Impact: any bug, the second writer process, or a manual SQL fix can create actions for a missing Card, Findings for an unknown run, or headlines for a missing Finding, and nothing detects it; today no code hard-deletes a parent, which is why this is Medium and not High.
- Recommendation: add foreign keys in a versioned migration (MIGRATION-001). SQLite cannot `ALTER TABLE ADD CONSTRAINT`, so rebuild each child table: create the new table with `REFERENCES runs(run_key) ON DELETE RESTRICT` (and `cards(id)`, `findings(id)`, `snapshots(hash)`), copy rows, drop, rename, then run `PRAGMA foreign_key_check`.
- Verify the fix: `PRAGMA foreign_key_check;` returns no rows, and inserting an `actions` row for an unknown `card_id` fails.
- References: SQL Antipatterns "Keyless Entry"; SQLite docs, Foreign Key Support
- Related: SYS-2

### [SCHEMA-001] The Card-to-Finding relation is a JSON list in cards.finding_ids, re-parsed across all cards on every render and search
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: SCHEMA
- Location: `Clari5_Intelligence/clari5/store/schema.sql:168` (also `Clari5_Intelligence/clari5/store/__init__.py:366-369`, `Clari5_Intelligence/clari5/render/__init__.py:323-325`)
- Evidence: `finding_ids    TEXT NOT NULL,` holds a JSON array; `card_finding_ids` loads every checked card across all runs and unpacks it in Python on each `Store.search`, and `mark_changed_since_last` does the same for all earlier editions on every render.
- Impact: no foreign key or index can apply to the link, a Finding cannot be asked "which Cards cite me" in SQL, and the cost of search and render grows with every past edition.
- Recommendation: add `card_findings(card_id TEXT REFERENCES cards(id), finding_id TEXT REFERENCES findings(id), PRIMARY KEY (card_id, finding_id))` with an index on `finding_id`, backfill it from the JSON with `json_each`, write it in `add_card`, and query it with joins.
- Verify the fix: `Store.search` and `mark_changed_since_last` issue one join query each, and no code calls `json.loads` on `finding_ids`.
- References: SQL Antipatterns "Jaywalking"
- Related: SYS-2

### [SCHEMA-002] State columns are free text whose allowed values live only in SQL comments, and the code already writes values the comments omit
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: SCHEMA
- Location: `Clari5_Intelligence/clari5/store/schema.sql:120` (also `Clari5_Intelligence/clari5/store/schema.sql:146`, `Clari5_Intelligence/clari5/review/__init__.py:182`)
- Evidence: `findings.state` is `TEXT NOT NULL` documented as `-- to_writer | store_only | on_card | duplicate`, yet `_promote` writes `store.update_finding(fid, state="promoted")` and `_read_missed_link` filters on `"rejected"`; `editions.state`, `runs.state`, `batches.state`, and `cards.state` have no CHECK either.
- Impact: a typo or new state (for example `"Promoted"`) is stored silently and the Finding drops out of `_writer_findings` and the edition, with no database error; the comments already disagree with the code.
- Recommendation: add `CHECK (state IN ('to_writer','store_only','on_card','duplicate','promoted'))` and equivalents for editions, runs, batches, cards, and leads in the table rebuild of INTEGRITY-001, after a `SELECT DISTINCT state` on the live file confirms the real value set.
- Verify the fix: inserting a Finding with `state='Promoted'` fails with a CHECK constraint error.
- References: SQL Antipatterns "31 Flavors"
- Related: SYS-2

### [MIGRATION-001] Schema evolution is a re-run of schema.sql plus a hand-kept column dictionary, with no schema version and a DROP TABLE run on every open
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: MIGRATION
- Location: `Clari5_Intelligence/clari5/store/__init__.py:71` (also `Clari5_Intelligence/clari5/store/__init__.py:75-83`, `Clari5_Intelligence/clari5/store/schema.sql:281`)
- Evidence: every `Store` open runs `self.db.executescript(SCHEMA.read_text(encoding="utf-8"))` (all `CREATE ... IF NOT EXISTS`) and then `_migrate`, which can only `ALTER TABLE ... ADD COLUMN` for entries in `MIGRATIONS`; schema.sql also contains `DROP TABLE IF EXISTS review_list;`. No `PRAGMA user_version` or migrations table exists.
- Impact: any change to an existing table (a new index on an existing column aside, a CHECK, a foreign key, a type or default change) silently never reaches the live `store.db`, so code and the real schema drift with no way to detect it; the DROP runs on every start of both processes, so any future table of that name is destroyed.
- Recommendation: number migrations and gate them on `PRAGMA user_version` (read it, apply each pending step in one transaction, set the new version); move `DROP TABLE review_list` into a one-time step; take a file copy of `store.db` before each migration.
- Verify the fix: opening an old store applies only pending steps and `PRAGMA user_version` equals the latest number; a test opening a fixture store from the previous version passes.
- References: Refactoring Databases (Ambler and Sadalage)
- Related: SYS-2

### [SCALE-001] No backup exists for store.db, and the default data folder sits inside this OneDrive-synced checkout
- Severity: Medium | Confidence: Likely | Effort: S | Dimension: SCALE
- Location: `Clari5_Intelligence/clari5/config.py:81` (also `Clari5_Intelligence/README.md:213`, `Clari5_Intelligence/README.md:37`)
- Evidence: `data_dir: str = "../data"` resolves to the repository's `data/` folder, which in this checkout is under `OneDrive\Desktop`; the README lists backup among "Open items" and expects the project under `C:\Projects\Clari5\`. No code copies or checkpoints the database.
- Impact: `store.db` is the only evidence trail behind published editions (Findings, quotes, approvals); a disk loss or a sync client copying the main file without its `-wal` file loses or corrupts it with no restore point. Assumes OneDrive Known Folder sync covers the Desktop, which the code cannot show.
- Recommendation: set `CLARI5_DATA_DIR` (or `run.yaml` `data_dir`) to a non-synced local path, and add a weekly `archive`-step backup using `sqlite3.Connection.backup()` (or `VACUUM INTO`) to a dated file kept outside the data folder.
- Verify the fix: after the scheduled archive step, a dated backup file exists and `PRAGMA integrity_check` on it returns `ok`.
- References: SQLite docs, How To Corrupt An SQLite Database File; SQLite Online Backup API
- Related: none

### [TXN-004] ctx.batch_id is a shared field set per candidate by 6 threads, so findings.batch_id records the wrong batch
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: TXN
- Location: `Clari5_Intelligence/clari5/run/controller.py:423` (also `Clari5_Intelligence/clari5/run/extract_step.py:131`)
- Evidence: `ctx.batch_id = batch_id` writes the one `ExtractContext` shared by all batch threads, and `process_document` reads `ctx.batch_id` after a slow model call when it stores the Finding.
- Impact: Findings carry the batch id of whichever thread wrote last; nothing reads `batch_id` today, so the damage is limited to wrong audit data.
- Recommendation: pass `batch_id` as an argument to `process_document` (or copy the context per call with `dataclasses.replace(ctx, batch_id=batch_id)`).
- Verify the fix: a test with 2 workers and 2 batches finds every Finding's `batch_id` matching the batch of its `name_id`.
- References: CWE-362
- Related: none

### [INDEX-001] Reference columns used as lookup keys on growing tables have no index: dup_log.finding, usage_log (run_key, model), findings.snapshot_hash
- Severity: Low | Confidence: Likely | Effort: S | Dimension: INDEX
- Location: `Clari5_Intelligence/clari5/render/__init__.py:329` (also `Clari5_Intelligence/clari5/extraction/tiers.py:66-67`, `Clari5_Intelligence/clari5/store/__init__.py:430`, `Clari5_Intelligence/clari5/store/schema.sql:135`)
- Evidence: `SELECT other FROM dup_log WHERE finding = ?` runs once per cited Finding, `usage_log` is summed `WHERE run_key = ? AND model = ?` at each run start, and `delete_source` updates `findings` by `snapshot_hash`; none of these columns starts an index.
- Impact: each lookup scans a table that grows every week and is never purged; at a few thousand rows a week this stays fast for a long time, hence Low.
- Recommendation: `CREATE INDEX IF NOT EXISTS ix_dup_log_finding ON dup_log(finding);`, `CREATE INDEX IF NOT EXISTS ix_usage_run_model ON usage_log(run_key, model);`, `CREATE INDEX IF NOT EXISTS ix_findings_snapshot ON findings(snapshot_hash);` in schema.sql (SQLite builds them on open; the tables are small enough that the brief write lock is harmless).
- Verify the fix: `EXPLAIN QUERY PLAN` for each query shows `SEARCH ... USING INDEX`.
- References: Use The Index, Luke
- Related: QUERY-001

### [QUERY-001] mark_changed_since_last runs one dup_log query per cited Finding and loads every earlier checked card
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: QUERY
- Location: `Clari5_Intelligence/clari5/render/__init__.py:323` (also `Clari5_Intelligence/clari5/render/__init__.py:328-331`)
- Evidence: `for row in svc.store.all("SELECT finding_ids FROM cards WHERE run_key < ? AND state = 'checked'", [run_key]):` reads all past editions' cards, then a nested loop queries `dup_log` once per Finding id and updates each card separately.
- Impact: render cost grows with the archive and the card count (up to 10 Finding ids per card); small today, but it runs on every draft and every applied change list.
- Recommendation: one query: `SELECT DISTINCT other FROM dup_log WHERE finding IN (...)` for the run's Finding ids, and after SCHEMA-001 an `EXISTS` join against `card_findings` of earlier runs.
- Verify the fix: a query counter in a render test shows a constant number of Store calls as cards grow.
- References: Rails guides, Eager Loading Associations (the N+1 pattern)
- Related: INDEX-001, SCHEMA-001

### [QUERY-002] Every draft render exports all Findings of all time to the vault with SELECT *
- Severity: Low | Confidence: Confirmed | Effort: M | Dimension: QUERY
- Location: `Clari5_Intelligence/clari5/vault/__init__.py:208` (also `Clari5_Intelligence/clari5/render/__init__.py:312-314`)
- Evidence: `_exported` runs `SELECT * FROM findings WHERE state != 'duplicate' AND source_removed = 0` with no run filter or limit, including the JSON `quotes` and `numbers` columns, and `render_draft` calls `export_vault(svc)` each time.
- Impact: memory and time of each export grow linearly with every edition ever produced; harmless at current volume, a slowdown after a year or two of weekly runs.
- Recommendation: export only Findings whose `run_key` changed since the last export (track it in a small table or `vault_notes`), and select the columns the note writer uses.
- Verify the fix: a second export with no new run touches zero Finding rows.
- References: Use The Index, Luke, "Partial Results"
- Related: none

### [CONSTRAINTS-001] No CHECK constraint exists in the schema: boolean flags, relevance, ranks, and priorities accept any value
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: CONSTRAINTS
- Location: `Clari5_Intelligence/clari5/store/schema.sql:103` (also `Clari5_Intelligence/clari5/store/schema.sql:109-116`, `Clari5_Intelligence/clari5/store/schema.sql:196`)
- Evidence: `date_uncertain   INTEGER NOT NULL DEFAULT 0,` and eight more 0/1 flags, `source_rank`, `relevance`, and `actions.priority` are bare INTEGER; `_row` turns any non-zero into True (`Clari5_Intelligence/clari5/store/__init__.py:53-54`).
- Impact: a wrong value from a manual fix or a future writer (for example `relevance = 50` on a 0-5 scale) is stored and sorts first in `list_findings`; with one code writer today the risk is small.
- Recommendation: in the INTEGRITY-001 table rebuild add `CHECK (date_uncertain IN (0,1))` for each flag and range checks such as `CHECK (source_rank BETWEEN 1 AND 5)` matching `config/rules.yaml`.
- Verify the fix: inserting `relevance = 50` or `paid = 2` fails with a CHECK constraint error.
- References: SQLite docs, CREATE TABLE (CHECK constraints)
- Related: SYS-2

### [SEARCH-002] Findings search orders FTS5 matches by insertion order, not relevance
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: SEARCH
- Location: `Clari5_Intelligence/clari5/store/__init__.py:304`
- Evidence: the query ends `ORDER BY f.seq DESC LIMIT ?` and never uses FTS5 `bm25(findings_fts)` or `rank`; it also fetches `limit * 4` rows and filters archive and date in Python.
- Impact: a search for a regulator name returns the newest 50 mentions rather than the Findings most about it; Low because the search is an internal recency-scoped lookup and recency may be intended.
- Recommendation: `ORDER BY bm25(findings_fts, 0, 2.0, 3.0, 1.0, 1.0), f.seq DESC` (weights for name, title, claim, quotes), and push the archive and `run_key >= ?` filters into SQL.
- Verify the fix: a test with one Finding mentioning a term in its title and an older one mentioning it once in a quote returns the title match first.
- References: SQLite docs, FTS5 (bm25)
- Related: none

### [SCALE-002] events, usage_log, pages, and dup_log only grow; no retention exists
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: SCALE
- Location: `Clari5_Intelligence/clari5/store/schema.sql:263` (also `Clari5_Intelligence/clari5/store/schema.sql:251`, `Clari5_Intelligence/clari5/archive/__init__.py:4`)
- Evidence: `CREATE TABLE IF NOT EXISTS events (` and the other log tables have no purge anywhere; the archive module states editions move but "Nothing is deleted".
- Impact: the file and its backups grow every week with operational logs that have no use after an edition is published; at weekly volume this takes years to matter, hence Low.
- Recommendation: document a retention window (for example 180 days for `events`, `pages`, and `usage_log` of published runs) and delete in the weekly archive step, then `PRAGMA incremental_vacuum` or a periodic `VACUUM`.
- Verify the fix: after the archive step, `SELECT min(at) FROM events` is within the window.
- References: none
- Related: none

## Dimension notes

### INTEGRITY: Referential Integrity and Relationships
- Checked: INTEGRITY-R1, INTEGRITY-R2, INTEGRITY-R3, INTEGRITY-R4, INTEGRITY-R5, INTEGRITY-R6, INTEGRITY-R7, INTEGRITY-R8
- Note: INTEGRITY-001 (no foreign keys while the pragma is on; R1 and R3 are one defect). No cascades, no hard deletes of parents (only `headlines` and `vault_notes` rows), no soft-delete parents, no cross-service keys.

### INDEX: Indexing Strategy
- Checked: INDEX-R1, INDEX-R2, INDEX-R3, INDEX-R4, INDEX-R5, INDEX-R6
- Note: INDEX-001. The six declared indexes match their queries' equality-then-sort order and none is redundant; the `host LIKE '%.domain'` takedown scan is a rare admin path.

### QUERY: Query Performance and Access Patterns
- Checked: QUERY-R1, QUERY-R2, QUERY-R3, QUERY-R4, QUERY-R5, QUERY-R6, QUERY-R7
- Note: QUERY-001 and QUERY-002. No OFFSET pagination in SQL (tool paging slices an in-memory list per run), no NOT IN or comma joins; SQLite has no statement timeout, and `busy_timeout=5000` bounds lock waits.

### DBSEC: Security and Data Protection at the Database Layer
- Checked: DBSEC-R1, DBSEC-R2, DBSEC-R3, DBSEC-R4, DBSEC-R5, DBSEC-R6, DBSEC-R7
- Note: clean. All values are bound; f-string identifiers in `_migrate`, `insert`, and `update` come only from code constants; a local file database has no roles, network listener, or credentials; the store holds public web text and reviewer names, one tenant.

### SCHEMA: Schema Design and Data Modeling
- Checked: SCHEMA-R1, SCHEMA-R2, SCHEMA-R3, SCHEMA-R4, SCHEMA-R5, SCHEMA-R6, SCHEMA-R7
- Note: SCHEMA-001 and SCHEMA-002. Every table has a primary key; no polymorphic pairs, EAV tables, or triggers; `findings.sources` and `headlines` are deliberate derived copies (headlines rebuilt atomically per render; takedown staleness is SEARCH-001).

### CONSTRAINTS: Constraints and Data Validation
- Checked: CONSTRAINTS-R1, CONSTRAINTS-R2, CONSTRAINTS-R3, CONSTRAINTS-R4, CONSTRAINTS-R5, CONSTRAINTS-R6
- Note: CONSTRAINTS-001. `findings.id` is a nullable UNIQUE by design (set inside the same transaction as the insert); leads, snapshots, url_state, coverage, headlines, and vault_notes keys are enforced by the DDL; columns are NOT NULL with database defaults throughout.

### TXN: Transactions, Concurrency and Consistency
- Checked: TXN-R1, TXN-R2, TXN-R3, TXN-R4, TXN-R5, TXN-R6, TXN-R7
- Note: TXN-001 to TXN-004 (SYS-1). The `runs.usage` read-modify-write in `add_usage` holds the reentrant store lock across read and write, and only the controller process writes it, so no lost update there; the soft budget check in `Budget.spend` can overshoot a cap by a call or two across instances, which is tolerable.

### TYPES: Data Types and Storage Efficiency
- Checked: TYPES-R1, TYPES-R2, TYPES-R3, TYPES-R4, TYPES-R5, TYPES-R6
- Note: clean. No money is stored (spend is computed from token counts); instants are ISO-8601 TEXT with the fixed IST offset from one clock, which compares correctly as text in SQLite; JSON columns are stored and returned whole; empty-string defaults are not aggregated.

### MIGRATION: Migrations and Schema Evolution
- Checked: MIGRATION-R1, MIGRATION-R2, MIGRATION-R3, MIGRATION-R4, MIGRATION-R5, MIGRATION-R6
- Note: MIGRATION-001 (R3 and R6 together). Index builds and ADD COLUMN on these small SQLite tables take brief locks only; no backfills; schema is the app's own DDL, not an ORM sync.

### SEARCH: Search and Text Retrieval
- Checked: SEARCH-R1, SEARCH-R2, SEARCH-R3, SEARCH-R4, SEARCH-R5
- Note: SEARCH-001 and SEARCH-002. FTS5 is synced inside the insert transaction and Findings text is never edited afterwards; the vault semantic search indexes vault files, not the Store, and there is one tenant.

### SCALE: Scalability, Growth and Operations
- Checked: SCALE-R1, SCALE-R2, SCALE-R3, SCALE-R4, SCALE-R5, SCALE-R6
- Note: SCALE-001 and SCALE-002. SQLite keys are 64-bit; no partitions, replicas, poolers, or hot counter rows at this write rate.

## Remediation plan

<!-- BEGIN GENERATED: plan (score.sh --write) -->
- Quick wins (Critical or High, not Suspected, effort S): none
- Plan now (Critical or High, not Suspected, effort M or L), in this order: none
- Verify first (Suspected; confirm against the code before acting): none
- Schedule (Medium): INTEGRITY-001, MIGRATION-001, SCALE-001, SCHEMA-001, SCHEMA-002, SEARCH-001, TXN-001, TXN-002, TXN-003
- Backlog (Low): CONSTRAINTS-001, INDEX-001, QUERY-001, QUERY-002, SCALE-002, SEARCH-002, TXN-004
<!-- END GENERATED: plan -->

## Scope and limitations

Read schema.sql and every Python module under `Clari5_Intelligence/clari5` that calls the Store, plus `config/run.yaml` and the project README. Not read, at the user's request: dependencies and lockfiles, the live `data/store.db` and other data folders, `vault/`, and the `research1` skill; dependency and SQLite driver-version checks were excluded at user request. Tests were not read. No database was connected, so the real schema of the live file (which may differ from schema.sql, see MIGRATION-001), row counts, and the actual value sets of state columns are unknown: INDEX-001 and the growth findings assume weekly volumes of thousands of rows; TXN-001 and TXN-002 depend on real thread and process contention; SCALE-001 assumes the OneDrive Desktop folder is synced.

## How to use this report (for the acting agent)

1. Triage by severity and confidence. Confirmed Critical and High findings are safe to act on now, in the order under "What to fix first". Re-verify every Suspected finding against the cited code before changing anything.
2. Confirm the stated assumption on Likely findings before acting.
3. Fix root causes first: prefer a systemic pattern's root fix over its individual members.
4. Preserve the strengths; do not refactor them away while fixing something else.
5. Apply every schema change with the lock-safe path: CREATE INDEX CONCURRENTLY, ADD CONSTRAINT ... NOT VALID then VALIDATE, expand-contract for renames and type changes, and batched backfills, so the fix does not cause the outage; never drop a working constraint, index, or generated column to make another fix easier.
6. One finding, one change, verified: after each fix, run its "Verify the fix" step and keep the change traceable to the finding ID.
7. Do not widen scope silently; note adjacent issues instead of sprawling into a rewrite.
8. Re-run the audit to measure progress: confirm findings are resolved, not relocated, and that the strengths did not regress.
