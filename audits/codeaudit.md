# Code audit: Clari5

> Read-only code audit of the code as written, 2026-12-20. The project's code, tests, and builds were not run. Mode: only=SEC,ARC,QUAL,TEST,ERR,PERF,DOC,OBS. Scope: whole project.
> Self-contained: every finding cites the file and line it is about, so an agent holding only this report and the code can act on it. Written with codeauditor (auditor-suite 1.3.2).

## Snapshot

- Project: Clari5 (commit aaa1450 on main; the untracked files are other audit reports, not code)
- Stack: Python 3.12 CLI (`typer`) with a SQLite Store (WAL, FTS5), `httpx` fetcher, OpenRouter models through the OpenAI SDK, the `claude` CLI for the lead, writer and checker steps, an MCP evidence server, Jinja2 report template, Docling PDF parsing, PowerShell scheduler scripts.
- Size and coverage: about 9,000 lines of first-party Python in `Clari5_Intelligence/clari5/` (54 modules), 87 test files, config, scripts, template, plus `extractor/docling_praser.py`. Read line by line: the CLI, run controller, services, Store, fetcher and URL safety, extraction client, tiers, panel and Haiku fallback, Claude step runners, evidence tools and MCP server, review flow, render, vault export, vault search server, alerts, pre-run check, archive, PDF queue, HTML parser, card gates, guard hook, git hook, both `.ps1` scripts, config files, READMEs and CLAUDE.md. Skimmed: the remaining gates (dates, numbers, names, quotes, filter), rules loader, register, deck, evals, headlines, search sources, and the report template's script.
- Maturity and exposure: an internal tool run weekly by Windows Task Scheduler on one machine for one reviewer; it fetches public web pages, calls paid model APIs, and produces a report for Clari5 leadership. The only network listener is the optional `vault-serve` on 127.0.0.1.
- Active dimensions: SEC, ARC, QUAL, TEST, ERR, PERF, DOC, OBS
- Not applicable: none
- Not assessed: DEP
- Excluded: DEP (Dependencies and Supply Chain) is excluded at user request and not scored. Not opened at user request: `.venv/`, `site-packages`, `node_modules/`, `__pycache__/`, `.pytest_cache/`, `uv.lock` and any lockfile, `data/`, `data-test-optionA/`, `vault/`, `.git/`, and the vendored `Clari5_Intelligence/.claude/skills/research1/`. Binary references under `docs/reference/` were not read.

## Map

One package, `clari5`, organised by pipeline stage. `cli.py` builds a `Services` object (`run/services.py:69` live, `run/services.py:95` fixture) that every command shares, so live and fixture runs go through the same controller. State lives in `data/store.db` plus content-addressed snapshot files (`store/__init__.py:213`); settings come from `config/run.yaml` and secrets from `data/.env` (`config.py:185`). External integrations: public web (fetcher), Brave or Tavily search, OpenRouter, the `claude` CLI, SMTP or a Teams webhook. Load-bearing code: `RunController` (`run/controller.py:51`), `process_document` (`run/extract_step.py:57`), the card gates (`gates/cards.py:128`) and the `Store`.

- Weekly run: `run_weekly.ps1 -Step run` calls `clari5 run` (`cli.py:144`), which takes the file lock (`run/controller.py:68`), freezes the window, runs the Claude lead step (`run/controller.py:502`), builds batches from the register (`run/controller.py:210`), and runs them on up to 6 threads (`run/controller.py:199-201`). Each name gathers candidates from feeds, listing pages, OpenAlex, KEV and search (`run/controller.py:274`), then fetches (`fetch/__init__.py:221`), parses HTML or PDF, and extracts through the reader panel (`extraction/__init__.py:322`) before quote, date, number, name and duplicate gates store Findings (`run/extract_step.py:130`).
- Writing and render: `write_and_render` (`run/controller.py:136`) runs the writer step through `claude -p` with the evidence MCP server (`claude/__init__.py:73`), code gates (`claude/steps.py:129`), the checker in batches, one rewrite round, then `render_draft` writes the JSON and HTML Report and exports the Obsidian vault (`render/__init__.py:301`).
- Review: `apply-changes` (`cli.py:219`) applies a change list from the Report page (`review/__init__.py:242`), re-gates and re-checks edited text, and writes a new Draft version; `approve` and `publish` move the edition state and build the deck and vault notes (`review/__init__.py:96`).

## Overall score

<!-- BEGIN GENERATED: score (score.sh --write fills this block; do not edit it by hand) -->
**Partial score (only=SEC,ARC,QUAL,TEST,ERR,PERF,DOC,OBS): 92/100, Grade A (exemplary)**

