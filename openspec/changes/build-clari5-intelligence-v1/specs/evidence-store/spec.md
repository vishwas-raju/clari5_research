# Spec Delta

## Purpose

Keeps all gathered evidence (runs, snapshots, Findings, Cards, coverage, feedback) on this computer so it can be checked, searched, cross-referenced and removed on request.

## ADDED Requirements

### Requirement: Records
The Store SHALL hold Run, Batch, Lead, Snapshot, Finding, Card, Action, Coverage, Edition, Feedback and Alert records. A Finding SHALL hold id, batch, name, category, region, vertical, claim, quotes (text, snapshot, start, end, page), date text, event date, published date, date uncertain, number text, value, unit, period, source rank, paid, preview only, status, relevance and reason, instruction flag, result code, extracted by (model and prompt version) and state.

#### Scenario: Finding traceable to snapshot
- **WHEN** a Finding is read
- **THEN** each quote names a snapshot hash and start and end positions that select the quote text from the document text

### Requirement: Two writers only
Only the run controller and the evidence tool server SHALL write the Store. The Store SHALL use write-ahead logging and a 5-second lock wait.

#### Scenario: Store locked for a moment
- **WHEN** a write meets a lock held for 2 seconds
- **THEN** the write waits and succeeds

### Requirement: Coverage log
The Store SHALL hold one coverage record for each due name and run with result code, pages tried, pages read and queries. Coverage SHALL map to Found, Nothing new, Failed, Not checked (with reason), Partial or Not searched. "Nothing new" SHALL require a finished search and a read or unchanged page for that name.

#### Scenario: Every due name has a result
- **WHEN** a run finishes
- **THEN** each due name has exactly one coverage record

#### Scenario: Blocked site
- **WHEN** every page for a name was refused by sign-in
- **THEN** its coverage is "Not checked" with reason "sign_in", not "Nothing new"

### Requirement: Store search
The system SHALL search Findings by key words over the active 31 days, and over the archive when asked, from the command line. Results that are not on a checked Card SHALL be labelled "Not reviewed".

#### Scenario: Search an unchecked item
- **WHEN** a user searches "UPI fraud" and a match is a Store Finding with no Card
- **THEN** the result shows "Not reviewed"

### Requirement: Source takedown
The system SHALL delete all snapshot files and document text from one source domain on request, keep the Finding records marked "source removed", and log the deletion.

#### Scenario: Takedown
- **WHEN** the legal owner deletes stored copies for risk.net
- **THEN** no snapshot from risk.net remains on disk and the deletion is logged
