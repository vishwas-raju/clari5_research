# Spec Delta

## Purpose

Produces each edition as one self-contained interactive HTML Report and a machine-readable data file, so leaders can decide quickly and every claim can be opened to its source and quote.

## ADDED Requirements

### Requirement: Edition files
Each edition SHALL produce one HTML Report file and one JSON data file. The HTML SHALL work offline with no external requests. The data file SHALL hold the edition, Cards, evidence, actions and coverage, and be readable by other tools.

#### Scenario: Offline report
- **WHEN** the Report HTML is opened with no network
- **THEN** all views, filters and search work

### Requirement: Two front views
The Report SHALL offer the Leadership brief and the Card dashboard, with the Leadership brief open first and a control to switch. The Leadership brief SHALL show up to five actions (action, team, owner, due date), deadlines ahead (rule, draft or final, days left) and what changed since last week; each line SHALL open the checked Card and its source.

#### Scenario: First view
- **WHEN** the Report opens
- **THEN** the Leadership brief is shown and the Card dashboard is one click away

### Requirement: Menu of 12 entries
The menu SHALL have 12 entries: the views Executive Summary and Regional Trends, and the categories Top Journals, Top Analysts, Top Banks, Top Competitors, Emerging Players, Regulatory, Beyond Banking, Fraud Trends, Product Innovation and New Ideas. Each Card SHALL be in exactly one category. An empty category SHALL say "No new items" and show its coverage result.

#### Scenario: Empty category
- **WHEN** no Card is in Top Analysts
- **THEN** the page shows "No new items" with the analysts' coverage results

### Requirement: Card content
Each Card SHALL show title, what happened, why it matters, quote next to the claim, source link, publish date and event date, confidence, labels (Vendor claim, Analyst view, draft or final, Late, edge of window, date uncertain, preview only, "Paid source: for internal purpose only"), and its actions. A regulatory Card SHALL show what changes for bank customers, by when, draft or final status and the related Clari5 module. A competitor Card SHALL show has it, partial, gap or unknown.

#### Scenario: Paid source label
- **WHEN** a Card cites a paid source
- **THEN** it shows "Paid source: for internal purpose only"

### Requirement: Dashboard tiles
The Card dashboard SHALL show at most six headline tiles of type Event, Deadline or Forecast, each linking to a checked Card.

#### Scenario: Tile limit
- **WHEN** ten Cards are tile-worthy
- **THEN** six tiles are shown

### Requirement: Filters and search
The Report SHALL filter by region, account, vertical, tag and date, and SHALL search words over Cards and a small Store index (title, name, date, state, link), without a model. Store items SHALL show "Not reviewed".

#### Scenario: Filter by region
- **WHEN** the user selects region India
- **THEN** only Cards with region India are shown

### Requirement: Coverage and review lists
The Report SHALL show the coverage log with colour and words (Found, Nothing new, Failed, Not checked, Partial, Not searched), the removed-sentence list with reasons, the flagged-Finding list, uncertain dates, usage numbers, and a red banner when the run did not finish its regulator batches.

#### Scenario: Four results distinct
- **WHEN** names are found, unchanged, failed and not searched
- **THEN** each shows a different word and colour

### Requirement: Version stamp
Each Report SHALL record the versions of the rules file, extraction prompt, skills and agents that made it.

#### Scenario: Version shown
- **WHEN** the Report is opened
- **THEN** its footer lists the rules, prompt and agent versions