| Dimension | Score | Grade | Weight | Critical | High | Medium | Low | Suspected |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| SEC Security | 94 | A | 21.5% | 0 | 0 | 2 | 0 | 0 |
| ARC Architecture and Design | 97 | A | 16.1% | 0 | 0 | 1 | 0 | 0 |
| QUAL Code Quality and Maintainability | 92 | A | 16.1% | 0 | 0 | 2 | 2 | 0 |
| TEST Testing and Verification | 87 | B | 16.1% | 0 | 1 | 1 | 0 | 0 |
| ERR Error Handling and Resilience | 83 | B | 10.8% | 0 | 1 | 2 | 0 | 1 |
| PERF Performance and Efficiency | 94 | A | 8.6% | 0 | 0 | 2 | 0 | 0 |
| DOC Documentation and Drift | 95 | A | 5.4% | 0 | 0 | 1 | 2 | 0 |
| OBS Observability and Operability | 94 | A | 5.4% | 0 | 0 | 2 | 0 | 0 |
| **Overall** | **92** | **A** | 100% | 0 | 2 | 13 | 4 | 1 |

Caps applied: none.
Not assessed in this run (not scored): DEP.
Findings: Critical 0, High 2, Medium 13, Low 4 (Suspected, not yet confirmed: 1).
Computed by score.sh from the findings below (rules: references/protocol.md, Scoring).
<!-- END GENERATED: score -->

Verdict: Clari5 Weekly Intelligence is a carefully built pipeline: its code gates, untrusted-text wrapping, role-scoped evidence tools and replayable fixture week are well above what most internal tools have. Its weak points are operational: one search API error can abort the Sunday run (ERR-001), nothing runs the 87 test files automatically (TEST-001), the 6-thread batch mode shares state that the single-threaded tests never exercise, and a misconfigured alert channel silently tells no one. The score is partial: DEP was excluded at user request.

Calibration: an internal, single-machine weekly job whose output goes to leadership, so graded hard on correctness of the run and the evidence trail and lightly on metrics, tracing and multi-instance concerns.

## What to fix first

<!-- BEGIN GENERATED: fix-first (score.sh --write) -->
1. [ERR-001] A search API error other than a bad key aborts the whole weekly run - High, effort S. One rate-limited or slow Brave or Tavily call (likely with 6 batch threads and 2 queries per name) stops research for all 115 names, leaves the run...
2. [TEST-001] No CI runs the test suite, so a red suite never blocks a commit - High, effort S. The 87 test files, including the fixture-week pipeline and the gate tests that guard every published sentence, run only when someone remembers; a c...
<!-- END GENERATED: fix-first -->

## Strengths (preserve these)

- Card gates do real work: every number and date in a sentence must appear in a cited quote or value, and a draft cannot be presented as final (`Clari5_Intelligence/clari5/gates/cards.py:156-171`).
- Page text reaches models only inside an untrusted block the page cannot close (`Clari5_Intelligence/clari5/extraction/__init__.py:107-112`), Store data reaches Claude wrapped the same way (`Clari5_Intelligence/clari5/tools_server/tools.py:33-36`), and each Claude role sees only its own tools (`Clari5_Intelligence/clari5/tools_server/tools.py:22-26`).
- Keys from `data/.env` stay out of model processes: the Claude step environment drops secret prefixes (`Clari5_Intelligence/clari5/claude/__init__.py:84`) and error text is redacted before it is stored (`Clari5_Intelligence/clari5/config.py:128-134`).
- The fetcher is careful: HTTPS only, private ranges refused, every redirect hop re-checked and kept on-site (`Clari5_Intelligence/clari5/fetch/__init__.py:249-258`), and retries only on 429 and 5xx with backoff (`Clari5_Intelligence/clari5/fetch/__init__.py:168-190`).
- Every Store query binds its values, and Finding inserts run in one transaction with the FTS row (`Clari5_Intelligence/clari5/store/__init__.py:266-274`).
- Review tests assert stored state and rollbacks, not just return values (`Clari5_Intelligence/tests/test_review.py:109-118`), and the fixture week replays a full pipeline offline.
- The Report renders web text with `textContent` from a `tojson` data block, not `innerHTML` (`Clari5_Intelligence/templates/report.html.j2:406-410`).

## Systemic patterns (root causes)

- SYS-1: batch concurrency was raised to 6 threads (`config/run.yaml:16`) while per-run objects (the shared `ExtractContext`, the single `PdfQueue`, controller fields) stayed shared and the tests kept running one thread. Members: ARC-001, ERR-002, TEST-002. Root fix: give each batch worker its own context and PDF wait budget, and add a test that runs the fixture week with `batch_workers=6`; until then set `workers.batches: 1`.
- SYS-2: the same operational facts (model defaults, extraction mode, checker model, which env keys are secret) are restated by hand in README, CLAUDE.md, code comments, Python constants and PowerShell, and the copies have drifted. Members: DOC-001, DOC-002, QUAL-002. Root fix: keep each fact in one place (`config.py` constants and `run.yaml`), have the docs point to it, and add a test that compares the README defaults with the code.

## Findings

