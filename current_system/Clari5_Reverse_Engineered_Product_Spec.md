# Clari5 FinCrime Research Agent: Reverse-Engineered Product Spec

**Status:** Draft v0.2, 12 December 2026 (adds the current approval: Claude Pro plan)
**Basis:** the five files in `current_system`, the Project goal ("Create a harness with Google Harness2 for a research agent to generate reports for financial industry"), and the public Harness² documentation.

**How to read the labels**
- **Observed:** seen directly in a file.
- **Inferred:** my reconstruction. Confirm before relying on it.
- **Proposed:** new design for the target product.

Market facts inside the source reports have **not** been re-verified here.

## 0. Gaps in the source material

| Missing | Effect on this spec |
|---|---|
| The original weekly research prompt | Reconstructed from the audit's quotes and from the report's layout |
| The 26 November 2026 dashboard (117 cards) | The audit and coverage figures come from your audit and workbooks, not from my own check. The dashboard in the folder is dated 6 March 2026 |
| "Run 1" records (R1-001 onward) | Only the comparison workbook summarises them |
| Portal backend code | Only the static HTML front end is available |

## 1. Current system (as is)

### 1.1 Components

| Component | What it does | Evidence |
|---|---|---|
| Weekly FinCrime Intelligence report | One self-contained HTML file with 12 tabs, produced from one large prompt | Observed: report. Single prompt: audit |
| Market Intelligence Portal (`pmi-portal-v4`) | Competitor tracking for 5 vendors: brief, implications, watch, roadmap signals, product inventory, archive, sources | Observed |
| Prompt Quality Audit | Scores the weekly prompt 4/10 overall and supplies an untested rewrite | Observed |
| Coverage Gaps workbook | Names asked versus names that appear in the report | Observed |
| India/MENA comparison workbook | Compares that report with "Run 1" records for 26 banks | Observed |

### 1.2 Weekly report

- **Tabs:** Executive Summary, Journals, Analysts, Banks, Competitors, Emerging Players, Regulatory, Beyond Banking, Fraud Trends, Product Innovation, Regional Trends, New Ideas.
- **Card:** title, tag, region, source and type, insight, implication for Clari5, action.
- **Tags:** Pitch-Ready, Demo-Worthy, Roadmap Signal, Parking Lot. The audit says they have no definitions.
- **Regions:** Global, India, MENA, APAC, Europe, Australia, US.
- **Research rule:** past 7 days, then fall back to 30 (workbook and audit).
- **Sources:** named in text. The 6 March file has **no hyperlinks**.

### 1.3 Portal

- **Tracked:** BioCatch, NICE Actimize, Feedzai, Group-IB, LexisNexis Risk Solutions.
- **Signal record:** date, confidence label (Verified, Corroborated, Alert, Unconfirmed), type (product, expansion, funding, regulatory), region, summary, source link, primary or secondary.
- **Functions:** feed filters, add a signal to a roadmap list, export that list as CSV. PDF export and email digest buttons are shown; I found no script behind them.
- **Sources tab:** Firecrawl (page scrape) and Tavily (web search), mostly weekly. It states that the full Celery pipeline is still waiting for an Anthropic key.
- **Inferred:** the July 2026 content was assembled by hand-run tool calls and a 3-month backfill, not by a running pipeline.
- **Freshness:** content stops in early July 2026, five months ago.

### 1.4 Reconstructed flow (inferred)

```
Prompt or source list
   -> web search / page scrape (Tavily, Firecrawl)
   -> model writes cards (implication + action for Clari5)
   -> static HTML
   -> manual review and separate audit
```

There is no stored research state, coverage log, link check or week-to-week comparison in any of the files.

### 1.5 Defects the product must fix

| # | Defect | Evidence |
|---|---|---|
| D1 | Claims cannot be checked: no links in the report | Observed |
| D2 | Low coverage: 41 of 112 listed entries appear (37%), and a passing mention counts | Coverage workbook |
| D3 | Old items presented as new | Audit, for example a December 2024 funding round shown as 2026 |
| D4 | Card minimums (at least 105) push padding and repeats | Audit |
| D5 | Facts and predictions are mixed | Audit |
| D6 | Contradiction across outputs: the portal calls the UAE the first country to ban OTP for banking; the March report says Singapore and Malaysia had already banned SMS OTP | Observed in both |
| D7 | Contradiction inside one report: Sardine appears with a "$70M Series C" and a "$185M Series C" | Observed |
| D8 | A draft rule is headlined as a mandate (RBI July 2026 directions) | Observed: March report |
| D9 | "Structurally disqualified" is stated as fact about BioCatch data residency, while the same portal lists its residency plans as unconfirmed and unknown | Inferred: conclusion is stronger than the evidence shown |

## 2. Target product

### 2.1 Problem statement

Clari5 sales, product and leadership need a weekly view of fraud, AML, competitor and regulatory change that they can act on and quote. Today's reports look complete but miss most listed names, carry unverifiable or dated claims, and do not rank or assign actions. An error that reaches a bank customer damages credibility.

