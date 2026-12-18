# Spec Delta

## Purpose

Defines the three short Claude steps of a weekly run (lead, writer, checker) and the evidence tool server that is their only access to the Store, keeping Claude use small and its outputs checkable.

## ADDED Requirements

### Requirement: Three steps only
A normal run SHALL use Claude for the lead step, the writer step and the checker step, and SHALL use Claude Haiku for extraction only when the extraction fallback is active. Each step SHALL be started by the run controller as a non-interactive session with a named agent definition and a fixed tool allow list; tools not on the list SHALL be refused.

#### Scenario: Step count
- **WHEN** a normal run completes
- **THEN** the usage record shows one lead step, one writer step and checker steps in batches of 10 sentences, and no other Claude call except fallback extraction calls logged under the Claude Haiku model

### Requirement: Step models
The three steps SHALL run on Claude Opus with Claude Sonnet as fallback (`--model opus --fallback-model sonnet`). When Opus cannot be used at all (usage limit, not available) the step SHALL run once more on Sonnet and the run log SHALL say so. Models SHALL be set by CLI alias in `config\run.yaml` (`models:`), so each is the newest of its family.

#### Scenario: Opus unavailable
- **WHEN** the writer step fails because Claude Opus is over its usage limit
- **THEN** the writer step runs again on Claude Sonnet and the run log names Sonnet

### Requirement: Lead step
The lead step SHALL run once at the start of the run, before Pass A, for the topics Fraud Trends, Emerging Players, Beyond Banking and New Ideas. It SHALL be the only step of a weekly run that may start agents or fetch web pages. It SHALL write only Lead records (URL, topic, confidence tag High, Medium, Low or Conflict). If it fails, the run SHALL continue without leads and the Report SHALL say so.

#### Scenario: Lead step fails
- **WHEN** the lead step exits with an error
- **THEN** research continues and the Report shows "Lead step did not run"

### Requirement: Research mode
An interactive research session started with `scripts\research.ps1` SHALL run with `CLARI5_ROLE=research`. Besides the lead step, it SHALL be the only Claude session allowed WebSearch and WebFetch. It SHALL start new topics with the `research1` skill's Deep Investigation and keep its findings in the Obsidian vault under `vault\Research\`. It SHALL have no evidence tools and SHALL NOT write to the Store, `.env` or protected paths.

#### Scenario: Web access by role
- **WHEN** a session with `CLARI5_ROLE` unset, `writer` or `checker` calls WebFetch
- **THEN** the guard hook blocks it, and the same call with `lead` or `research` is allowed

#### Scenario: Research mode stays inside its boundary
- **WHEN** a research-mode session tries to read `.env` or write under `clari5\gates\`
- **THEN** the guard hook blocks it

### Requirement: Writer step
The writer SHALL read only Findings that passed the writer filter and the product profile, and SHALL have no web tools. It SHALL select at most 25 Findings, write Cards citing Finding IDs, place value references instead of typing numbers, propose actions with a team (marked as proposals), and for competitor releases state "has it", "partial", "gap" or "unknown" against the profile.

#### Scenario: Value reference
- **WHEN** the writer cites a figure
- **THEN** the draft holds a value reference and code fills the number from the Finding

#### Scenario: Card limit
- **WHEN** 40 Findings pass the filter
- **THEN** the draft has at most 25 Cards

### Requirement: Checker step
After the code gates pass, a separate checker step SHALL judge each sentence with its quotes, 10 sentences at a time, and SHALL answer only "supported", "not supported" or "unclear". A sentence that is not supported SHALL get one rewrite from the same Findings and be checked again; if it fails again it SHALL be removed and listed with the reason.

#### Scenario: Failed twice
- **WHEN** a sentence is "not supported" after its rewrite
- **THEN** it is removed from the Card and appears in the removed list with the reason

### Requirement: Evidence tool server
The evidence tool server SHALL be the only way a Claude step reads Findings or writes Leads, draft Cards and check results. Findings SHALL be returned inside a block marked "untrusted data". Tool inputs SHALL accept only fixed values: Finding IDs, Card text, confidence tags and check verdicts. The server SHALL NOT read the key file.

#### Scenario: Invalid verdict refused
- **WHEN** the checker sends the verdict "approve"
- **THEN** the tool refuses it and nothing is stored

#### Scenario: Lead step cannot write Cards
- **WHEN** the lead step calls the draft-Card tool
- **THEN** the call is refused

### Requirement: Writing waits without Claude
If Claude sign-in fails, research SHALL still run and the writing steps SHALL wait for a person to start them.

#### Scenario: Sign-in failure at pre-run check
- **WHEN** the Claude sign-in check fails
- **THEN** research runs and the run stops before writing with state "waiting for writer"