### [ERR-001] A search API error other than a bad key aborts the whole weekly run
- Severity: High | Confidence: Confirmed | Effort: S | Dimension: ERR
- Location: `Clari5_Intelligence/clari5/run/controller.py:329` (also `Clari5_Intelligence/clari5/run/controller.py:257`, `Clari5_Intelligence/clari5/run/controller.py:201`, `Clari5_Intelligence/clari5/search/__init__.py:56`)
- Evidence: `_candidates` catches only `except SearchUnavailable:` and `CapReached`; `BraveSearch.search` raises `httpx.HTTPStatusError` from `r.raise_for_status()` on 429 or 5xx and `httpx.TimeoutException` on a slow answer. `_run_batch` catches only `except CapReached as e:`, and `list(pool.map(...))` re-raises the worker's exception in the main thread.
- Impact: One rate-limited or slow Brave or Tavily call (likely with 6 batch threads and 2 queries per name) stops research for all 115 names, leaves the run in state `research`, and the Sunday run produces no draft until the 04:00 resume, which can hit the same error again.
- Recommendation: in `_candidates`, catch `httpx.HTTPError` around each `self.svc.search.search(...)` call, record `search_unavailable` (or a new `search_error` code) for that name, and continue; in `_run_batch`, catch `Exception` per name, set its coverage to `failed` with the error text, and move to the next name.
- Verify the fix: a fixture test whose `FakeSearch` raises `httpx.HTTPStatusError` for one query still finishes the run with `draft_ready` and that name marked failed.
- References: CWE-755, OWASP A10:2025
- Related: none

### [TEST-001] No CI runs the test suite, so a red suite never blocks a commit
- Severity: High | Confidence: Confirmed | Effort: S | Dimension: TEST
- Location: `Clari5_Intelligence/pyproject.toml:42` (also `Clari5_Intelligence/scripts/git-hooks/commit-msg:27-34`)
- Evidence: pytest is configured (`testpaths = ["tests"]`) and inventory found no CI workflow; the only git hook checks the approval tag on protected paths and runs no tests.
- Impact: The 87 test files, including the fixture-week pipeline and the gate tests that guard every published sentence, run only when someone remembers; a change to `config/rules.yaml` or a gate can be committed with the suite failing.
- Recommendation: add a GitHub Actions (or local pre-push hook) job that runs `uv run python -m pytest` on every push and fails on a non-zero exit.
- Verify the fix: a pull request with a deliberately failing gate test shows a failed check.
- References: none
- Related: none

### [ARC-001] Six batch threads share one ExtractContext and overwrite each other's batch_id
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: ARC
- Location: `Clari5_Intelligence/clari5/run/controller.py:423` (also `Clari5_Intelligence/clari5/run/controller.py:199-201`, `Clari5_Intelligence/clari5/run/extract_step.py:131`, `Clari5_Intelligence/config/run.yaml:16`)
- Evidence: `_research_setup` builds one `ExtractContext` stored in `self._ctx`; each candidate then runs `ctx.batch_id = batch_id` before `process_document`, while `run.yaml` sets `batches: 6` so `pool.map` runs `_run_batch` on six threads that share that object. `process_document` writes `"batch_id": ctx.batch_id` into each Finding. `self._stop_why` is shared the same way.
- Impact: Findings are stamped with another thread's batch, so the provenance column cannot be trusted when tracing a bad Finding back to its batch. Graded Medium, below the card's High, because the only reader of `batch_id` today is that stored column; any future use of the context for per-batch data inherits the race.
- Recommendation: pass `batch_id` as an argument to `process_document` instead of mutating the shared context, and make the per-batch fields of `ExtractContext` immutable after `_research_setup`.
- Verify the fix: run the fixture week with `batch_workers=6` and assert every Finding's `batch_id` names a batch that contains its `name_id`.
- References: CWE-362
- Related: SYS-1

### [ERR-002] PDF parse timeout counts time spent queued, so concurrent batches kill each other's parses
- Severity: Medium | Confidence: Likely | Effort: M | Dimension: ERR
- Location: `Clari5_Intelligence/clari5/parse/pdf.py:151` (also `Clari5_Intelligence/clari5/parse/pdf.py:137-146`, `Clari5_Intelligence/config/run.yaml:20`)
- Evidence: one `PdfQueue` with `pdf_processes: 1` serves all six batch threads; each caller waits `out = fut.result(timeout=self.timeout + self.grace)` from the moment it submits, so a PDF queued behind another 300-second parse times out before it starts, and the timeout path calls `_kill_pool()`, which terminates the worker that is parsing another thread's PDF.
- Impact: In weeks with several large regulator PDFs, pages are logged `parse_failed` with "timeout after 300 s" although they were never parsed, so regulator Findings go missing from the Report. Likely: depends on how many PDFs arrive at once.
- Recommendation: start the timeout when the worker begins (have the worker report its start time, or keep a per-call semaphore sized to `processes` around `submit` and `result`), and on timeout kill only the stuck worker instead of the whole pool.
- Verify the fix: a test with `processes=1` submits two 5-second fake parses from two threads with `timeout=8`; both succeed.
- References: CWE-400
- Related: SYS-1

