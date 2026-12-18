# Spec Delta

## Purpose

Controls the weekly research run: when it starts, which window it covers, which batches it runs, when it stops and how it resumes, so a Report draft is ready by Monday 07:00 IST.

## ADDED Requirements

### Requirement: Run key and frozen window
The system SHALL identify each run by the date of its Sunday start (the run key). The first start SHALL write the run record with the window start and end frozen. Every later start for the same run key SHALL read the stored window and SHALL NOT compute it again.

#### Scenario: First start freezes the window
- **WHEN** a run starts on Sunday 2026-12-20 at 21:00 IST and the previous successful run key is 2026-12-13
- **THEN** a run record with key 2026-12-20 is stored with a window from 2026-12-13 to 2026-12-20

#### Scenario: Resume after midnight uses the frozen window
- **WHEN** the run 2026-12-20 is resumed on Monday 2026-12-21 at 04:00
- **THEN** the run uses the stored window and the run key stays 2026-12-20

### Requirement: Missed-week catch-up
The window of a new run SHALL start at the window end of the last successful run, limited to at most 30 days before the run date. With no earlier successful run the window SHALL be the 7 days before the run date.

#### Scenario: One week missed
- **WHEN** the last successful run key is 2026-12-06 and a run starts on 2026-12-20
- **THEN** the window starts on 2026-12-06

#### Scenario: Gap longer than 30 days
- **WHEN** the last successful run is 45 days before the run date
- **THEN** the window starts 30 days before the run date

### Requirement: Single-controller lock
The system SHALL hold a lock file containing process ID, start time and run key while a run controller works. A start that finds a lock whose process is alive SHALL log this and exit without work. A start that finds a lock whose process is gone SHALL take the lock over and log the takeover.

#### Scenario: Two starts at once
- **WHEN** a controller holds a live lock and a second start begins
- **THEN** the second start exits, logs "live lock", and changes no run data

#### Scenario: Lock from a crashed process
- **WHEN** the lock file names a process that no longer exists
- **THEN** the new start takes the lock and logs the takeover

### Requirement: Batches from the register
The system SHALL build batches from the due names of the source register, grouped by pass (A regulators and security threats, B banks, C competitors, analysts, startups and journals) and group. Each batch record SHALL hold names, aliases, domains, window, search queries, feeds and limits. Pass A SHALL run before passes B and C.

#### Scenario: Batch record contents
- **WHEN** batches are built for a run
- **THEN** every due name is in exactly one batch and each batch lists its names with aliases, domains, queries, feeds and the frozen window

### Requirement: Batch states
Each batch SHALL have one state: Waiting, Running, Done or Stopped. A batch SHALL become Done when each of its names has a coverage result, and Stopped when a cap or error stops it. A resume SHALL run Stopped and Waiting batches for names that have no result.

#### Scenario: Resume a stopped batch
- **WHEN** a batch is Stopped with 3 of 6 names having results and the run resumes
- **THEN** only the 3 names without a result are processed and the batch becomes Done

### Requirement: Resume start
A resume start SHALL do nothing when the run is Done. Otherwise it SHALL continue the run from its stored state.

#### Scenario: 04:00 start after a finished run
- **WHEN** the resume start runs and the run state is Done
- **THEN** no research step runs and the start exits

### Requirement: Usage caps
The system SHALL count fetches, extraction tokens, search API calls and Claude steps for each run and SHALL stop new work of a kind when its cap from configuration is reached. Names not processed because of a cap SHALL get the result code `cap_reached` (coverage "Not searched").

#### Scenario: Extraction token cap reached in a batch
- **WHEN** the weekly extraction token cap is reached while a batch is Running
- **THEN** the batch becomes Stopped, remaining names get `cap_reached`, and the run goes on to writing

### Requirement: Research cut-off
At the research cut-off time (05:00 IST by default) the system SHALL stop starting new research work and SHALL start the writing steps. If any regulator batch is not Done, the draft SHALL carry a red banner and SHALL NOT be approvable as complete.

#### Scenario: Cut-off with a regulator batch not Done
- **WHEN** the clock reaches 05:00 and a Pass A batch is Stopped
- **THEN** writing starts and the draft Report shows the red incomplete banner listing that batch

### Requirement: Usage report for each run
The system SHALL record for each run the extraction tokens, search calls, fetches, Claude steps and elapsed time, and SHALL show them in the run status and in the Report.

#### Scenario: Status shows usage
- **WHEN** the owner runs the status command for a run
- **THEN** the output lists extraction tokens, search calls, fetches, Claude steps and elapsed time