### 2.2 Goals and targets (targets are proposed)

| Goal | Metric | Baseline | Target |
|---|---|---|---|
| Checkable | Cards with a working link, publish date and event date | 0 links (6 Mar file) | 100% |
| Accurate | Sampled cards where the source supports the claim | Not measured | at least 95% on 20 cards per run |
| Honest coverage | Listed names with a logged search result | No log | 100% of names due that run |
| Fresh | Out-of-window cards without a Late or Background mark | Not measured | 0 |
| Usable | Top 5 actions with an owner and due date | 0 | 5 of 5 |
| Affordable | Cost and run time per report | Not measured | Set after 3 baseline runs |

### 2.3 Non-goals (v1)

- **Automatic external distribution.** A person approves before anything is shared.
- **Self-modifying behaviour in production.** Harness² changes are reviewed offline first.
- **A full portal rebuild.** v1 feeds the report and a structured data file the portal can later read.
- **Paywalled analyst content** that Clari5 has not licensed.
- **Bank internal or customer data.** Public sources and an approved Clari5 product profile only.

### 2.4 User stories

- As a **sales lead**, I want signals by account and region, with evidence, so that I can open a conversation with a bank.
- As a **product manager**, I want competitor releases compared with the Clari5 feature inventory, so that I do not plan what already exists.
- As a **compliance lead**, I want new directives with dates and draft or final status, so that I quote them correctly.
- As a **leader**, I want the five actions and what changed since last week, so that I can decide quickly.
- As a **report reviewer**, I want to open each claim's source and see what was not searched, so that I can approve or reject it.
- As a **report reviewer**, I want a failed or empty search shown as such, so that silence is not mistaken for "nothing happened".

### 2.5 Requirements

#### P0: must have

| ID | Requirement | Acceptance criteria |
|---|---|---|
| R1 | **Run configuration:** run date, window, watchlists with tier and cadence, readers, Clari5 profile | One run date drives the window. Lists are deduplicated (Group-IB appears once) |
| R2 | **Three research passes:** regulators and fraud trends; banks; competitors, analysts, startups, journals | Each pass saves notes and can be re-run alone |
| R3 | **Evidence store:** one record per finding | URL, publish date, event date, source tier, excerpt, and whether the page was opened. Snippet-only items cannot become cards |
| R4 | **Verification gate** in code, separate from the writing model | Rejects dead links, missing dates, out-of-window items and duplicates. A failed card is listed with its reason |
| R5 | **Claim rules** | Primary source for headline numbers. Vendor claims labelled. Judgment marked "Analyst view". Draft, final and reported status shown. Conflicting figures shown together |
| R6 | **Coverage log** | Name, searched (yes/no), result, link, date. Every unsearched name is listed |
| R7 | **Report** from a saved HTML template | Top 5 actions, changes since last report, regulatory, banks, competitors and startups, fraud and product signals, 0 to 3 new ideas, background and coverage. At most 40 cards, no minimums, region filter |
| R8 | **Human approval** | Report stays "Draft" until a named reviewer approves. Customer names are checked against an allow list (Mashreq is recorded as a Clari5 customer) |
| R9 | **Untrusted web content** | Page text cannot change instructions or trigger tools. A seeded injection test page passes |

#### P1: next

- Week-to-week memory: seen items, open actions, corrections.
- Portal data export using the existing signal record.
- Clari5 feature-inventory check before any "gap" or "new idea".
- Sources in Arabic, Thai, Bahasa and Vietnamese.
- Tender and RFP tracking; win and loss view for battlecards.
- AML depth: sanctions, KYC, transaction monitoring, trade-based laundering.

#### P2: design for, do not build

- Live portal with alerts and email digest.
- Other financial-industry clients with their own watchlists and profiles (keep Clari5 specifics in configuration).
- Scheduled monthly patent and journal review.

## 3. Harness design and Harness²

### 3.1 What Harness² is

Harness² is an open-source research framework from Google Cloud AI Research (Apache 2.0, not an officially supported Google product). It edits an agent's harness while model weights stay fixed, using a Propose, Probe, Compose loop with no ground-truth feedback.

**Consequence (inferred):** it is an optimiser for a harness that already works, not the runtime for a production research agent. So build the baseline agent first, then tune it.

### 3.2 Proposed content of the eight components

| Component | Research agent content |
|---|---|
| System prompt | Role, readers, evidence rules (from the audit rewrite) |
| Guardrails | R5, R8, R9. **Frozen**: the optimiser may not edit these |
| Memory | Seen items, watchlists, corrections, open actions |
| Tool guidance | Search order, source tiers, when to open a page |
| Subagents | One per research pass, plus an independent verifier |
| Skills | Card writing, regulatory reading, competitor profiling |
| Scripts | Link check, date window, dedupe, coverage log, HTML render. **Gate scripts frozen** |
| Plugins | Logging, cost limits, network allow list |

### 3.3 Constraints from the Harness² documentation

