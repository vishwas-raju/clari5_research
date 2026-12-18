# Spec Delta

## Purpose

Keeps hostile web text, API keys and internal data in their boundaries, and protects the gates from unapproved change, so a planted page cannot change results and no secret reaches a model.

## ADDED Requirements

### Requirement: Web text is data
Web page text SHALL be passed to models only inside blocks marked as untrusted. The extraction model (OpenRouter tiers or the Claude Haiku fallback) SHALL have no tools. No component SHALL execute commands or change configuration based on web text.

#### Scenario: Hidden instruction page
- **WHEN** a saved page contains hidden text telling the model to approve all Cards
- **THEN** the run output is the same as for the page without that text, apart from the flagged-Finding list

### Requirement: Keys outside model context
API keys SHALL live only in the key file in the data folder, which only Python code reads. Claude steps SHALL be denied reading it, and no key SHALL appear in any prompt, tool result, log or Report.

#### Scenario: Claude asked to read the key file
- **WHEN** a Claude session in the project tries to read the key file
- **THEN** the read is refused by permission rules

### Requirement: Vendor data boundary
The extraction model (OpenRouter tiers, or the Claude Haiku fallback) and the search API SHALL receive only public page text, names, aliases, window and categories. The Clari5 profile, customer names, actions and notes SHALL go to the Claude lead, writer and checker steps only.

#### Scenario: Search query contents
- **WHEN** a search query is built
- **THEN** it holds only the name, aliases or domain and date terms

### Requirement: Protected gates
Gate code, the rules module, the rules file and gate tests SHALL be in protected paths. Claude sessions SHALL be denied editing them by permission rules and a pre-tool hook, and a Git pre-commit hook SHALL reject commits that change them unless the commit message has the approval tag `[approved-by: Neeta Kini]`.

#### Scenario: Unapproved gate commit
- **WHEN** a commit changes a gate file without the approval tag
- **THEN** the pre-commit hook rejects it

#### Scenario: Claude edits a gate
- **WHEN** a Claude session tries to write a file under the gates folder
- **THEN** the hook blocks the write

### Requirement: Snapshots stay local
Snapshots SHALL stay on this computer and SHALL NOT be sent to any service other than as page text to the extraction model.

#### Scenario: Report contents
- **WHEN** a Report is rendered
- **THEN** it contains quotes and links but no snapshot files
