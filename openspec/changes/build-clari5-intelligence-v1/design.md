# Design

## Context

See proposal.md for motivation. Requirements are in `specs/`. The detailed decisions come from the agent architecture spec v0.4 (§6–§11) and setup guide v1.2; this file records how the code is organised and the choices the specs leave open.

Constraints:
- Windows 11, Python 3.12 via uv, Claude Code CLI with the Max plan, no Docker and no Qdrant in v1.
- No extraction, search or alert credentials exist yet. Everything must run and be tested offline.
- Code folder `C:\Projects\Clari5\Clari5_Intelligence\` replaces the specs' `src\`. Data stays in `C:\Projects\Clari5\data\`, vault in `C:\Projects\Clari5\vault\`. Both paths are configurable (`config\run.yaml`, env `CLARI5_DATA_DIR`, `CLARI5_VAULT_DIR`) so tests use temp folders.

## Goals / Non-Goals

**Goals:**
- Every v1 component exists and is wired end to end.
- A full run can execute against a saved web, saved extraction answers and scripted Claude answers, deterministically, with an injectable clock.
- Live adapters (httpx fetcher, Brave/Tavily, OpenRouter via OpenAI SDK, `claude -p`, SMTP/Teams) exist behind the same interfaces and switch on with `data\.env`.

**Non-Goals:**
- Tuning the relevance limit and caps (needs the spike).
- Installing the Daniel Miessler Research skill (needs `npx skills add` and review); the lead agent ships with a pinned Clari5 intake instruction file and a placeholder folder for the skill.
- Scheduling the Windows tasks (the script exists; registering tasks is a manual step in the setup guide).

## Decisions

### D1. Package layout
```
Clari5_Intelligence\
  pyproject.toml  CLAUDE.md  .gitignore  .mcp.json
  .claude\settings.json  .claude\agents\clari5-{lead,writer,checker}.md  .claude\hooks\guard.py  .claude\skills\clari5-intake\
  clari5\
    config.py          paths, settings, .env loading (python only)
    clock.py           Clock protocol: SystemClock, FixedClock
    rules\             loader for config\rules.yaml (pydantic), result codes enum   [protected]
    gates\             quotes, dates, numbers, names, instructions, dupes, cards, filter [protected]
    register\          register + profile + customers loaders, due-name rotation
    store\             schema.sql, Store class, FTS5, snapshots dir
    fetch\             Fetcher protocol: HttpFetcher, SavedWebFetcher; url safety; robots; host limiter
    search\            SearchClient protocol: Brave, Tavily, Fake; feeds, listing, openalex, kev
    parse\             html (trafilatura), pdf (docling) queue, DocumentText
    extraction\        ModelClient protocol: OpenAICompatModel (openai SDK), ReplayModel; tier chain; Haiku client; prompt builder; schema
    tools_server\      MCP server (FastMCP) exposing the evidence tools; role-scoped
    claude\            ClaudeRunner protocol: CliClaude (`claude -p`), ScriptedClaude
    run\               controller, lock, batches, caps, pipeline per name, writing phase
    render\            report (Jinja2), data file
    review\            change list apply, states, feedback
    deck\ vault\ archive\ alerts\ check\
    cli.py             typer app `clari5`
  config\  rules.yaml register.yaml run.yaml profile.yaml customers.yaml
  prompts\ kimi_extract.md (built) + kimi_extract.version
  templates\ report.html.j2
  scripts\ run_weekly.ps1  build_rules_text.py  git-hooks\pre-commit
  tests\ gates\ pipeline\ runctl\ contract\ evals\ fixtures\
