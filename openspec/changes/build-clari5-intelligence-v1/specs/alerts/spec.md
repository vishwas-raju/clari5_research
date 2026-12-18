# Spec Delta

## Purpose

Checks the run's dependencies before the Sunday start and alerts the reviewer and the backup person when a check fails or the Monday draft is late, so someone can act in time.

## ADDED Requirements

### Requirement: Pre-run check
The pre-run check SHALL test Claude sign-in, the extraction model key and credit against the weekly need (OpenRouter by default), the search key, free disk space of at least 5 GB, that the Store opens, and that no live lock exists. Each check SHALL report pass or fail with a reason.

#### Scenario: All pass
- **WHEN** every dependency works
- **THEN** the check exits with success and lists each check as pass

### Requirement: Failure effects
A failed Claude sign-in SHALL alert and let research run while writing waits. A failed extraction model check SHALL alert and stop the run before research, unless the Claude Haiku fallback can take over: then the check SHALL pass with a note naming the failure and the fallback. A failed search key SHALL alert and make the run use feeds and listing pages only. Low disk, a Store that does not open or a live lock SHALL alert and stop the run.

#### Scenario: Extraction key invalid without fallback
- **WHEN** the extraction model check fails and the fallback is off or Claude is not signed in
- **THEN** an alert is sent and the run does not start research

#### Scenario: Extraction key invalid with fallback
- **WHEN** the extraction model check fails and Claude is signed in with the fallback on
- **THEN** the check passes with a note that Claude Haiku will extract

### Requirement: Model checks
The Claude sign-in check SHALL try Claude Opus, then Claude Sonnet, and SHALL pass with a note when only Sonnet answers. The extraction model check SHALL confirm the OpenRouter key and that a listed model is offered, and SHALL report credit below the paid-tier budget as a note.

#### Scenario: Only Sonnet answers
- **WHEN** Claude Opus does not answer the sign-in ping and Claude Sonnet does
- **THEN** the check passes with a note that the steps will use Sonnet

### Requirement: Alert delivery
Alerts SHALL go to the configured recipients (reviewer and backup) by email (SMTP) or a Teams webhook, chosen by configuration, and SHALL be recorded in the Store. A test alert command SHALL send one alert. The same alert path SHALL be used when the draft is not ready by 07:00.

#### Scenario: Late draft
- **WHEN** the draft is not ready at 07:00
- **THEN** a "draft late" alert is sent and recorded

#### Scenario: Recipients limited
- **WHEN** any alert is sent
- **THEN** it goes only to the configured internal recipients