### [ERR-003] apply_changes is not atomic, so a bad entry leaves half a change list applied and a rerun duplicates promoted Cards
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: ERR
- Location: `Clari5_Intelligence/clari5/review/__init__.py:297` (also `Clari5_Intelligence/clari5/review/__init__.py:334`, `Clari5_Intelligence/clari5/review/__init__.py:325`, `Clari5_Intelligence/clari5/review/__init__.py:360-361`)
- Evidence: entries are applied one by one with direct Store writes; `i = int(ch.get("index", -1))` and `aid = int(ch.get("action_id", 0))` raise `ValueError` on a non-numeric value, which `_review_call` in `cli.py` does not catch, so the command stops before `store.upsert_edition(key, state="Draft", version=version)`. The version check then accepts the same file again, and the promote guard only rejects states `on_card` and `duplicate`, not `promoted`.
- Impact: A hand-edited or corrupted change list leaves removals and promotions applied with no new version; applying the corrected file creates a second Card for each promoted Finding.
- Recommendation: validate every entry (types and required fields) before applying any, and run the writes inside `store.transaction()`; also reject `promote` when the Finding's state is `promoted`.
- Verify the fix: a test applies a list with a promote followed by `{"type": "edit_sentence", "index": "x"}`, expects a `ReviewError`, no new Card, and an unchanged edition version.
- References: CWE-755, OWASP A10:2025
- Related: none

### [ERR-004] A resumed run may restart the paid-model budget because spend is summed by configured model ID
- Severity: Low | Confidence: Suspected | Effort: S | Dimension: ERR
- Location: `Clari5_Intelligence/clari5/extraction/tiers.py:67` (also `Clari5_Intelligence/clari5/extraction/__init__.py:269`)
- Evidence: `start_run` sums `usage_log` rows `"WHERE run_key = ? AND model = ?"` with the configured `t.model`, but `Extractor._call` logs `resp.model or self.client.model`, and `OpenAICompatModel` fills `resp.model` from the provider's answer (`r.model`), which can be a dated or routed slug.
- Impact: If OpenRouter returns a different model string, the resumed run counts 0 USD spent and the paid model gets a fresh 2 USD budget each resume. Suspected: the returned model string was not visible.
- Recommendation: log usage under the tier's configured model ID (pass `tier.model` into `log_usage`) and keep the provider's answer in the `detail` column.
- Verify the fix: inspect `usage_log.model` after one live run; a test with a client that returns `model="x-2026"` for tier `x` restores the spend on `start_run`.
- References: none
- Related: none

