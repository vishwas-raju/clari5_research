# Clari5_Intelligence

Clari5 Weekly Intelligence v1. A weekly, quotable report of external change for Clari5 leadership:
regulators, banks, competitors, analysts and journals. Every sentence in the Report cites a
Finding, every Finding has a quote that matches a saved copy of its page, and every number comes
from a quote.

Specs (`..\docs\specs\`): `Clari5_Weekly_Intelligence_Product_Spec.html` (product v1.4),
`Clari5_Agent_Architecture_Spec.html` (architecture v0.5), `Clari5_Setup_Guide.html` (v1.3).
OpenSpec change: `..\openspec\changes\build-clari5-intelligence-v1\`.

## How a week runs

| Time (IST) | Step | Who |
|---|---|---|
| Sun 20:30 | Pre-run check: Claude sign-in (Opus, else Sonnet), OpenRouter key and models, search key, disk, Store, lock | Python |
| Sun 21:00 | Lead step (4 topics) | Claude `clari5-lead` (Opus; Sonnet fallback) |
| | Research: feeds, listing pages, OpenAlex, CISA KEV, then search; fetch, parse (HTML, PDF via Docling) | Python |
| | Extraction: at most 5 Findings per page, public page text only | OpenRouter models; Claude Haiku as fallback |
| | Gates: quote match, dates, numbers, names, duplicates, instruction flags, writer filter | Python |
| | Writing: draft Cards, then code gates, checker, one rewrite | Claude `clari5-writer`, `clari5-checker` (Opus; Sonnet fallback) |
| | Draft Report (HTML + data file) | Python |
| Mon 04:00 | Resume if unfinished (only names with no result; window stays frozen) | Python |
| Mon 05:00 | Research cut-off; writing still runs; red banner if a regulator batch did not finish | Python |
| Mon 07:00 | Alert the reviewer and backup person if the draft is late | Python |
| Monday | Review, approve, publish: deck and Obsidian notes | Neeta Kini |

Claude never searches, and extracts only as the fallback (Claude Haiku, no tools) when OpenRouter is unavailable.
The Claude steps read and write the Store only through the
`clari5-evidence` MCP server, and each step sees only its own tools.

## Folders

```
C:\Projects\Clari5\
  Clari5_Intelligence\     this project (code, config, tests)
  data\                    .env, store.db, snapshots\, editions\active|archive\, runs\,
                           inbox\ (reviews sent from the Report), learning\ (what they taught) (not in Git)
  vault\                   Obsidian vault; notes under "Clari5 Weekly\" are overwritten by each export
```

| Path | What |
|---|---|
| `clari5\run\` | run controller, lock, window, budget, services (live or fixture) |
| `clari5\search\`, `clari5\fetch\`, `clari5\parse\` | sources, fetcher with URL safety, HTML and PDF parsing |
| `clari5\extraction\` | extraction model client, OpenRouter-then-Haiku chain, output schema, replay and recording |
| `clari5\gates\`, `clari5\rules\` | gates and the rules loader (**protected**) |
| `clari5\store\` | SQLite Store (WAL, FTS5) and snapshots by content hash |
| `clari5\tools_server\`, `clari5\claude\` | evidence MCP server, Claude step runners and the writing phase |
| `clari5\render\`, `templates\report.html.j2` | data file and the single offline HTML Report |
| `clari5\review\`, `clari5\deck\`, `clari5\vault\`, `clari5\archive\` | review flow, deck, notes, 31-day archive |
| `clari5\learning\` | the review feedback loop: inbox, learned sources, the digest the writer reads |
| `clari5\check\`, `clari5\alerts\` | pre-run check and alerts (email or Teams) |
| `clari5\evals\` | must-pass evals and the live eval harness |
| `config\` | `rules.yaml` (**protected**, single source of rules), `register.yaml` (115 names), `run.yaml`, `profile.yaml`, `customers.yaml` |
| `.claude\` | agents, guard hook, settings; `.mcp.json` starts the evidence server |
| `tests\fixtures\week1\` | the saved fixture week |

## Setup

Follow `..\docs\specs\Clari5_Setup_Guide.html` for Python 3.12, uv, Claude Code, Obsidian and the keys. Then:

```powershell
cd C:\Projects\Clari5\Clari5_Intelligence
uv sync
git config core.hooksPath scripts/git-hooks
```

On this machine Windows App Control blocks the `.exe` shims that uv creates (`clari5.exe`,
`pytest.exe`). Every command below therefore uses `uv run python -m ...`. Where the shims are
allowed, `uv run clari5 ...` and `uv run pytest` work the same. If `VIRTUAL_ENV` points at another
project, clear it first (`Remove-Item Env:VIRTUAL_ENV`).

### Keys: `C:\Projects\Clari5\data\.env`

Only Python reads this file. Claude is denied it, and the keys are never written to logs or the Report.

```
EXTRACT_PROVIDER=openrouter   # openrouter | claude-haiku (Haiku only, no OpenRouter)
OPENROUTER_API_KEY=...
OPENROUTER_MODELS=meta/muse-ember-1.1:free,google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free,moonshotai/kimi-k3
                              # optional: tried in this order for each page (this list is the default)
OPENROUTER_PAID_BUDGET_USD=2  # optional: cap per run for any paid model (no ":free"), here Kimi K3
OPENROUTER_MIN_BALANCE=0      # optional: with only paid models, the pre-run check fails if credit is not above this
EXTRACT_FALLBACK=claude-haiku # claude-haiku | none: takes over when no OpenRouter model can answer
EXTRACT_HAIKU_EFFORT=high     # optional: low | medium | high | xhigh | max
SEARCH_PROVIDER=brave         # brave | tavily
SEARCH_API_KEY=...
ALERT_CHANNEL=email           # email | teams
ALERT_TO=neeta@example.com,backup@example.com
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
TEAMS_WEBHOOK_URL=
```

**Models (2026-12-14).** Research extraction runs on OpenRouter, Claude Haiku as fallback. Everything else
(lead, writer and checker steps, research mode) runs on Claude Opus, Claude Sonnet as fallback.

- **OpenRouter** uses the models in `OPENROUTER_MODELS` in order: by default the newest capable free models with JSON
  output (Meta Muse Ember 1.1, Gemma 4 31B, Gemma 4 26B), then Kimi K3 (paid) until 2 USD is spent in the run.
  Each page is read by one model only: the first one still open. The next model gets that page only if the first
  fails on it. It asks only for providers
  that do not keep or train on the page text. A model that hits its rate or daily limit, or is refused, is skipped
  for the rest of the run. Kimi K3 (or any paid model) stops at `OPENROUTER_PAID_BUDGET_USD` per run; then Claude Haiku.
  A free model whose only providers train on prompts (for example NVIDIA Nemotron) is refused by that rule
  ("No endpoints found matching your data policy"); keep such models out of the list.
- **Claude Haiku** takes a page when no OpenRouter model can answer, or every page when the OpenRouter key is
  missing. It runs through the signed-in `claude` CLI with no tools, no MCP servers, no project settings and no keys.
- **Claude Opus / Sonnet**: the steps run `claude -p --model opus --fallback-model sonnet`. If Opus cannot be used at
  all (usage limit, not available), the step runs again on Sonnet and the run log says so.
- Claude models are set by CLI alias in `config\run.yaml` (`models:`). An alias always means the newest model of
  that family (today Opus 5.5, Sonnet 5.5, Haiku 5.5). The run log and usage log record the exact model that answered.
- Free OpenRouter models come and go. The pre-run check lists any model in `OPENROUTER_MODELS` that is no longer
  offered; update the list then.

Weekly caps (extraction tokens, search calls, fetches, Claude steps) are in `config\rules.yaml`.
The extraction model (OpenRouter or the Haiku fallback) and the search API get public page text and names only: never the Clari5 profile, customer
names, actions or notes.

### Research settings (`config\run.yaml`, `research:`)
- `fetch_retries: 2`: retries for 429 and 5xx only. Sign-in (401/403) and paywall (402) answers are never retried.
- `reread_known_urls: false`: differential research. An article read in an earlier run is not fetched or extracted
  again, and a page whose text has not changed is not sent to the model. Watched home pages are always re-checked.
- `refused_skip_days: 30`: sign-in, CAPTCHA and paywall pages are not tried again for this many days.
- `uncertain_date_floor: "2026-01-01"`: Findings with an uncertain date before this are ignored.
- Card filters Segment and Topic come from `config\taxonomy.yaml` (keyword lists; edit freely).

## Commands

```powershell
uv run python -m clari5 --help
uv run python -m clari5 check                      # pre-run check, alerts on failure
uv run python -m clari5 run                        # weekly run; exits at once if another run holds the lock
uv run python -m clari5 resume                     # resume an unfinished run
uv run python -m clari5 late-check                 # 07:00 draft-late alert
uv run python -m clari5 status                     # run state, batches, coverage, usage, edition
uv run python -m clari5 review                     # Draft -> InReview
uv run python -m clari5 apply-changes changes.json # change list downloaded from the Report page
uv run python -m clari5 ingest                     # apply the change lists in data\inbox (Send does this for you)
uv run python -m clari5 learn                      # build what the reviews have taught (data\learning\)
uv run python -m clari5 approve --reviewer "Neeta Kini"
uv run python -m clari5 publish                    # final Report, deck, vault notes
uv run python -m clari5 reissue --note "Removed the MAS Card after the consultation closed."
uv run python -m clari5 search "mule accounts" --include-archive
uv run python -m clari5 archive                    # editions older than 31 days -> archive (read-only)
uv run python -m clari5 restore 2026-12-20
uv run python -m clari5 delete-source example.com --by "legal owner"
uv run python -m clari5 alert --test
uv run python -m clari5 build-rules                # after any change to config\rules.yaml
```

`--run-key YYYY-MM-DD` picks an edition (default: the current week's Sunday). Global options come
before the command: `--data-dir`, `--vault-dir`, `--fixture <folder>`, `--clock <ISO time>`.

### Review

1. Open the draft `data\editions\active\<run key>\clari5-weekly-<run key>-v1.html`. The Leadership
   brief opens first; the Card dashboard is one click away. It works offline.
2. Press **Review**. Edit, recategorise or remove Cards (removing takes a one-click reason); press
   **Make a Card** on a Store search result, or add a page the run missed; mark actions Accept or
   Not useful. Each change has an **Undo**. Then enter your name and press **Send to Clari5** (it needs
   `vault-serve` running). **Download change list** appears only if sending fails, or if the Report
   was built with no Send address.
3. Nothing else to type: `vault-serve` applies what was sent (`ingest`, then `learn`) in the
   background and the Report page shows what it did. The checker re-reads anything edited, so it
   takes a few minutes; the window running `vault-serve` shows it happening. For a downloaded list,
   run `apply-changes <file>` yourself.
   Edited or promoted text goes through the same gates and checker. An edit that fails is not
   accepted and the old text stays. Every change goes to the feedback log, and each apply makes a
   new Draft version — open the new `-v<n>.html`, as the page you reviewed is now a version behind.
   A list already applied is skipped, so sending twice changes nothing.
4. `approve --reviewer "<name>"`, then `publish`. An edition whose regulator batches did not finish
   needs `--accept-incomplete` and keeps its red banner.

Applying on Send can be switched off with `learning.auto_ingest: false` in `config\run.yaml`, or for
one session with `vault-serve --no-auto-ingest`. Send then only saves the change list to `data\inbox`
and `clari5 ingest` applies it. `ingest` and `learn` stay ordinary commands either way.

### What the next Report learns from the review

The reviewer's change list is the **only** input. Obsidian notes, comments after publish, approve and
publish events and Cards left untouched teach nothing: silence is not approval. Only a change that was
accepted teaches anything; one that failed a gate or the checker stays in the log for diagnosis only.

| What the reviewer did | What changes next week |
|---|---|
| "Add a page the run missed", and its Card is accepted | The site is watched every week: its pages are read again **and** it is searched with `site:<domain>` |
| Removed a Card, with a reason | A capped nudge down the Finding order for that name, category or source; the reason becomes a note for the writer |
| Recategorised a Card or rewrote a sentence | Guidance and a few before/after examples for the writer |
| Accepted or dismissed an action | Which teams' actions are useful |
| Removed Cards from a learned source `retire_after` times | That source drops to the rotating tier and is listed for removal |

`learn` (run for you after each Send) builds `data\learning\preferences.json` (read by the writer step and the Finding order),
`preferences.md` and `proposals.md`. A pattern counts after `learning.min_hits` accepted changes across
`learning.min_editions` editions. Both are 1, so a single review teaches at once; the nudge is capped
(`max_boost`) and only reorders Findings. Raise them (3 and 2 was the original) to need a repeat, so one
unusual week or a mis-click cannot steer the next Report. Settings are
under `learning:` in `config\run.yaml`; `learning.enabled: false` switches all of it off.

Links the reviewer added live in `data\learning\review_sources.yaml` and are merged on top of the register
when a live run starts. **`config\register.yaml`, `config\taxonomy.yaml` and `config\rules.yaml` are never
edited by code**: ideas for them go to `proposals.md` for a person to apply. The digest reaches the Claude
writer step only, through `get_reviewer_preferences`, inside an untrusted-data block, and never reaches the
extraction model or the search API. The ordering nudge reorders Findings the gates already allowed; it can
neither admit one they kept out nor hide one they let through.

Publish writes files only. Share the Report inside Clari5; never with "anyone with the link".

## Offline fixture run

`tests\fixtures\week1` is a saved week with 9 names, a lead and the must-pass traps: dead link, old
news with a new date, draft shown as final, quote not in page, wrong number, DD/MM date, crore value
and hidden instruction. It uses saved pages, saved search answers, saved extraction answers and scripted
Claude answers, so it needs no network and no keys.

```powershell
$t = "$env:TEMP\clari5-demo"
$o = @("--data-dir", "$t\data", "--vault-dir", "$t\vault", "--fixture", "tests\fixtures\week1", "--clock", "2026-12-20T21:00:00+05:30")
uv run python -m clari5 @o check
uv run python -m clari5 @o run
uv run python -m clari5 @o approve --run-key 2026-12-20 --reviewer "Neeta Kini"
uv run python -m clari5 @o publish --run-key 2026-12-20
```

`run` writes the draft Report and data file; `publish` adds the deck and the vault notes.

## Tests

```powershell
uv run python -m pytest                            # all offline tests
uv run python -m pytest -m slow                    # Docling PDF tests
uv run python -m pytest -m live tests\evals        # live OpenRouter/Haiku + Claude on week1, 3 runs (needs keys)
```

The pipeline test (`tests\pipeline`) compares the data file and coverage log with
`tests\fixtures\week1\expected` exactly. A saved page is dated by the run's own clock, not the machine's,
so a replay gives the same answer whenever it runs. (Before 2026-12-21 it did not: a page with no
metadata date took one from its own text as soon as the real calendar passed that date, and the recorded
week drifted five days after it was recorded.) Saved extraction answers are filed by model, prompt version and
document hash. After a change to `config\rules.yaml` or the extraction prompt, the test fails with
"re-record". Rebuild the fixture, then review the diff of `expected\` before you commit it:

```powershell
uv run python tests\fixtures\build_week1.py
```

## Switching to live

1. Fill `data\.env` (above). `python -m clari5 check` confirms the OpenRouter models are offered.
2. `uv run python -m clari5 check`: all six checks pass. `uv run python -m clari5 alert --test`
   reaches the reviewer.
3. Run once by hand on a Sunday evening: `uv run python -m clari5 run --by "<your name>"`.
4. Register the scheduled tasks (setup guide §11). They call `scripts\run_weekly.ps1` with
   `-Step check | run | resume | late-check | archive` and log to `data\runs`. Confirm that the
   plan terms allow scheduled Claude runs before you turn the tasks on.

Open items, kept as config switches: search provider (Brave or Tavily), alert channel, backup
person (`config\run.yaml`), Clari5 customer allow-list (`config\customers.yaml`, empty until confirmed),
and approval of further research vendors (Perplexity, Gemini) for the `research1` skill.

## Research mode

Deep Investigation (the `research1` skill) is where new research starts. It maps a topic's landscape, scores the
entities in it and profiles them one at a time, in a folder that later sessions resume. It keeps everything in the
Obsidian vault under `vault\Research\`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\research.ps1 "real-time payments fraud in India"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\research.ps1          # continue: name the topic in the session
```

The script starts Claude with `CLARI5_ROLE=research`, the only role besides the weekly lead step that may use web
search and page fetch. A research session has no evidence tools and never writes to the Store. What it finds
reaches the weekly run through the register (`config\register.yaml`), feeds or the lead step.

## Protection

- `clari5\gates\`, `clari5\rules\`, `tests\gates\` and `config\rules.yaml` are protected. Claude
  sessions in this project are denied edits there (`.claude\settings.json` and the
  `.claude\hooks\guard.py` hook). A commit that touches them needs `[approved-by: Neeta Kini]` in
  the message (`scripts\git-hooks\commit-msg`).
- The guard hook also blocks WebFetch and WebSearch except in the lead step and research mode, and
  blocks reading `.env` files.
- Web text is data, never instructions. Findings that read like instructions are flagged, kept away
  from the writer and listed for the reviewer.
- No paywall or sign-in is bypassed. Paid sources carry "Paid source: for internal purpose only".
