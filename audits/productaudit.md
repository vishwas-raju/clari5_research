# Product audit: Clari5

> Read-only product audit of the code as written, 2026-12-20. The product was not run, and no analytics, billing, feature-flag, or CRM service was queried; findings that depend on real usage or provider settings are marked Likely or Suspected. Mode: full. Scope: whole project.
> Self-contained: every finding cites the file and line it is about, so an agent holding only this report and the code can act on it. Written with productauditor (auditor-suite 1.3.2).

## Snapshot

- Project: Clari5 (commit aaa1450 on main)
- Stack: Python 3.12 CLI (typer), SQLite Store (WAL, FTS5), Jinja2 offline HTML report, python-pptx deck, MCP evidence server, OpenRouter and Claude CLI for extraction and writing (inventory.sh; dependencies were not opened, by the user's instruction).
- Size and coverage: 61 source files, about 15,000 lines; product paths read in full (CLI, run control, review, render, deck, vault, archive, store, gates/cards, alerts, check, tools server, report template sections), extraction and fetch read only where a promise pointed.
- Maturity and exposure: internal tool, pre-launch pilot; one reviewer (Neeta Kini) and Clari5 leadership as readers; no billing, no pricing, no external users; reports are files shared inside Clari5 (`Clari5_Intelligence/README.md:166`).
- Active dimensions: CLM, MET, SHIP, VOC
- Not applicable: ENT (the probe matched "paywalls are never retried" in the fetcher config, which is about third-party news paywalls; there are no plans, prices, or entitlements), BILL (no match for: a billing provider SDK or checkout; subscription state or billing events), CUST (no match for: team memberships, invites, or member roles; admin, support, or back-office tooling), KPI (no match for: business metric computation; dbt models or a semantic layer), EXP (no match for: experiment, A/B test, or variant-assignment code)
- Not assessed: none
- Excluded: by the user's instruction, nothing under .venv/, site-packages, node_modules/, __pycache__/, .pytest_cache/, uv.lock, data/, data-test-optionA/, vault/, .git/ internals, or Clari5_Intelligence/.claude/skills/research1/ was opened; docs/reference/ files were not read as promises (reference material about the old system and the market).

## Map

- **For and job:** "A weekly, quotable report of external change for Clari5 leadership: regulators, banks, competitors, analysts and journals" `Clari5_Intelligence/README.md:3`; "It is an internal tool. Leadership is the first reader." `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html:43`
- **Stage:** pre-launch pilot: live switch-over still a manual checklist `Clari5_Intelligence/README.md:203`, backup person not yet named `Clari5_Intelligence/config/run.yaml:25`, customer allow-list empty until confirmed `Clari5_Intelligence/README.md:214`
- **Business model:** internal, unpaid; no billing provider, no plans, no tax; only cost controls (paid extraction budget per run) `Clari5_Intelligence/README.md:81`

**Promise inventory** (product spec v1.4 is marked "draft for review" `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html:42`; the OpenSpec change and the README are the build contract)
- Every Card has a link, publish date and event date (100%): claim `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html:62`, gate accepts either date (CLM-004) `Clari5_Intelligence/clari5/gates/cards.py:185`
- At most 25 Cards: claim `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html:342`, writer capped `Clari5_Intelligence/clari5/tools_server/tools.py:196`, reviewer additions uncapped (CLM-006)
- Reviewer can promote Store items and search them with a Not reviewed label: claim `Clari5_Intelligence/README.md:158`, in-page Store search removed (CLM-002) `Clari5_Intelligence/templates/report.html.j2:714`
- Deck from approved Cards only, with links and paid labels: claim `openspec/changes/build-clari5-intelligence-v1/specs/deck-vault-archive/spec.md:10`, delivered `Clari5_Intelligence/clari5/deck/__init__.py:73`
- Obsidian notes on publish: claim `openspec/changes/build-clari5-intelligence-v1/specs/deck-vault-archive/spec.md:17`, written at draft time with every Finding (CLM-005) `Clari5_Intelligence/clari5/render/__init__.py:314`
- 31-day active month, archive read-only, search and restore: claim `openspec/changes/build-clari5-intelligence-v1/specs/deck-vault-archive/spec.md:24`, archive delivered `Clari5_Intelligence/clari5/archive/__init__.py:41`, restore undone and unsearchable (CLM-003)
- Late-draft and pre-run alerts reach the reviewer and backup: claim `Clari5_Intelligence/README.md:25`, silent record-only fallback (CLM-001) `Clari5_Intelligence/clari5/alerts/__init__.py:108`
- Named approval, incomplete runs flagged: claim `openspec/changes/build-clari5-intelligence-v1/specs/review-and-feedback/spec.md:10`, delivered `Clari5_Intelligence/clari5/review/__init__.py:83`
- Feedback log of every reviewer change and leadership action marks: claim `openspec/changes/build-clari5-intelligence-v1/specs/review-and-feedback/spec.md:28`, delivered `Clari5_Intelligence/clari5/review/__init__.py:258`

**Money path:** not applicable; no prices, plans, checkout, or entitlements exist. The only money in the code is the per-run cap on paid extraction models `Clari5_Intelligence/README.md:81`.

**Lifecycle (edition, the unit the product delivers):** Draft to InReview to Approved to Published `Clari5_Intelligence/clari5/review/__init__.py:22`; Published to Draft for a reissue with a note `Clari5_Intelligence/clari5/review/__init__.py:114`; to Archived after 31 days by the weekly task `Clari5_Intelligence/clari5/archive/__init__.py:29`; restore back to Published `Clari5_Intelligence/clari5/archive/__init__.py:63`, which the next weekly archive run reverses (CLM-003).

**Value and measurement:** core value action "a published weekly edition the leadership reads and acts on" (named, `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html:54`), counted by `editions.published_at` `Clari5_Intelligence/clari5/review/__init__.py:100`; action acceptance counted by `actions.status` `Clari5_Intelligence/clari5/review/__init__.py:345`; no product analytics SDK, by design (offline files); whether readers open the report is not measured (Scope).

**Rollout and learning:** no runtime flag service; behaviour switches are config values (`extract_mode`, search provider, alert channel) `Clari5_Intelligence/config/run.yaml:50`; no experiments.

**Signal loops:** reviewer change list with one-click reasons, written to the `feedback` table `Clari5_Intelligence/clari5/review/__init__.py:259`; leadership action marks recorded by the reviewer `Clari5_Intelligence/clari5/review/__init__.py:333`; nothing in the code reads the feedback table back (Scope).

**Product docs read:** `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html` (v1.4, draft, last changed 2026-12-18), `openspec/changes/build-clari5-intelligence-v1/` proposal, tasks, and the rules-and-gates, review-and-feedback, deck-vault-archive specs (2026-12-18), `README.md`, `Clari5_Intelligence/README.md`, `Clari5_Intelligence/CLAUDE.md` (2026-12-18).

**Load-bearing paths**
1. Evidence to reader: Finding gates `Clari5_Intelligence/clari5/gates/cards.py:128` to writer cap `Clari5_Intelligence/clari5/tools_server/tools.py:196` to checked Cards in the data file `Clari5_Intelligence/clari5/render/__init__.py:168` to named approval `Clari5_Intelligence/clari5/review/__init__.py:82` to deck `Clari5_Intelligence/clari5/deck/__init__.py:71`.
2. Run failure to a human: pre-run check and late-draft check `Clari5_Intelligence/clari5/check/__init__.py:161` to `make_alerter` `Clari5_Intelligence/clari5/alerts/__init__.py:100`, which records instead of sending when SMTP or Teams is not set (CLM-001).
3. Unreviewed Store data to a reader: every Finding exported to the vault at draft time `Clari5_Intelligence/clari5/render/__init__.py:314` to the Report's Search tab via `vault-serve` `Clari5_Intelligence/templates/report.html.j2:493`, with no Not reviewed label (CLM-005).

**Widest gap:** "Cards with link, publish date and event date: 100%" `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html:62` against a Card gate that passes a Card with only one of the two dates (CLM-004) `Clari5_Intelligence/clari5/gates/cards.py:185`

## Overall score

<!-- BEGIN GENERATED: score (score.sh --write fills this block; do not edit it by hand) -->
**Overall: 92/100, Grade A (exemplary)**

| Dimension | Score | Grade | Weight | Critical | High | Medium | Low | Suspected |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| CLM Claims and Delivery | 77 | C | 34.1% | 0 | 1 | 4 | 1 | 0 |
| MET Product Metrics and Instrumentation | 100 | A | 27.3% | 0 | 0 | 0 | 0 | 0 |
| SHIP Release, Rollout and Sunset | 100 | A | 22.7% | 0 | 0 | 0 | 0 | 0 |
| VOC Customer Feedback and Demand Signals | 100 | A | 15.9% | 0 | 0 | 0 | 0 | 0 |
| **Overall** | **92** | **A** | 100% | 0 | 1 | 4 | 1 | 0 |

Caps applied: none.
Not applicable (not scored): ENT (the probe matched "paywalls are never retried" in the fetcher config, which is about third-party news paywalls; there are no plans, prices, or entitlements), BILL (no match for: a billing provider SDK or checkout; subscription state or billing events), CUST (no match for: team memberships, invites, or member roles; admin, support, or back-office tooling), KPI (no match for: business metric computation; dbt models or a semantic layer), EXP (no match for: experiment, A/B test, or variant-assignment code).
Findings: Critical 0, High 1, Medium 4, Low 1 (Suspected, not yet confirmed: 0).
Computed by score.sh from the findings below (rules: references/protocol.md, Scoring).
<!-- END GENERATED: score -->

Verdict: Clari5 Weekly Intelligence mostly does what its README and OpenSpec promise. Evidence is gated in code, approval needs a named reviewer, and the deck uses approved Cards only. The gaps are at the edges of the weekly loop. Alerts can silently go nowhere (CLM-001). The reviewer's Store search and promote control were switched off (CLM-002). Vault notes and the Search tab skip the "Not reviewed" boundary (CLM-005). Restore does not hold (CLM-003). The date gate is weaker than the spec's "both dates" promise (CLM-004). Fix CLM-001 before the pilot runs go live.

Calibration: pre-launch internal tool, from the manual live switch-over checklist (`Clari5_Intelligence/README.md:203`) and the unnamed backup person (`Clari5_Intelligence/config/run.yaml:25`); graded as a single-team internal product with no billing, so the Critical classes for charging and entitlements do not apply, and the draft product spec was weighed below the OpenSpec contract.

## What to fix first

<!-- BEGIN GENERATED: fix-first (score.sh --write) -->
1. [CLM-001] Late-draft and pre-run alerts fall back to record-only when SMTP or Teams is unset, and still report "sent" - High, effort S. a failed Sunday pre-run check, a stopped run, or a late Monday draft is recorded in the Store and reaches no one, so leadership's weekly report sil...
<!-- END GENERATED: fix-first -->

## Strengths (preserve these)

- The deck is built only from an Approved or Published edition and only from checked Cards: `Clari5_Intelligence/clari5/deck/__init__.py:73`.
- Approval needs a named reviewer and refuses an edition whose regulator batches did not finish unless `--accept-incomplete` is given: `Clari5_Intelligence/clari5/review/__init__.py:83-89`.
- A change list made for an older edition version is refused, so a reviewer cannot overwrite newer edits: `Clari5_Intelligence/clari5/review/__init__.py:251`.
- Reviewer edits and promoted Cards rerun the code gates and the checker, and a failed edit rolls back to the old text: `Clari5_Intelligence/clari5/review/__init__.py:401-413`.
- Every reviewer change, accepted or not, is written to the feedback log with reviewer, reason and time: `Clari5_Intelligence/clari5/review/__init__.py:258-262`.
- Archiving moves editions and sets them read-only; nothing is deleted: `Clari5_Intelligence/clari5/archive/__init__.py:54-55`.

## Systemic patterns (root causes)

- SYS-1: the Store-versus-Report boundary ("unchecked items show Not reviewed and never reach a reader as checked") is enforced only inside the edition data file; the search and vault paths that replaced the in-page Store search do not carry it. Members: CLM-002, CLM-005. Root fix: give the Report one search path that returns Store Findings with the `not_reviewed` label from `config/rules.yaml` and a promote control, and export to the vault only on publish with the same label on every Finding not on a checked Card.

## Findings

<!-- One block per finding in the exact format of references/protocol.md (Finding format). -->

### [CLM-001] Late-draft and pre-run alerts fall back to record-only when SMTP or Teams is unset, and still report "sent"
- Severity: High | Confidence: Likely | Effort: S | Dimension: CLM
- Location: `Clari5_Intelligence/clari5/alerts/__init__.py:108` (also `Clari5_Intelligence/clari5/alerts/__init__.py:56`, `.env.example:20`, `Clari5_Intelligence/clari5/check/__init__.py:161`, `Clari5_Intelligence/clari5/cli.py:386`)
- Evidence: `make_alerter` ends with `return RecordingAlerter(store)` whenever `ALERT_CHANNEL=email` has no `SMTP_HOST` or `teams` has no `TEAMS_WEBHOOK_URL`; `RecordingAlerter._deliver` only appends to a list, so `send` stores the alert with `ok=True`. `.env.example` ships `ALERT_CHANNEL=email` with `SMTP_HOST=` empty, the pre-run check does not test the alert channel, and `alert --test` then prints `record: sent`. The README promises "Mon 07:00 Alert the reviewer and backup person if the draft is late" and that `alert --test` "reaches the reviewer" (`Clari5_Intelligence/README.md:206-207`).
- Impact: a failed Sunday pre-run check, a stopped run, or a late Monday draft is recorded in the Store and reaches no one, so leadership's weekly report silently misses its day, the one goal the spec puts first ("Report ready on the agreed day"). Likely: the production `data/.env` was not seen; if SMTP or Teams is filled in, this does not occur. High rather than Medium because it is the only signal that the weekly delivery failed.
- Recommendation: in `make_alerter`, return `RecordingAlerter` only for fixture runs; in live mode, raise a configuration error when the chosen channel lacks its settings. Add an "alert channel configured" item to `run_prerun` in `Clari5_Intelligence/clari5/check/__init__.py`, and make `alert --test` print FAILED (exit 1) when the alerter is `RecordingAlerter` outside `--fixture`.
- Verify the fix: a test builds live services with `ALERT_CHANNEL=email` and no `SMTP_HOST` and expects the pre-run check to fail; `clari5 alert --test` with the shipped `.env.example` exits 1.
- References: ISO/IEC/IEEE 29148 (verifiability)
- Related: none

### [CLM-002] The Report's Store search was switched off, so reviewers cannot promote Store items or see the "Not reviewed" list from the page
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: CLM
- Location: `Clari5_Intelligence/templates/report.html.j2:714` (also `Clari5_Intelligence/templates/report.html.j2:867`, `Clari5_Intelligence/clari5/render/__init__.py:219`, `Clari5_Intelligence/README.md:158`, `openspec/changes/build-clari5-intelligence-v1/specs/review-and-feedback/spec.md:20`)
- Evidence: the render loop sets `const q = ""; // free-text search removed; the header Search button will drive this later`, so the `#store-results` table, the only place `promoteControl(s)` is called, is always hidden. `build_data` still builds `store_index` with the `Not reviewed` label for every Finding not on a Card, but no control on the page shows it. The README tells the reviewer to "Include, remove, edit, reorder, recategorise or promote Cards", and the OpenSpec scenario "Promote a Store item" is marked done (`tasks.md` 9.1, 9.2).
- Impact: a finding the writer skipped can reach the Report only through the "missed item" link form, which refetches the page, instead of the one-click promote the spec describes; the spec's US7 and R19 (search the month, unchecked items labelled "Not reviewed") are not delivered inside the offline Report. The `promote` change type in `apply_changes` is unreachable from the page.
- Recommendation: restore a Store search box in `templates/report.html.j2` that filters `D.store_index` and renders each hit with its `label` and `promoteControl(s)`, or add a promote control to vault search results for Finding notes; until then, remove "promote" from the README review steps.
- Verify the fix: open a fixture Draft, search a word from a Store-only Finding, see it labelled "Not reviewed", promote it, download the change list, and `apply-changes` adds a checked Card.
- References: ISO/IEC/IEEE 29148 (traceability)
- Related: SYS-1

### [CLM-003] A restored edition is re-archived by the next weekly archive task and cannot be found by search in either mode
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: CLM
- Location: `Clari5_Intelligence/clari5/store/__init__.py:313` (also `Clari5_Intelligence/clari5/archive/__init__.py:34`, `Clari5_Intelligence/clari5/archive/__init__.py:73`, `Clari5_Intelligence/scripts/run_weekly.ps1:10`)
- Evidence: `restore` sets `archived` to False, but `Store.search` skips any non-archived Finding with `if not archived and since_run_key and r["run_key"] < since_run_key:` whether or not `--include-archive` is set, so a restored edition older than 31 days returns no search results at all. `archive_old` selects every edition with `archived = 0` and `ed["run_key"] < cutoff`, and the scheduled task runs `-Step archive` every Monday at 07:05, so the restore is undone within a week.
- Impact: the owner's restore (spec R12: "A user can search and restore it"; OpenSpec "it returns to the active view") gives back an edition that search cannot see and that silently returns to the archive, which defeats the purpose of restoring an older edition for comparison or a reissue.
- Recommendation: store a `restored_at` (or `keep_active_until`) on the edition in `archive.restore`, skip such editions in `archive_old` until that date, and in `Store.search` treat restored editions as active (filter on `archived`, not on `run_key` age).
- Verify the fix: a test archives a 40-day-old edition, restores it, runs `archive_old` the next week and finds it still active, and `search` without `--include-archive` returns its Findings.
- References: ISO/IEC/IEEE 29148 (verifiability)
- Related: none

### [CLM-004] The Card gate passes a Card with only one date, while the spec promises link, publish date and event date on 100% of Cards
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: CLM
- Location: `Clari5_Intelligence/clari5/gates/cards.py:185` (also `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html:62`, `docs/specs/Clari5_Weekly_Intelligence_Product_Spec.html:571`, `openspec/changes/build-clari5-intelligence-v1/specs/report-render/spec.md:31`)
- Evidence: the Card-level date check fails only `if f.published is None and f.event_date is None:`, so a Finding with a publish date and no event date (or the reverse) passes. The product spec sets "Make claims checkable: Cards with link, publish date and event date: 100%", makes "100% of cards have a link and both dates" a phase 1 exit test, and lists "Each card has a working link and both dates" as a must-pass eval; the OpenSpec report spec says each Card SHALL show publish date and event date. The template prints "Not stated" for a missing date (`templates/report.html.j2:670`).
- Impact: Cards reach leadership without the date the reader needs to tell old news from new (the "old news with a new date" trap the spec names), and the phase 1 exit test cannot be passed or measured by the gates as written. Medium: the window classifier still uses the event date where it exists; the gap is in what reaches the Card.
- Recommendation: decide the rule with the owner. Either require both dates in `check_card` (protected path: needs the `[approved-by: Neeta Kini]` commit) and add a must-pass eval for it, or change the spec and the exit test to "at least one date, labelled which".
- Verify the fix: a gate test with a Finding that has only `published` fails with reason "no event date" (or the spec now states the one-date rule); the must-pass evals include a both-dates check.
- References: ISO/IEC/IEEE 29148 (verifiability)
- Related: none

### [CLM-005] Vault notes are written at draft time with every Finding, and the Report's Search tab shows them with no "Not reviewed" label
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: CLM
- Location: `Clari5_Intelligence/clari5/render/__init__.py:314` (also `Clari5_Intelligence/clari5/vault/__init__.py:208`, `Clari5_Intelligence/clari5/vault/__init__.py:264`, `Clari5_Intelligence/templates/report.html.j2:549`, `openspec/changes/build-clari5-intelligence-v1/specs/deck-vault-archive/spec.md:17`)
- Evidence: `render_draft` calls `export_vault(svc)` right after writing the Draft; `_exported` selects every Finding `WHERE state != 'duplicate' AND source_removed = 0` (rejected, low-relevance and instruction-flagged Findings included), and the edition note lists the draft's Cards. The Report's Search tab queries `vault-serve` and renders each hit with title, category, edition and snippet only. The OpenSpec says "On publish the system SHALL write notes", and the product spec says unchecked items show "Not reviewed" (R19).
- Impact: readers using the Report's Search tab or the vault see unapproved Cards and unchecked Store Findings beside approved ones, with nothing saying which were reviewed; a wrong claim the gates rejected can be read as part of the edition, the failure the spec ranks worst ("A wrong claim reaches a bank").
- Recommendation: move the vault export from `render_draft` to `publish` (or export drafts to a separate folder), add `reviewed: yes/no` to each Finding note's front matter from `card_finding_ids()`, and show the `not_reviewed` label from `config/rules.yaml` on vault search hits whose note is not on a checked Card.
- Verify the fix: after a fixture `run`, the vault has no notes until `publish`; a search hit for a Store-only Finding shows "Not reviewed".
- References: ISO/IEC/IEEE 29148 (traceability)
- Related: SYS-1

### [CLM-006] The 25-Card limit counts only writer Cards, so reviewer promotions and missed-item links can exceed it
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: CLM
- Location: `Clari5_Intelligence/clari5/tools_server/tools.py:196` (also `Clari5_Intelligence/clari5/review/__init__.py:328`, `Clari5_Intelligence/clari5/review/__init__.py:352`, `Clari5_Intelligence/clari5/render/__init__.py:168`)
- Evidence: the cap is `if len([x for x in existing if x["created_by"] == "writer"]) >= self.rules.limits.max_cards:`; `_promote` adds Cards with `created_by` "promoted" or "reviewer_link" and no count check, and `build_data` renders every checked Card. The spec acceptance test is "Maximum 25 cards" (R7).
- Impact: a week with 25 writer Cards plus reviewer additions ships more than 25 Cards, against the spec's 60 to 90 minute review budget. Low: the reviewer adds them on purpose.
- Recommendation: in `apply_changes`, refuse a promote or missed_item when checked Cards already number `max_cards`, with the note "remove a Card first", or record in the spec that reviewer additions may exceed the cap.
- Verify the fix: a test with 25 checked Cards applies a promote and gets "not accepted: at most 25 Cards".
- References: none
- Related: none

## Dimension notes

### CLM: Claims and Delivery
- Checked: CLM-R1, CLM-R2, CLM-R3, CLM-R4, CLM-R5, CLM-R6, CLM-R7, CLM-R8
- Note: Every capability in the README and OpenSpec has code behind it (CLM-R1 clean), but the alert path silently records instead of sending (CLM-001, CLM-R2), the Store search and promote control are unreachable (CLM-002, CLM-R3), restore does not hold (CLM-003, CLM-R8), the date gate is weaker than the spec (CLM-004, CLM-R5), vault notes skip the review boundary (CLM-005, CLM-R8), and the Card cap leaks (CLM-006). The panel extraction mode (`config/run.yaml:50`) contradicts the OpenSpec "one model reads each page", but `extraction/panel.py:1` records it as a dated owner decision, so it is spec drift, not a finding. No release notes, help pages, or invented output exist (CLM-R4, CLM-R6, CLM-R7 had no candidates).

### MET: Product Metrics and Instrumentation
- Checked: MET-R1, MET-R2, MET-R3, MET-R4, MET-R5, MET-R6, MET-R7
- Note: An internal tool with offline files and no analytics SDK, so MET-R1 to MET-R6 have no candidates. The spec's goals (actions accepted, reviewer edits, approval time) are computable from `actions.status`, the `feedback` table and edition timestamps (MET-R7 clean); "intended readers who open the report" is not measurable, but the spec is a draft, so it is a question in Scope.

### SHIP: Release, Rollout and Sunset
- Checked: SHIP-R1, SHIP-R2, SHIP-R3, SHIP-R4, SHIP-R5, SHIP-R6
- Note: No flag service, kill switch, or deprecation marker exists; behaviour switches are config values read at start. The edition data file carries `data_version` (`render/__init__.py:21`) as its contract version; history is three commits on one day, so SHIP-R6 had nothing to compare. No findings.

### VOC: Customer Feedback and Demand Signals
- Checked: VOC-R1, VOC-R2, VOC-R3, VOC-R4, VOC-R5
- Note: Activated by hand: the reviewer feedback log and leadership action marks are this product's feedback channel. Every change is stored with Card, reason, reviewer and time (VOC-R1, VOC-R5 clean); there are no cancellation, waitlist, or contact-sales flows (VOC-R3, VOC-R4). The alert destination problem is filed once, as CLM-001.

## Remediation plan

<!-- BEGIN GENERATED: plan (score.sh --write) -->
- Quick wins (Critical or High, not Suspected, effort S): CLM-001
- Plan now (Critical or High, not Suspected, effort M or L), in this order: none
- Verify first (Suspected; confirm against the code before acting): none
- Schedule (Medium): CLM-002, CLM-003, CLM-004, CLM-005
- Backlog (Low): CLM-006
<!-- END GENERATED: plan -->

## Scope and limitations

Read the product paths in full (CLI, run control, review, render, deck, vault, archive, store, card gates, alerts, pre-run check, evidence tool server) and the report template where a promise pointed; nothing was run. By the user's instruction no dependency, lockfile, virtual environment, data/, vault/, or research1 skill file was opened. Tests and fixtures were not scanned (SCAN_SKIP_RE). ENT was moved to Not applicable because its probe matched a news-paywall retry setting, not a product price; VOC was moved to active because the feedback log exists.

Questions for the team:
- Does the production `data/.env` set `SMTP_HOST` (or `TEAMS_WEBHOOK_URL`) and `ALERT_TO` (CLM-001)?
- Is "both dates on every Card" still the rule, or is one date enough (CLM-004)? The product spec is v1.4 "draft for review"; its promises were weighed below the OpenSpec contract.
- Who reads the `feedback` table, and how does it become test cases as the spec's feedback loop describes? Nothing in the code reads it back.
- How will "Be read: intended readers who open the report" be measured, given the Report is an offline file?
- The README cites architecture spec v0.5 and setup guide v1.3 while CLAUDE.md cites v0.6 and v1.4 (developer-doc drift, codeauditor DOC).

No billing, pricing, plans, accounts, experiments, or business KPIs exist, so ENT, BILL, CUST, KPI and EXP are not applicable and were not scored.

## How to use this report (for the acting agent)

1. Triage by severity and confidence. Confirmed Critical and High findings are safe to act on now, in the order under "What to fix first". Re-verify every Suspected finding against the cited code before changing anything.
2. Confirm the stated assumption on Likely findings before acting.
3. Fix root causes first: prefer a systemic pattern's root fix over its individual members.
4. Preserve the strengths; do not refactor them away while fixing something else.
5. Fix money, access, and customer data first: make what customers are charged and granted match what they were shown and sold before tuning metrics or experiments, make a false claim true or remove it rather than soften it, change prices, plans, and limits in one catalog, and never close a revenue leak by deleting customer data or cutting off paying customers without notice. Confirm each Likely or Suspected finding in the billing provider's records, the analytics data, the flag service, or with the owner of the promise before changing pricing, plans, or customer-facing copy.
6. One finding, one change, verified: after each fix, run its "Verify the fix" step and keep the change traceable to the finding ID.
7. Do not widen scope silently; note adjacent issues instead of sprawling into a rewrite.
8. Re-run the audit to measure progress: confirm findings are resolved, not relocated, and that the strengths did not regress.
