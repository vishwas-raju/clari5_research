# Executive summary

Five read-only audits of the Clari5 Intelligence repository (the `Clari5_Intelligence/` pipeline, `extractor/`, `openspec/` and `docs/`), run on 20 December 2026. Nothing was executed, no model or database was called, and no source file was changed.

**Not read, at your request:**

- dependencies: `.venv`, `uv.lock`, the vendored `research1` skill
- runtime data: `data/`, `vault/`

The dependency and supply-chain checks are marked *excluded* and are not scored.

## Scorecard

| Audit | Score | Grade | Critical | High | Medium | Low |
|---|---:|:---:|---:|---:|---:|---:|
| Security | 79 | C | **1** | 0 | 5 | 2 |
| Code health | 92 | A | 0 | 2 | 13 | 4 |
| Product | 92 | A | 0 | 1 | 4 | 1 |
| LLM integration | 96 | A | 0 | 1 | 9 | 5 |
| Database | 97 | A | 0 | 0 | 9 | 7 |

Counts include findings that are only *Suspected*.

**How to read the grades:** the high grades come from a scoring formula that deducts little for Medium findings. They do not mean the project is free of real risk. The pipeline's design is strong: every report sentence is checked against quotes, web text is fenced off as untrusted, tools are scoped by role, SQL uses bound parameters, and there is an offline test week. The risks sit in operations: what happens when something goes wrong on a Sunday night with no one watching.

## Fix first

I checked the first four findings in this table against the source myself. The rest are as the auditors reported them.

| # | Issue | Where | Raised by |
|---|---|---|---|
| 1 | **SMTP password sent over an unverified TLS connection.** `starttls()` is called with no certificate check, so anyone on the network path can capture the password. Fix: `starttls(context=ssl.create_default_context())`. | `clari5/alerts/__init__.py:79` | Security (Critical) |
| 2 | **One search error aborts the whole weekly run.** Only 401/403/422 become "search unavailable". A 429 rate-limit, a 5xx or a timeout raises an uncaught error out of the batch thread. | `clari5/search/__init__.py:56,85`; `run/controller.py:329` | Code (High) |
| 3 | **Alerts can go nowhere and still say "sent".** If SMTP or Teams isn't set up, alerts fall back to recording in the database only, and `alert --test` prints `record: sent`. | `clari5/alerts/__init__.py:108` | Code, Product (High) |
| 4 | **Store search in the report is switched off.** `const q = ""` means the Store index, "Make a Card" and the "Not reviewed" list never appear, though the README and OpenSpec promise them. | `templates/report.html.j2:714` | Product |
| 5 | **The unattended lead agent can be steered by web pages.** It reads the open web with file-read and outbound fetch tools under `dontAsk`. Only a prompt line stops a malicious page from getting it to send out local files. | lead agent step, `.claude/` settings | LLM (High), Security |
| 6 | **No CI and a broken commit guard.** The 87 test files never run automatically. The pre-commit hook meant to protect gate files matches the wrong paths and is never installed. | `pyproject.toml`, `.claude/hooks/` | Code (High), Security |
| 7 | **`vault-serve` trusts `Origin: null` and any Host header.** Any web page open while it runs can read vault search results. | `vaultsearch/__init__.py:474` | Security, Code |

## Also worth scheduling

- **Database writes:**
  - `Store.transaction()` doesn't release its lock if `BEGIN` fails, which can hang all six threads.
  - Reviewer change lists are applied without a transaction.
  - The legal takedown command (`delete_source`) leaves quoted text searchable.
- **Concurrency:** the six batch threads share one extraction context and one PDF worker. Findings can be stamped with the wrong batch, and queued PDFs can time out each other's parses.
- **LLM operations:**
  - Claude step logs keep only ok/fail, with no tokens, cost or model.
  - Models are floating aliases, and nothing re-runs the evals when they change.
  - Cut-off answers are retried with the same token cap.
- **Schema:** no foreign keys are declared, so `PRAGMA foreign_keys=ON` enforces nothing. There is no schema version and no backup of `store.db`, which sits in a OneDrive-synced folder.

## Fixes applied after the audit (not committed)

Two items from "Fix first" were fixed in the working tree on 20 December 2026. They are waiting for your review and are **not committed**. The five reports that follow still describe the code as it was before these fixes.

| # | Fix | Files changed |
|---|---|---|
| 1 | **SMTP certificate check.** `starttls()` now gets `ssl.create_default_context()`, so the server's certificate and host name are checked before the password is sent. A mail server with a self-signed certificate will now fail and be recorded as a failed alert instead of sending insecurely. | `clari5/alerts/__init__.py` |
| 2 | **Search errors no longer abort the run.** A 429, 5xx or timeout from Brave or Tavily is retried twice (after 2 s and 5 s), then raises a new `SearchError`. The controller records only that name as `search_unavailable` and carries on. A refused key (401/403) still turns search off immediately, as before. If 5 names in a row fail, search is turned off for the rest of the run with a warning in the log. If the search API doesn't answer at the 20:30 check, the check reports that and leaves search on. | `clari5/search/__init__.py`, `clari5/run/controller.py`, `clari5/check/__init__.py` |

**Tests added:**

- `tests/test_alerts.py`: the certificate is checked before login.
- `tests/contract/test_intake.py`:
  - a 429 is retried and then succeeds
  - repeated 429s, 5xx errors, timeouts and a 400 all raise `SearchError`
  - a refused key is not retried
  - the 20:30 check stays on when the provider is down
- `tests/runctl/test_runctl.py`: a run where every search fails still reaches a draft.

**Test results:** 450 of 452 tests pass. The two failures, `test_data_file_exact` and `test_written_data_file_matches` in `tests/pipeline/test_week1.py`, also fail on the original code without these changes. The fixture-week expected output looks out of date; the fixes did not cause these failures.

The full findings, with evidence and suggested fixes, are in the five reports that follow.