### [SEC-001] vault-serve trusts any page with a null or missing Origin, so a website can read the vault
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: SEC
- Location: `Clari5_Intelligence/clari5/vaultsearch/__init__.py:474` (also `Clari5_Intelligence/clari5/vaultsearch/__init__.py:491`, `Clari5_Intelligence/clari5/vaultsearch/__init__.py:500`)
- Evidence: `_allowed` returns True when `if origin is None or origin == "null":`, and `_send` echoes the Origin into `Access-Control-Allow-Origin`; the handler never checks the `Host` header. A sandboxed iframe on any website sends `Origin: null`, and a DNS-rebinding page sends no Origin on same-origin GETs.
- Impact: While `vault-serve` runs, any website the reviewer opens can query `/search` and read snippets of internal intelligence notes and personal "My notes". Needs the server running and a hostile page, hence Medium.
- Recommendation: reject requests whose `Host` is not `127.0.0.1:<port>` or `localhost:<port>`, and require a per-session token (printed at start and embedded in the Report's search tab) instead of accepting `null` origins.
- Verify the fix: a request with `Origin: null` and no token gets 403, and a request with `Host: evil.example` gets 403.
- References: CWE-942, CWE-350, OWASP A01:2025
- Related: none

### [SEC-002] The private-address check resolves DNS separately from the fetch, so DNS rebinding can reach internal hosts
- Severity: Medium | Confidence: Likely | Effort: M | Dimension: SEC
- Location: `Clari5_Intelligence/clari5/fetch/safety.py:73` (also `Clari5_Intelligence/clari5/fetch/__init__.py:52`)
- Evidence: `check_url` calls `ips = resolver(host)` and refuses private addresses, then `HttpTransport.get` runs `with self.client.stream("GET", url, headers=headers) as r:`, which resolves the name again; nothing pins the connection to the checked IP.
- Impact: A lead URL proposed by the web-reading lead step, or a reviewer link, on a domain whose DNS answers a public IP first and `127.0.0.1` or an intranet IP second, makes the run fetch an internal page and store it as a snapshot that can be quoted into the Report. Likely: needs an attacker-controlled domain to reach the lead or reviewer path.
- Recommendation: resolve once, connect to the checked IP with the original `Host` header and SNI (an `httpx` transport with a custom resolver), and refuse the response if the socket's peer address is private.
- Verify the fix: a test resolver that returns `93.184.216.34` then `127.0.0.1` for the same host gets `refused_url`.
- References: CWE-918, CWE-367
- Related: none

### [TEST-002] Tests always run the controller with one batch thread while production runs six
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: TEST
- Location: `Clari5_Intelligence/tests/runctl/harness.py:117` (also `Clari5_Intelligence/clari5/run/services.py:116`, `Clari5_Intelligence/config/run.yaml:16`)
- Evidence: the test harness and the fixture services both pass `batch_workers=1`, so `ThreadPoolExecutor` in `_research_batches` never runs under test, while the live config sets `batches: 6`.
- Impact: The race in ARC-001 and the PDF timeouts in ERR-002 cannot be caught by any test, and a future change to shared controller state will pass the suite and fail on Sunday night.
- Recommendation: parametrize the fixture-week pipeline test over `batch_workers` in (1, 6) and compare the data file with `expected/` in both cases.
- Verify the fix: the parametrized test fails on the current ARC-001 code (Findings carry a wrong `batch_id`) and passes after the fix.
- References: none
- Related: SYS-1

### [QUAL-001] apply_changes and _process_candidate are long multi-branch functions on load-bearing paths
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: QUAL
- Location: `Clari5_Intelligence/clari5/review/__init__.py:242` (also `Clari5_Intelligence/clari5/run/controller.py:365`, `Clari5_Intelligence/clari5/run/controller.py:274`)
- Evidence: `def apply_changes(svc, change_list: dict) -> ApplyResult:` runs about 125 lines with a nine-way `elif` over change types, each doing its own validation and Store writes; `_process_candidate` (about 70 lines) mixes metadata snapshots, fetch, PDF and HTML parsing, differential skipping and extraction; `_candidates` (about 67 lines) mixes four source types and search.
- Impact: Every new review change type or source type edits one long function, which is how ERR-003's missing validation slipped in; reviewers must hold the whole function to judge one branch.
- Recommendation: dispatch change types through a dict of small handler functions that validate first, and split `_process_candidate` into `fetch_and_parse` and `extract_page` steps.
- Verify the fix: each handler has its own unit test, and `apply_changes` reads as validate, apply, re-check, render.
- References: CWE-1121
- Related: ERR-003

### [QUAL-002] The list of secret environment keys is copied in four places and the copies already differ
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: QUAL
- Location: `Clari5_Intelligence/clari5/claude/__init__.py:23` (also `Clari5_Intelligence/clari5/config.py:94-104`, `Clari5_Intelligence/clari5/config.py:209`, `Clari5_Intelligence/scripts/research.ps1:31`)
- Evidence: `SECRET_ENV_PREFIXES = ("OPENROUTER_", "EXTRACT_"` in the Claude runner, `SECRET_KEYS` plus `SECRET_SUFFIXES` in `config.py`, a third prefix tuple that also includes `ALERT_` in `load_settings`, and `research.ps1` removes only `OPENROUTER_API_KEY`, `SEARCH_API_KEY`, `SMTP_PASSWORD` and `TEAMS_WEBHOOK_URL`, not `PERPLEXITY_API_KEY` or `GEMINI_API_KEY`.
- Impact: A research session started with `research.ps1` keeps Perplexity and Gemini keys in the Claude process environment if they are set in the shell, against the README rule that keys never enter a model process; each new provider key must be added in four places.
- Recommendation: define one `is_secret_env(name)` in `config.py` (prefixes plus suffixes) and use it in `CliClaude._step`, `secret_free_env` and `load_settings`; make `research.ps1` clear every variable matching `*_API_KEY`, `*_PASSWORD`, `*_TOKEN` and `*_WEBHOOK_URL`.
- Verify the fix: a test sets `GEMINI_API_KEY` and `FOO_API_KEY` and asserts neither reaches the `env` passed to `subprocess.run`.
- References: CWE-1041
- Related: SYS-2

### [QUAL-003] Unused functions left in the extraction, Store and review modules
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: QUAL
- Location: `Clari5_Intelligence/clari5/extraction/tiers.py:132` (also `Clari5_Intelligence/clari5/store/__init__.py:434`, `Clari5_Intelligence/clari5/extraction/tiers.py:114`, `Clari5_Intelligence/clari5/extraction/panel.py:97`, `Clari5_Intelligence/clari5/review/__init__.py:76`)
- Evidence: `def openrouter_prices(` duplicates `openrouter_catalog` and is called only by a test; `Store.lookback_since`, `TieredClient.summary` and `ReaderPanel.summary` have no callers; `back_to_draft` is called only by a test and no CLI command exposes it.
- Impact: Readers of the cost and budget code meet two ways to fetch prices and assume the unused one matters.
- Recommendation: delete the unused functions and their tests, or add the `back-to-draft` CLI command if the reviewer needs it.
- Verify the fix: a search for each name finds no definition, and the suite passes.
- References: CWE-561
- Related: none

### [QUAL-004] extractor/docling_praser.py is a scratch script with hardcoded machine paths
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: QUAL
- Location: `extractor/docling_praser.py:7` (also `extractor/docling_praser.py:25`)
- Evidence: the script reads `source = r"C:\Projects\Clari5\test_report.pdf"` and writes to `C:\Projects\Clari5\out`, while the sample it describes lives at `extractor/test_report.pdf`; the file name is misspelled ("praser") and the root README presents it as the reference parser.
- Impact: Running it on this checkout fails or writes outside the repo; the production PDF options in `parse/pdf.py` can drift from it unnoticed.
- Recommendation: take the PDF path and output folder as arguments (default to the file's own folder), rename it to `docling_parser.py`, or delete it now that `clari5/parse/pdf.py` holds the options.
- Verify the fix: `python extractor/docling_parser.py extractor/test_report.pdf` writes into `extractor/out/`.
- References: none
- Related: none

### [PERF-001] Each vault search request rescans the whole vault twice
- Severity: Medium | Confidence: Likely | Effort: S | Dimension: PERF
- Location: `Clari5_Intelligence/clari5/vaultsearch/__init__.py:516` (also `Clari5_Intelligence/clari5/vaultsearch/__init__.py:318`, `Clari5_Intelligence/clari5/vaultsearch/__init__.py:530`)
- Evidence: the `/search` handler calls `index.refresh()` and then `index.search(...)`, whose first line is `self.refresh()` again; each refresh walks `rglob("*.md")`, stats every note, rebuilds the BM25 tables and rewrites the cache files.
- Impact: Search latency in the Report's Search tab grows with every edition exported (thousands of Finding notes after a year), and each query rewrites `index.json` and `vectors.npy`. Likely: depends on vault size.
- Recommendation: refresh once per request (drop the call in the handler or add a `refresh=False` flag to `search`), and skip `_save_cache` when nothing changed.
- Verify the fix: time 20 searches on a vault of 5,000 notes before and after; the stat calls per query halve and the cache files' mtime stays put when no note changed.
- References: CWE-1050
- Related: none

### [PERF-002] Every run rewrites the whole vault and rebuilds the data file of every past edition
- Severity: Medium | Confidence: Likely | Effort: M | Dimension: PERF
- Location: `Clari5_Intelligence/clari5/vault/__init__.py:327` (also `Clari5_Intelligence/clari5/render/__init__.py:311-314`, `Clari5_Intelligence/clari5/render/__init__.py:116-121`)
- Evidence: `render_draft` calls `export_vault(svc)` after each draft, and `export_vault` loops over every edition with `data = build_data(svc, rk) if rk in editions else None`; `build_data` reads each cited Finding twice per Card with one query each (`_evidence` and the deadline loop).
- Impact: Draft rendering and `publish` slow down linearly with history (every week adds an edition, its Cards and Findings to the rebuild); it runs inside the overnight window before the 07:00 draft deadline. Likely: cost depends on Store size.
- Recommendation: export only the editions and Findings changed since the last export (track a `vault_exported_at` per edition), and load a Card's Findings with one `WHERE id IN (...)` query in `_card_data`.
- Verify the fix: with 52 editions in a test Store, count queries during `render_draft`; the count stays flat as editions are added.
- References: CWE-1050
- Related: none

### [DOC-001] README's extraction defaults and "one model per page" contradict the code's panel mode and default model list
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: DOC
- Location: `Clari5_Intelligence/clari5/config.py:220` (also `Clari5_Intelligence/config/run.yaml:50`, `Clari5_Intelligence/README.md:79-80`, `Clari5_Intelligence/README.md:100-105`)
- Evidence: the code default is `DEFAULT_OPENROUTER_MODELS = ("meta/muse-ember-1.1:free", "meta/muse-ember", "z-ai/glm-5.3-flash")` and `run.yaml` sets `extract_mode: panel` (every model reads every page). The README says the default list is Muse Ember 1.1, Gemma 4 31B, Gemma 4 26B, then Kimi K3, and that "Each page is read by one model only: the first one still open".
- Impact: An operator who leaves `OPENROUTER_MODELS` empty gets different models than documented, and reads cost and rate-limit behavior from the wrong design (panel sends each page to every model; each paid model gets its own 2 USD cap). Graded Medium because the per-model budget cap still bounds spend.
- Recommendation: rewrite the README Models section to describe panel mode and the actual default list, or change `DEFAULT_OPENROUTER_MODELS` to the documented list; point the README at `config.py` as the one source.
- Verify the fix: the README default list equals `DEFAULT_OPENROUTER_MODELS`, checked by a small test that parses the README line.
- References: CWE-1068
- Related: SYS-2

### [DOC-002] README says the checker runs on Opus; the code runs it on Sonnet, and the docs cite different spec versions
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: DOC
- Location: `Clari5_Intelligence/clari5/config.py:68` (also `Clari5_Intelligence/README.md:97-98`, `Clari5_Intelligence/CLAUDE.md:3`, `Clari5_Intelligence/README.md:8-9`)
- Evidence: `checker: str = "sonnet"` with Opus as fallback, while the README says lead, writer and checker steps run on Claude Opus with Sonnet as fallback; README cites architecture v0.5 and setup guide v1.3, CLAUDE.md cites v0.6 and v1.4.
- Impact: Someone tuning quality or cost from the README changes the wrong model; readers cannot tell which spec version the code follows.
- Recommendation: correct the README line to "checker: Sonnet, Opus as fallback" and use one set of spec versions in both files.
- Verify the fix: README and CLAUDE.md name the same versions, and the README model line matches `ModelsCfg`.
- References: CWE-1068
- Related: SYS-2

### [DOC-003] vault-serve, headlines and vault commands and several settings are undocumented
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: DOC
- Location: `Clari5_Intelligence/clari5/cli.py:288` (also `Clari5_Intelligence/clari5/cli.py:297`, `Clari5_Intelligence/clari5/cli.py:328`, `.env.example:4-8`)
- Evidence: `@app.command("vault-serve")`, `headlines` and `vault` exist but the README command list omits them, although the Report's Search tab needs `vault-serve` running; `.env.example` omits `EXTRACT_PROVIDER`, `EXTRACT_FALLBACK`, `EXTRACT_HAIKU_EFFORT`, `SEARCH_PROVIDER` and `OPENROUTER_BASE_URL`, which the README and `config.py` read.
- Impact: A reviewer opening the Report sees a search tab that never answers, and a new operator copying `.env.example` cannot discover the Haiku-only or Tavily switches.
- Recommendation: add the three commands to the README command list with one line each, and add the missing keys with their defaults to `.env.example`.
- Verify the fix: every `@app.command` name appears in the README, and every key read in `config.py` or `services.py` appears in `.env.example`.
- References: CWE-1059
- Related: none

### [OBS-001] Alerts silently go nowhere when the channel is misconfigured, and the test command reports success
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: OBS
- Location: `Clari5_Intelligence/clari5/alerts/__init__.py:108` (also `Clari5_Intelligence/clari5/cli.py:384-388`, `Clari5_Intelligence/clari5/check/__init__.py:161-165`)
- Evidence: `make_alerter` falls back to `return RecordingAlerter(store)` when `SMTP_HOST` or `TEAMS_WEBHOOK_URL` is missing or `ALERT_CHANNEL` is misspelled; that alerter only writes the Store, so `alert --test` prints `record: sent` and exits 0, and the pre-run check never verifies the channel.
- Impact: The pre-run failure and the 07:00 draft-late alerts, the only signals that the Sunday run failed, reach no one, while the README step "`alert --test` reaches the reviewer" appears to pass.
- Recommendation: in `make_alerter`, raise (or return an alerter whose `send` returns False) when the live configuration has no working channel; make `alert --test` fail unless the channel is `email` or `teams`; add a pre-run check row for the alert channel.
- Verify the fix: with `SMTP_HOST` unset, `clari5 alert --test` exits 1 and `clari5 check` lists "Alert channel" as failed.
- References: CWE-778, OWASP A09:2025
- Related: none

### [OBS-002] The Store schema is changed on every open by an unversioned script and an add-column list
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: OBS
- Location: `Clari5_Intelligence/clari5/store/__init__.py:71` (also `Clari5_Intelligence/clari5/store/__init__.py:75-83`, `Clari5_Intelligence/clari5/tools_server/__main__.py:100`)
- Evidence: `Store.__init__` runs `self.db.executescript(SCHEMA.read_text(encoding="utf-8"))` and then `_migrate`, a dict of columns added with `ALTER TABLE` when missing; there is no schema version table, and the evidence MCP server opens the same database the same way while a run is writing.
- Impact: Any change other than adding a nullable column (renaming, a new constraint, a changed index) cannot be expressed, and there is no record of which schema a given `store.db` is on when restoring a backup.
- Recommendation: add a `schema_version` table and numbered migration steps applied once in a transaction by the CLI (not by the MCP server), keeping `schema.sql` as version 1.
- Verify the fix: opening a copy of an old `store.db` applies each pending step once and records the version; opening it again changes nothing.
- References: none
- Related: none

## Dimension notes

### SEC: Security
- Checked: SEC-R1, SEC-R2, SEC-R3, SEC-R4, SEC-R5, SEC-R6, SEC-R7, SEC-R8
- Note: SEC-001 and SEC-002. No hardcoded secrets in the files read (`.env.example` holds blanks); SQL binds values and the f-string table and column names in `Store.insert` and `_migrate` come from code; model output is schema-checked and gated before it reaches the Store or Report; subprocess calls pass argument lists. No user authentication exists, by design of a single-user CLI.

### ARC: Architecture and Design
- Checked: ARC-R1, ARC-R2, ARC-R3, ARC-R4, ARC-R5, ARC-R6, ARC-R7, ARC-R8
- Note: ARC-001. Modules follow the pipeline stages and only `store` touches SQLite. Deferred imports (`render` to `vault`, `extraction` to `panel`) break import cycles but the cycles cause no bug today; `vaultsearch` imports the private `_split` from `vault`, one caller, below the bar.

### QUAL: Code Quality and Maintainability
- Checked: QUAL-R1, QUAL-R2, QUAL-R3, QUAL-R4, QUAL-R5, QUAL-R6
- Note: QUAL-001 to QUAL-004. No TODO or FIXME markers and only four narrow `noqa` or `type: ignore` comments. Names read true.

### TEST: Testing and Verification
- Checked: TEST-R1, TEST-R2, TEST-R3, TEST-R4, TEST-R5
- Note: TEST-001 and TEST-002. Tests assert stored state, inject the clock and transports, and mock only process and network boundaries; the `pass` bodies the scan flagged are `with` blocks in limiter tests, not hollow tests.

### ERR: Error Handling and Resilience
- Checked: ERR-R1, ERR-R2, ERR-R3, ERR-R4, ERR-R5, ERR-R6
- Note: ERR-001 to ERR-004. Every outbound client sets a timeout (httpx 20 to 60 s, OpenAI 180 s, SMTP 30 s, Claude steps 3600 s); fetch retries are capped with backoff; the broad `except Exception` blocks log and degrade on purpose (lead step, vault export).

### PERF: Performance and Efficiency
- Checked: PERF-R1, PERF-R2, PERF-R3, PERF-R4, PERF-R5
- Note: PERF-001 and PERF-002. The research path is bounded by caps in `rules.yaml` and the host limiter; the robots cache grows per host but hosts are bounded by the register.

### DOC: Documentation and Drift
- Checked: DOC-R1, DOC-R2, DOC-R3, DOC-R4
- Note: DOC-001 to DOC-003. The README's commands match `cli.py`, its register count (115) matches `register.yaml`, and the setup steps match the scripts.

### OBS: Observability and Operability
- Checked: OBS-R1, OBS-R2, OBS-R3, OBS-R4, OBS-R5, OBS-R6, OBS-R7
- Note: OBS-001 and OBS-002. Run events, usage and alerts are recorded in the Store and `run_weekly.ps1` captures each step's output to `data/runs`; metrics and tracing are not expected for a single-machine CLI, and the scheduler scripts document how it runs.

## Remediation plan

<!-- BEGIN GENERATED: plan (score.sh --write) -->
- Quick wins (Critical or High, not Suspected, effort S): ERR-001, TEST-001
- Plan now (Critical or High, not Suspected, effort M or L), in this order: none
- Verify first (Suspected; confirm against the code before acting): ERR-004
- Schedule (Medium): ARC-001, DOC-001, ERR-002, ERR-003, OBS-001, OBS-002, PERF-001, PERF-002, QUAL-001, QUAL-002, SEC-001, SEC-002, TEST-002
- Backlog (Low): DOC-002, DOC-003, QUAL-003, QUAL-004
<!-- END GENERATED: plan -->

## Scope and limitations

DEP (Dependencies and Supply Chain) was excluded at user request: no dependency list, lockfile, virtual environment or vendored package was opened, so outdated or vulnerable packages are not assessed. The vendored `research1` skill, `data/`, `vault/` and `.git/` were not opened, so git history (for example env files committed and later deleted) was not checked. Nothing was run: no tests, no app, no scanner. ERR-002, PERF-001, PERF-002 and SEC-002 depend on runtime sizes and DNS behavior and need a live run or timing to confirm; ERR-004 needs one look at `usage_log.model` after a live run. Siblings: secauditor for the guard hook and Claude permission model in depth; llmauditor for prompt injection through the lead step (it reads the open web with WebFetch, Agent and Skill tools) and the extraction and checker prompts; dbauditor for indexes (for example `dup_log` has none on `finding`) and the Store schema; uiauditor and uxauditor for the 900-line Report template.

## How to use this report (for the acting agent)

1. Triage by severity and confidence. Confirmed Critical and High findings are safe to act on now, in the order under "What to fix first". Re-verify every Suspected finding against the cited code before changing anything.
2. Confirm the stated assumption on Likely findings before acting.
3. Fix root causes first: prefer a systemic pattern's root fix over its individual members.
4. Preserve the strengths; do not refactor them away while fixing something else.
5. Fix the root cause in the module that owns it, keep public interfaces stable unless the finding is about them, and add the test named in Verify the fix before you refactor around it.
6. One finding, one change, verified: after each fix, run its "Verify the fix" step and keep the change traceable to the finding ID.
7. Do not widen scope silently; note adjacent issues instead of sprawling into a rewrite.
8. Re-run the audit to measure progress: confirm findings are resolved, not relocated, and that the strengths did not regress.
