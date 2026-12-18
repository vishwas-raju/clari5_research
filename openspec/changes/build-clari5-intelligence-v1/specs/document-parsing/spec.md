# Spec Delta

## Purpose

Turns saved HTML and PDF snapshots into document text with character positions and page numbers, so every quote can be located exactly in its source.

## ADDED Requirements

### Requirement: HTML to document text
The system SHALL extract the main text of an HTML snapshot and its title into document text. The document text SHALL be stored next to the snapshot and be the only text used for extraction and quote matching.

#### Scenario: Newsroom page
- **WHEN** an HTML snapshot of a press release is parsed
- **THEN** document text with the article body and title is stored and boilerplate navigation is excluded

### Requirement: PDF to document text with pages
The system SHALL parse PDF snapshots with tables on and OCR off, and SHALL record for each text item its page number and its start and end character position in the document text. A text item with no page number SHALL be recorded with page "unknown", never page 1.

#### Scenario: Page numbers kept
- **WHEN** a 5-page PDF is parsed
- **THEN** each text span knows its page number 1 to 5

#### Scenario: No page number
- **WHEN** a parsed item has no page provenance
- **THEN** its page is "unknown" and no page citation is allowed for quotes in it

### Requirement: PDF queue limits
PDFs SHALL be parsed in a separate queue of one or two worker processes with a 300-second time limit and a page cap (60 pages by default). A PDF over the cap SHALL be parsed up to the cap with result code `too_large`. A PDF that fails or times out SHALL get `parse_failed`.

#### Scenario: Large PDF
- **WHEN** a 200-page PDF is queued
- **THEN** pages 1 to 60 are parsed and the result code is `too_large` (coverage Partial)

#### Scenario: Parser timeout
- **WHEN** parsing takes longer than 300 seconds
- **THEN** the worker stops and the result code is `parse_failed`

### Requirement: Parse cache by hash
A snapshot whose content hash already has document text SHALL NOT be parsed again.

#### Scenario: Same PDF twice
- **WHEN** the same PDF is found by two names
- **THEN** it is parsed once
