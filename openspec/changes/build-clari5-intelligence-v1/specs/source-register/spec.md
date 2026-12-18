# Spec Delta

## Purpose

Holds the Watchlist and Sources that the weekly run searches, with tiers and identity data, so a name can be added once without a code change and every due name gets a coverage result.

## ADDED Requirements

### Requirement: Register entries
The register SHALL be a configuration file. Each entry SHALL hold a unique id, display name, legal name, group, type (watchlist, source or both), tier (1 or 2), region, aliases, domains, feeds, listing pages and search queries. Adding an entry SHALL make it searchable in the next run without a code change.

#### Scenario: Add a name
- **WHEN** the owner adds a new bank entry to the register file
- **THEN** the next run includes it in a batch when it is due

### Requirement: One entry per name
A name SHALL appear once in the register. A bank that belongs to two regions SHALL be one entry listing both regions, and SHALL be searched once.

#### Scenario: Duplicate entry rejected
- **WHEN** the register file has two entries with the same id or the same legal name
- **THEN** loading the register fails with an error naming both entries

#### Scenario: Bank in two regions
- **WHEN** Commonwealth Bank is listed for APAC and Australia
- **THEN** it is searched once and its Cards show both regions

### Requirement: Due names by tier
Tier 1 names SHALL be due every run. Tier 2 names SHALL be due on a rotation so that about one quarter is due each run and every Tier 2 name is due at least once in any four consecutive runs.

#### Scenario: Tier 2 rotation
- **WHEN** four consecutive runs are planned
- **THEN** each Tier 2 name is due in at least one of them

### Requirement: Product profile
The system SHALL keep the Clari5 product profile (areas and modules) and the customer allow-list in configuration files separate from the register. The profile and customer names SHALL be used only by Claude steps and code, never sent to the extraction model or the search API.

#### Scenario: Profile loaded for the writer
- **WHEN** the writer step runs
- **THEN** it receives the product profile modules from configuration
