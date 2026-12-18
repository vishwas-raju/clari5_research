# Tasks

## 1. Project setup

- [x] 1.1 Create `C:\Projects\Clari5\Clari5_Intelligence\` with `pyproject.toml` (package `clari5`, Python 3.12, script `clari5 = clari5.cli:app`), `.gitignore`, `CLAUDE.md`, folder skeleton from design D1, and `git init`; verify `uv sync` succeeds and `uv run python -c "import clari5"` works
- [x] 1.2 Add `clari5\config.py` (paths from `config\run.yaml` and env overrides, `.env` loading) and `clari5\clock.py` (SystemClock, FixedClock); verify `tests\test_config.py` passes

## 2. Rules and register

- [x] 2.1 Write `config\rules.yaml` (window, slack, ranks, labels, paid rules, relevance limit, caps, result codes with action and coverage mapping, categories, tags, reason codes) and `clari5\rules` loader; verify `tests\gates\test_rules_load.py` passes
- [x] 2.2 Write `config\register.yaml` with all names from the product spec §5 (tiers, groups, regions, aliases, domains, feeds where known), `config\profile.yaml`, `config\customers.yaml`, and `clari5\register` loader with duplicate detection and Tier 2 rotation; verify `tests\test_register.py` (unique names, two-region bank, rotation covers all Tier 2 in 4 runs) passes
- [x] 2.3 Add `scripts\build_rules_text.py` / `clari5 build-rules` producing `prompts\kimi_extract.md` and `.claude\skills\clari5-intake\RULES.md` with rules hash header; verify `tests\gates\test_built_rules.py` fails on stale text and passes after rebuild

## 3. Gates

- [x] 3.1 Implement quote normaliser and matcher with offset map, ellipsis split, page lookup; verify `tests\gates\test_quotes.py` (one case per Q2 rule incl. Arabic and Thai, changed digit fails) passes
- [x] 3.2 Implement date parser and window classifier (locale, ambiguous, Hijri, edge, late, background, no_date); verify `tests\gates\test_dates.py` (DD/MM trap, US month-first, Hijri) passes
- [x] 3.3 Implement number parser (crore, lakh, mn, bn, bps, %, currencies, Indian grouping); verify `tests\gates\test_numbers.py` passes
- [x] 3.4 Implement name check, instruction detector, source rank and labels; verify `tests\gates\test_names_instructions.py` passes
- [x] 3.5 Implement writer filter and duplicate check (rapidfuzz + figures + date, near-miss log); verify `tests\gates\test_filter_dupes.py` passes
- [x] 3.6 Implement Card gates (Finding ID per sentence, number in quote or value ref, link, dates, paid label, customer allow-list); verify `tests\gates\test_card_gates.py` and break-the-gate tests `tests\gates\test_break_gates.py` (each known-bad input fails) pass

## 4. Store

- [x] 4.1 Write `clari5\store\schema.sql` and `Store` class (WAL, busy timeout, FTS5, snapshots by hash, CRUD for all records); verify `tests\test_store.py` passes
- [x] 4.2 Add Store search (active / include archive, Not reviewed label) and source takedown; verify tests for search and takedown pass

## 5. Fetching, intake and parsing

- [x] 5.1 Implement URL safety (HTTPS, private IP, offsite redirect, sign-in/CAPTCHA detection), host limiter and robots check; verify `tests\contract\test_url_safety.py` passes
- [x] 5.2 Implement `HttpFetcher` (httpx, conditional fetch, tenacity retries, result codes) and `SavedWebFetcher`; verify `tests\contract\test_fetcher.py` (unchanged, rate_limited, redirect_offsite, robots) passes using saved web
- [x] 5.3 Implement feeds, listing pages (new items since last hash), search clients (Brave, Tavily, Fake), OpenAlex/Crossref and KEV readers; verify `tests\contract\test_intake.py` passes offline
- [x] 5.4 Implement HTML parsing (trafilatura) to DocumentText with spans; verify `tests\test_parse_html.py` passes
- [x] 5.5 Implement PDF parsing (Docling options from `extractor\docling_praser.py`, page "unknown" fix) in a process-pool queue with timeout and page cap; verify `tests\test_parse_pdf.py` (marked slow) parses `extractor\test_report.pdf` with page numbers

## 6. Extraction (OpenRouter chain, Claude Haiku fallback)

- [x] 6.1 Implement prompt builder (untrusted block, no profile data), response schema, `OpenAICompatModel`, `ReplayModel`, `RecordingModel`, concurrency and token cap/log; verify `tests\contract\test_extraction_client.py` (invalid JSON retry, >5 Findings trimmed, re-record mismatch, no customer names in request) passes
- [x] 6.2 Implement per-page extraction step: extraction model → quote match with one retry → gates → Store with state and reason; verify `tests\contract\test_extract_step.py` passes

## 7. Run control

- [x] 7.1 Implement lock (live, stale takeover), run record with frozen window and catch-up, batches and states, caps, cut-off; verify `tests\runctl\test_runctl.py` (two starts, crashed lock, resume after midnight, missed week, 30-day limit, cut-off with regulator not Done, extraction token cap, Store locked) passes
- [x] 7.2 Implement pre-run check and alerters (SMTP, Teams, Recording) with effects on the run; verify `tests\runctl\test_prerun.py` (each failure effect, alert recorded, late draft alert) passes

## 8. Claude steps and evidence tool server

- [x] 8.1 Implement MCP evidence tool server with role-scoped tools and strict inputs, register in `.mcp.json`; verify `tests\contract\test_tools_server.py` (invalid verdict refused, lead cannot write Cards, findings wrapped as untrusted data) passes
- [x] 8.2 Implement `CliClaude` and `ScriptedClaude`, agent files `.claude\agents\clari5-{lead,writer,checker}.md`, lead/writer/checker orchestration with value fill, one rewrite, removed list, lead failure notice; verify `tests\contract\test_claude_steps.py` passes

## 9. Report, review and outputs

- [x] 9.1 Implement data file and `templates\report.html.j2` (two views, 12 menu entries, tiles, cards, labels, filters, search, coverage, removed/flagged lists, banner, version stamp, change-list builder); verify `tests\test_render.py` (offline: no external URLs, 12 entries, Leadership brief first) passes
- [x] 9.2 Implement review flow: states, `apply-changes` re-running gates and checker, approve with reviewer name, feedback log, reissue note; verify `tests\test_review.py` passes
- [x] 9.3 Implement deck (python-pptx, approved Cards only, links, paid labels) and vault notes; verify `tests\test_deck_vault.py` passes
- [x] 9.4 Implement archive (31 days, read-only), restore and search with archive; verify `tests\runctl\test_archive.py` passes

## 10. CLI, scripts and protection

- [x] 10.1 Implement typer CLI (`check, run, resume, status, apply-changes, approve, publish, search, archive, restore, delete-source, alert, build-rules`) and `scripts\run_weekly.ps1`; verify `uv run clari5 --help` lists all commands
- [x] 10.2 Add `.claude\settings.json`, `.claude\hooks\guard.py`, `scripts\git-hooks\commit-msg`; verify `tests\contract\test_guard.py` (WebFetch blocked for non-lead, gate write blocked, .env read blocked, commit-msg rejects unapproved gate change) passes

## 11. Integration

- [x] 11.1 Build fixture week `tests\fixtures\week1` (saved web incl. hidden-instruction page and must-pass traps, extraction recordings, scripted Claude) and the pipeline test comparing data file and coverage log exactly; verify `uv run pytest tests\pipeline` passes
- [x] 11.2 Add must-pass eval traps and the live eval harness (skipped without keys); verify `uv run pytest` passes in full offline and `uv run clari5 run --fixture tests\fixtures\week1` writes Report, data file, deck and vault notes into a temp data dir
- [x] 11.3 Write `README.md` (setup, commands, `.env` keys, fixture runs, live switch-over) and verify the documented commands run as written

## Workflow follow-up

- Run the spike with live keys (10 names) to set the relevance limit and caps.
- Install and adapt the Research skill per setup guide §9.
- Register the scheduled tasks per setup guide §11.
- Archive the change after review.
