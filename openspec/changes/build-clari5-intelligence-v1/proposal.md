# Proposal: Build Clari5_Intelligence v1

## Why

Clari5 leadership needs one weekly, quotable view of what changed outside the company (regulators, banks, competitors, analysts, journals) and what to do about it. A claim that looks cited but is wrong is the worst failure, and about 115 watched names do not fit one model context, so the research must be done in code with exact quotes and checked by code before any Claude-written sentence reaches a reader.

Sources of truth:
- Product spec v1.4: `C:\Projects\Clari5\Clari5_Weekly_Intelligence_Product_Spec.html`
- Agent architecture spec v0.4: `C:\Projects\Clari5\Clari5_Agent_Architecture_Spec.html`
- Setup guide v1.2: `C:\Projects\Clari5\Clari5_Setup_Guide.html`

## What Changes

- New Python 3.12 application in `C:\Projects\Clari5\Clari5_Intelligence\` (takes the place of the specs' `src\` folder). Package and CLI are named `clari5`. Runtime data lives in `C:\Projects\Clari5\data\`, the Obsidian vault in `C:\Projects\Clari5\vault\`.
- A run controller that starts each Sunday night, freezes the window, holds a lock, runs batches, applies caps and the 05:00 cut-off, and resumes.
- Research intake from feeds, listing pages, a search API (Brave or Tavily), OpenAlex/Crossref and vulnerability feeds; a polite, safe fetcher that saves snapshots by content hash.
- Parsing of HTML (trafilatura) and PDF (Docling, reusing `extractor\docling_praser.py` options) into document text with positions and pages.
- Extraction of Findings by the extraction model (OpenRouter free models, then Kimi K3 on OpenRouter up to a per-run budget, then Claude Haiku; one model reads each page) with exact quotes and relevance scores; code gates for quotes, dates, numbers, names, duplicates and instructions, all driven by one rules file.
- A SQLite Store (WAL, FTS5) and snapshot files; coverage log with one list of result codes.
- Three short Claude steps (lead, writer, checker) that use an MCP evidence tool server as their only access to the Store.
- An offline interactive HTML Report with two front views, 12 menu entries, filters and search; a JSON data file; a review flow; a slide deck; Obsidian notes; a 31-day active month and archive.
- Pre-run check and alerts; protected gates; offline pipeline, gate, break-the-gate and run-control tests.

Not in this change (architecture spec §13): Qdrant and Docker, chat panel, Phase 2 backlog, automatic sending outside Clari5, paywall or sign-in bypass, editing Cards in Obsidian, a second automatic research round.

## Capabilities

### New Capabilities
- `run-control`: weekly run key, frozen window, lock, batches and states, caps, cut-off, resume and catch-up.
- `source-register`: Watchlist and Sources register with tiers, aliases, domains, feeds and due-name selection.
- `research-intake`: search, feeds, listing pages, journal and vulnerability sources, and safe fetching with result codes.
- `document-parsing`: HTML and PDF to document text with character positions and page numbers.
- `kimi-extraction`: Finding extraction and relevance scoring by the extraction model chain under a fixed contract, caps and recordings.
- `rules-and-gates`: one rules file and the code gates for quotes, dates, numbers, names, duplicates, instructions and Cards.
- `evidence-store`: the Store of runs, snapshots, Findings, Cards, coverage, feedback and its search.
- `claude-steps`: the lead, writer and checker steps and the evidence tool server they use.
- `report-render`: the interactive HTML Report and the edition data file.
- `review-and-feedback`: Report states, reviewer change lists, approval, publish and the feedback log.
- `deck-vault-archive`: slide deck, Obsidian notes, the 31-day active month, archive and restore.
- `alerts`: pre-run check and alert delivery.
- `security-boundaries`: untrusted web text, key isolation, vendor data boundaries and protected gates.

### Modified Capabilities
- None. The project has no existing specs.

## Impact

- New code folder `C:\Projects\Clari5\Clari5_Intelligence\` (Git repository, Claude Code project with agents, hooks, settings and `.mcp.json`).
- New runtime folders `C:\Projects\Clari5\data\` (store.db, snapshots, runs, `.env`, run.lock; never in Git) and `C:\Projects\Clari5\vault\`.
- Dependencies: docling, httpx, trafilatura, feedparser, openai, pydantic, python-dotenv, jinja2, python-pptx, rapidfuzz, mcp, typer, pyyaml, python-dateutil, hijridate, tenacity, psutil; dev pytest.
- External services (keys supplied later in `data\.env`): OpenRouter (extraction: free models, then Kimi K3 capped at 2 USD a run; Claude Haiku as fallback; Claude Opus with Sonnet fallback for the steps), Brave or Tavily search, Claude Code (`claude -p`), SMTP or Teams webhook.
- `extractor\` stays as reference; its PDF options and hashing are reused.
