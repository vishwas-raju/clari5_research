# Spec Delta

## Purpose

Delivers approved editions as a slide deck and Obsidian notes, keeps the last 31 days active, and archives older editions read-only with search and restore.

## ADDED Requirements

### Requirement: Slide deck
On publish the system SHALL make a slide deck from approved Cards only, with slides Title, 5 actions, Changes, Regulation, Competitors and Coverage. Each slide SHALL keep its source links and paid-source labels. Store items that are not reviewed SHALL NOT appear in the deck.

#### Scenario: Unchecked item excluded
- **WHEN** a deck is built for an edition that has Store items not on Cards
- **THEN** none of those items appear in the deck

### Requirement: Obsidian notes
On publish the system SHALL write notes to the vault folder: one note for the edition and one note for each name with Cards, linked to each other, with Card text, links and dates. The next export SHALL overwrite these notes.

#### Scenario: Notes written
- **WHEN** an edition is published
- **THEN** the vault has an edition note and name notes that link to it

### Requirement: Active month and archive
An edition older than 31 days SHALL move to the archive with its Report, data file and evidence. It SHALL NOT be deleted. Archived editions SHALL be read-only. An owner SHALL be able to restore one to the active view.

#### Scenario: Archive after 31 days
- **WHEN** the archive command runs and an edition is 32 days old
- **THEN** it leaves the active view and is in the archive

#### Scenario: Restore
- **WHEN** the owner restores an archived edition
- **THEN** it returns to the active view

### Requirement: Search with archive
Search SHALL use the active month by default and SHALL include archived editions only when the user selects Include archive, showing each result's edition date.

#### Scenario: Include archive
- **WHEN** a user searches with Include archive selected
- **THEN** results from archived editions appear with their edition dates