```
Every external dependency is a protocol with a live and an offline implementation. The controller receives them through one `Services` object. This is the seam the pipeline test drives (spec §10 "main seam").

### D2. One rules file and built texts
`config\rules.yaml` is the single source. `clari5.rules` parses it into a frozen pydantic model. `clari5 build-rules` renders `prompts\kimi_extract.md` and `.claude\skills\clari5-intake\RULES.md` from it, writing a header line with the SHA-256 of the rules file. `tests\gates\test_built_rules.py` fails when a header hash differs from the current file hash. Prompt version = first 12 chars of the built prompt's hash.

### D3. Quote matcher keeps an offset map
Normalisation (NFKC, quote/dash folding, soft-hyphen removal, line-end hyphen joining, whitespace collapse) is done once per document producing `(norm_text, map)` where `map[i]` is the original index of normalised char `i`. Quotes are normalised the same way and found with `str.find` (exact). Positions are mapped back to original offsets, and page found from the DocumentText span table. Ellipsis splits require parts in order. Line-end hyphen join: `-\s*\n\s*` between letters is removed. Alternative considered: regex with flexible whitespace per quote — rejected because positions and rule testing are harder.

### D4. Dates
Locale from register region: `IN, MENA, EU, APAC, AU, UK` → day-first; `US` → month-first; unknown → ambiguous numeric dates uncertain. Named-month dates parse unambiguously with dateutil. Hijri text (`AH`, Hijri month names) converted with `hijridate`; failure → uncertain. Window classification: `in_window`, `edge_of_window` (±1 day), `late` (8–30 days before window end), `background` (>30), `future`, `no_date`.

### D5. Numbers
Regex tokeniser for currency symbol/code, number with separators (including Indian grouping 1,00,000), multiplier word (crore 1e7, lakh 1e5, million/mn 1e6, billion/bn 1e9, trillion), `%` and `bps`. Returns list of `ParsedNumber(text, value, unit, currency)`. The number gate extracts numbers from a Card sentence and requires each to equal a cited quote number or a filled value reference (`{{value:F123:0}}`).

### D6. Store
SQLite file `data\store.db`, `journal_mode=WAL`, `busy_timeout=5000`, schema in `clari5\store\schema.sql`, FTS5 virtual table over Finding claim + quotes + title. JSON columns for lists (quotes, sources, regions). Snapshot files in `data\snapshots\<hash[:2]>\<hash>.<ext>` and `<hash>.txt.json` for DocumentText. Writes go through the `Store` class used by controller and tool server only.

### D7. Run controller
`RunController(services, clock)` with `start()`, `resume()`. Steps: acquire lock (psutil `pid_exists`) → load or create run (frozen window, D: catch-up) → pre-run results → lead step → batches pass A then B, C → per name: sources → fetch → parse → extract → gates → store → coverage → cut-off check before each name → writing phase (writer, card gates, checker, rewrite once) → render draft → state `draft_ready`. Batches run in a thread pool sized by config with a per-host limiter; tests use 1 worker for determinism. Caps are counters in the run record, checked before each spend.

### D8. Extraction model
Amended 2026-12-14 (second time, decision of the project owner): `EXTRACT_PROVIDER` is `openrouter` (default) or `claude-haiku`; GLM and Kimi direct are removed. `clari5.run.services.build_extraction_chain` builds a `clari5.extraction.tiers.TieredClient`: one `OpenAICompatModel` tier per model in `OPENROUTER_MODELS` (default `meta/muse-ember-1.1:free`, `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free`, `moonshotai/kimi-k3`), then a `ClaudeHaikuClient` tier. Each page goes to the first open tier only. A tier closes for the run on a rate or daily limit, refusal, or (paid tier) when `OPENROUTER_PAID_BUDGET_USD` (default 2) is spent, counted from the usage log and OpenRouter prices; a passing error sends only that page on. The Claude steps run `claude -p --model opus --fallback-model sonnet` and rerun on Sonnet when Opus is unusable; the aliases live in `config\run.yaml` `models:`.

OpenRouter requests carry `provider: {data_collection: deny, require_parameters: true}`, so a free model whose hosts train on prompts is refused ("no endpoints") and its tier closes. `ClaudeHaikuClient` runs `claude -p --model haiku --tools "" --strict-mcp-config --setting-sources "" --system-prompt-file` with a secret-free env in an empty work folder (the system prompt goes in a file because `claude` is a `.cmd` wrapper on Windows). The pre-run check passes with a note when the Haiku tier can take over.

`OpenAICompatModel` uses `openai.OpenAI(base_url=OPENROUTER_BASE_URL)` chat completions with `response_format={"type":"json_object"}`, temperature 0.2, `max_tokens` from config, a semaphore for concurrency. Output validated by a pydantic model. `ReplayModel` reads `tests\fixtures\<week>\extraction\<model>\<prompt_version>\<doc_hash>.json`; missing file → `ReplayMismatch("re-record")`. `RecordingModel` wraps live to save answers (for the spike).

### D9. Claude steps and tool server
`CliClaude` runs `claude -p --agent clari5-<role> --permission-mode dontAsk --output-format json` with the prompt on stdin, env `CLARI5_ROLE=<role>` and `CLARI5_RUN_KEY`. The MCP server (`clari5.tools_server`, FastMCP, stdio, registered in `.mcp.json` as `clari5-evidence`) reads `CLARI5_ROLE` and exposes only that role's tools: lead → `write_lead`; writer → `list_findings`, `get_profile`, `write_draft_card`; checker → `list_sentences`, `record_check`. Tool inputs are pydantic models with enums/ID patterns. `ScriptedClaude` performs the same tool calls from a fixture JSON directly against the tool functions, so tests exercise the server's validation without a model.

### D10. Report
Jinja2 renders one HTML file with inline CSS and JS; the edition data is embedded as JSON in a `<script type="application/json">` and the UI (views, menu, filters, search, change-list builder) is vanilla JS. Data escaped with `|tojson`. Change list = JSON downloaded/copied from the page, applied with `clari5 apply-changes <file>`.

### D11. Deck, vault, archive
python-pptx 16:9 deck with the six slides; each Card bullet has a hyperlink run. Vault notes are Markdown with YAML properties and `[[wikilinks]]`. Archive moves the edition folder from `data\editions\active\<key>` to `data\editions\archive\<key>` and flips `archived`; files set read-only.

### D12. Alerts and pre-run check
`Alerter` protocol: `SmtpAlerter`, `TeamsAlerter`, `RecordingAlerter` (tests). Check functions return `CheckResult(name, ok, reason, effect)`; effect drives controller (`stop`, `no_search`, `writer_waits`).

### D13. Protection
`.claude\settings.json` from setup guide §5 (denies for `.env`, gates, rules, tests/gates, rules.yaml). Per setup guide, the Edit/Write deny lines for protected folders are added "when Neeta approves the first version of the gates" — they are written now but the build session itself runs outside the project's Claude settings, so this does not block implementation. `.claude\hooks\guard.py` is a PreToolUse hook: blocks WebFetch/WebSearch unless `CLARI5_ROLE=lead`, blocks Edit/Write to protected paths, blocks reading `.env`. `scripts\git-hooks\pre-commit` (Python) checks staged protected paths against the commit message tag; installed with `git config core.hooksPath scripts/git-hooks`. Because pre-commit cannot read the message, the check runs in a `commit-msg` hook.

### D14. Fixture week
`tests\fixtures\week1\` holds: `web\` (URL → saved HTML/PDF + headers manifest), `feeds\`, `search\` (query → results), `extraction\` recordings, `claude\` scripted lead/writer/checker outputs, `register.yaml` (small: ~8 names across passes), and `expected\data.json` + `expected\coverage.json`. The pipeline test runs the full controller at a fixed clock and compares outputs exactly (volatile fields like timestamps come from the fixed clock).

## Risks / Trade-offs

- [OpenRouter routes the page text to a third provider] → data_collection deny; public page text only; legal owner approved the OpenRouter terms (2026-12-14).
- [Fallback extraction uses the Claude plan] → Haiku runs only when the extraction model fails; calls are logged under the Haiku model.
- [An OpenRouter model ID or JSON mode differs from assumption, or a free model disappears] → model and response_format are configuration; replay tests do not depend on them.
- [trafilatura output varies by version] → pin versions in `uv.lock`; pipeline fixtures store parsed DocumentText expectations only through the end data file.
- [Docling is heavy and slow to import] → PDF parsing runs in a separate process pool and is imported lazily; tests for PDF use the real `extractor\test_report.pdf` marked `slow` and skippable.
- [Scripted Claude cannot test model quality] → live eval harness exists (`tests\evals`, marked `live`, skipped without keys).
- [Thread pool nondeterminism] → results are sorted by name before rendering; tests run 1 worker.
- [P2–P4 assumptions unconfirmed] → values in rules/run config.

## Migration Plan

New application; nothing to migrate. Rollback = do not schedule the tasks. `extractor\` stays untouched.

## Open Questions

- Brave or Tavily, alert channel, backup person, extraction model ID (`OPENROUTER_MODEL`): all configuration values, no code change.
- Final relevance limit and caps: set after the spike.
