# Spec Delta

## Purpose

Lets the reviewer refine, approve and publish an edition without editing HTML, and records every change and reason so it can become a test case.

## ADDED Requirements

### Requirement: Report states
An edition SHALL move through Draft, InReview, Approved, Published and Archived. InReview MAY go back to Draft. Published MAY go back to Draft for an optional reissue. An edition SHALL stay Draft until a named person approves it. An edition with the incomplete banner SHALL NOT be approved as complete.

#### Scenario: Approve without a name
- **WHEN** approve is called without a reviewer name
- **THEN** the command fails and the edition stays InReview

### Requirement: Change list
The Report page SHALL let the reviewer edit, recategorise, remove and promote Cards, add a page the run missed, mark actions accepted or not useful, and undo each change, then send the change list to Clari5 under the reviewer's name. Removing a Card SHALL take a one-click reason (wrong fact, wrong date, not relevant, too long); a category change and a missed page SHALL record their own reason (wrong category, missed item). The page SHALL offer the change list as a download only if sending fails or the Report was built with no Send address. A change list file MAY also reorder Cards and set owner and due date for actions; the page does not offer these. Applying a change list SHALL re-run all gates and the checker for edited or promoted text and produce a new Draft version.

#### Scenario: Promote a Store item
- **WHEN** the reviewer promotes a Store Finding to a Card
- **THEN** the new Card passes the same gates and checker before it appears

#### Scenario: Edit introduces a wrong number
- **WHEN** an edited sentence holds a number not in its quotes
- **THEN** applying the change list reports the number gate failure and the edit is not accepted

### Requirement: Feedback log
Each reviewer change SHALL be stored in the feedback log with Card, change type, reason (optional), reviewer and time. Leadership marks of actions (accepted, not useful) SHALL be recordable by the reviewer.

#### Scenario: Reason logged
- **WHEN** the reviewer removes a Card with reason "not relevant"
- **THEN** the feedback log has the removal with that reason

### Requirement: Reissue note
A reissued edition SHALL show one line that says what changed.

#### Scenario: Reissue
- **WHEN** a Published edition is edited and published again
- **THEN** the Report shows a one-line change note