| Constraint | Action |
|---|---|
| Linux with Python 3.12 and uv; Node.js 20+ and Google Cloud CLI for model runs | Use WSL2 or a Linux VM, not native Windows |
| Executors are OpenCode (default) or Codex | Baseline agent must run on one of them |
| Provided configuration uses Vertex AI | Set up a Google Cloud project and budget |
| Documented benchmarks are LAB, JobBench and WorkBuddy-Bench; I found no documented way to add a custom task | **Spike needed** to write a research-report benchmark adapter |
| Executor network access is unrestricted; Codex runs with its sandbox disabled | Run in an isolated VM with no Clari5 secrets or internal network |
| Edits are not checked against correct answers | Score every candidate on our own test set; adopt only if it beats baseline and keeps all gates |

### 3.4 Current approval: Claude Pro plan

**Decision (from the report owner, 12 December 2026):** the current approval is the Claude Pro plan. No API or cloud budget is recorded as approved.

| Area | Under Pro only |
|---|---|
| Baseline agent | **Possible.** Build it as a Claude Code project (instructions, skills, subagents, scripts, hooks), run by one person on their own account |
| Usage | Claude Code and the Agent SDK draw on the plan's usage limits. Pro is not listed as including API credits |
| Shared or unattended service | **Not covered.** Anthropic's documentation says products and services, including Agent SDK ones, should use API key authentication |
| Harness² tuning | **Not covered as documented.** Its executors are OpenCode or Codex and its provided setup uses Vertex AI, billed separately |
| Terms | Pro is under the Consumer Terms. Confirm that Clari5 business use and data are acceptable, and check the model-training privacy setting |

**Effect on the plan (proposed):** phases 0 and 1 run on Pro with a person starting each pass. Phase 2 and any scheduled or shared service wait for separate approval of API or cloud spend. Because the Project goal names Harness², that approval is needed before the goal can be met as written.

### 3.5 Proposed architecture

```
Run config + watchlists + Clari5 profile
  -> Planner
  -> Pass A | Pass B | Pass C  (search, open, record)
  -> Evidence store + coverage log
  -> Verification gate (code) + independent verifier
  -> Ranker and writer -> draft HTML + data file
  -> Human approval -> published report

Offline: run traces + frozen test set -> Harness2 -> candidate harness
         -> score -> human review -> adopt or reject
```

**Test set (proposed):** 3 frozen weeks of saved pages with known findings, planted traps (old item dated as new, duplicate, draft rule, dead link, injection text) and a reviewer scoring sheet.

## 4. Delivery plan (proposed, durations are rough)

| Phase | Scope | Exit test | Estimate |
|---|---|---|---|
| 0 | Decide open questions; run the audit's rewritten prompt once on Pro; Harness² offline demo (needs no model key) and adapter design | Go or no-go on Harness² | 1 week |
| 1 | P0 baseline agent in Claude Code on Pro, started by a person | 3 consecutive weekly runs meet the accuracy and link targets | 3 to 4 weeks |
| 2 | Test set and Harness² tuning (**needs API or cloud approval**) | A candidate beats baseline with no gate failures | 2 to 3 weeks |
| 3 | P1 and portal feed | Reviewer sign-off | Later |

## 5. Risks

- **Harness² may not fit.** Fallback: keep the baseline agent and tune it by hand against the same test set.
- **Scope is too wide** for one weekly run (112 listed entries). Use tiers and monthly cadence.
- **Scraping limits:** some sources are paywalled or need a browser (LexisNexis careers page).
- **Confidentiality:** customer names and strategy could reach a third-party model or a shared report.

## 6. Open questions

| Question | Owner | Blocking? |
|---|---|---|
| Is the product only the weekly report, or does it also replace the portal pipeline? | Stakeholder | Yes |
| Can you supply the original prompt, the 26 November dashboard and the Run 1 records? | Report owner | Yes, to close section 0 |
| **Answered:** current approval is Claude Pro. Can API or Vertex AI spend be approved for Harness² and any shared service? | Stakeholder | Yes, for phase 2 |
| What is the confirmed Clari5 product profile, priority account list and nameable customers? | Product, legal | Yes |
| Who reviews and approves each week, and how long can they spend? | Stakeholder | Yes |
| Is Harness² a hard requirement or a preference? | Stakeholder | Yes |
| May scraped content be stored, and under which site terms? | Legal | No |
| What is the budget per run? | Stakeholder | No |

## Sources

**Project files:** `Clari5_FinCrime_Intel_2026-03-06.html`, `pmi-portal-v4 (2).html`, `Clari5_Prompt_Quality_Audit.pdf`, `Clari5_Coverage_Gaps (2).xlsx`, `India_MENA_Workbook_vs_Run1_Comparison.xlsx`.

**Claude plan:** [Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan), [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).

**Harness²:** [README](https://github.com/google-research/harness2), [setup guide](https://raw.githubusercontent.com/google-research/harness2/HEAD/docs/SETUP.md), [paper](https://arxiv.org/abs/2610.14224). Read through a fetch tool that returns summaries and stored copies, so check the repository before building.
