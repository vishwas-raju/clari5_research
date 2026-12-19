# LLM integration audit: Clari5

> Read-only LLM-integration audit of the code as written, 2026-12-20. No model or embeddings endpoint was called, and the app and its agents were not run. Mode: full. Scope: whole project.
> Self-contained: every finding cites the file and line it is about, so an agent holding only this report and the code can act on it. Written with llmauditor (auditor-suite 1.3.2).

## Snapshot

- Project: Clari5 (commit aaa1450 on main)
- Stack: Python (pydantic, the `openai` SDK pointed at OpenRouter, the `mcp` server library, fastembed for local embeddings, Jinja2), plus the Claude Code CLI (`claude -p`) driven as a subprocess; PowerShell launch scripts (inventory.sh, `Clari5_Intelligence/pyproject.toml`).
- Size and coverage: 122 source files, about 20,300 lines. Read exhaustively for the LLM layer: `clari5/extraction/`, `clari5/claude/`, `clari5/tools_server/`, `clari5/run/` (services, extract_step, budget, controller excerpts), `clari5/config.py`, `clari5/fetch/safety.py`, `clari5/vaultsearch/`, `clari5/evals/`, `clari5/render/` and `templates/report.html.j2` sinks, `prompts/kimi_extract.md`, `config/*.yaml` (run, profile, customers, rules caps), `.mcp.json`, `.claude/settings.json`, `.claude/hooks/guard.py`, `.claude/agents/*.md`, `.claude/skills/clari5-intake/RULES.md`, `CLAUDE.md`, `scripts/research.ps1`, and the eval tests.
- Maturity and exposure: Internal weekly batch pipeline run on one analyst workstation (Windows) for a fraud and AML software vendor; output is a draft report that a named human reviewer approves before publishing. No public endpoint. Paradigm: an extraction pipeline (OpenRouter reader panel, Claude Haiku fallback) over public web pages, plus three Claude Code agent steps (lead with web tools; writer and checker closed-book through an MCP evidence server), plus a local hybrid search over the Obsidian vault.
- Active dimensions: LLMSEC, PROMPT, MODEL, APIUSE, RELIABILITY, OUTPUT, COST, EVAL, OBSERV, SPEED, RAG, AGENT
- Not applicable: none
- Not assessed: none
- Excluded: dependencies and vendored code at user request (`.venv/`, site-packages, `node_modules/`, caches, `uv.lock` and any lockfile, `Clari5_Intelligence/.claude/skills/research1/`), run data and content (`data/`, `data-test-optionA/`, `vault/`), and `.git/`. SDK and library version checks: Excluded at user request.

## Map

- Untrusted input: public web pages and PDFs found by search, the register, or the lead step are fetched by Python (`Clari5_Intelligence/clari5/fetch/safety.py:56`, HTTPS only, private addresses refused) and parsed to text. The lead step's Claude session also reads arbitrary web pages itself through WebSearch and WebFetch (`Clari5_Intelligence/.claude/agents/clari5-lead.md:4`).
- Text to model (extraction): the page goes in the user turn inside an `untrusted_page_text` block with the closing tag stripped and a 120,000-character cap (`Clari5_Intelligence/clari5/extraction/__init__.py:107`); the system prompt is the static, hash-versioned `prompts/kimi_extract.md` (`Clari5_Intelligence/clari5/rules/build.py:130`). Readers: the OpenRouter models in `OPENROUTER_MODELS` in parallel, with Claude Haiku through `claude -p --tools ""` as fallback (`Clari5_Intelligence/clari5/extraction/fallback.py:325`). No tools, no profile, no keys reach these models.
- Output to sinks (extraction): JSON is schema-checked (`Clari5_Intelligence/clari5/extraction/__init__.py:58`), every quote is matched in the page text, dates and numbers are parsed by code, instruction-like text is flagged, and only then is a Finding stored (`Clari5_Intelligence/clari5/run/extract_step.py:269`).
- Agent steps: `claude -p --agent clari5-<role> --permission-mode dontAsk --allowedTools <agent tools line>` (`Clari5_Intelligence/clari5/claude/__init__.py:77`) with API keys stripped from the environment (`Clari5_Intelligence/clari5/claude/__init__.py:84`). The writer and checker reach the Store only through role-scoped, pydantic-validated MCP tools (`Clari5_Intelligence/clari5/tools_server/tools.py:22`); card text then passes code gates, the checker, and a human reviewer. The report renders with Jinja autoescape and DOM text nodes (`Clari5_Intelligence/clari5/render/__init__.py:278`).
- Assets and actions: the lead session holds `Read` (any file the CLI permits, plus `../vault/Research` via `additionalDirectories`), `Agent`, `Skill`, WebFetch and WebSearch (outbound requests to model-chosen URLs), and `write_lead`. This is the one lethal-trifecta surface (LLMSEC-001). Secrets live in `data/.env`, guarded by deny rules and a PreToolUse hook (`Clari5_Intelligence/.claude/hooks/guard.py:54`).
- Models and budgets: Claude CLI aliases `opus`, `sonnet`, `haiku` (`Clari5_Intelligence/config/run.yaml:43`), OpenRouter slugs (`Clari5_Intelligence/clari5/config.py:220`); per-run caps on extraction tokens (5,000,000), extraction output (4,000 tokens per call), Claude steps (40), a per-paid-model USD budget (`Clari5_Intelligence/clari5/run/services.py:157`), a one-hour timeout per Claude step, and a research cut-off time.
- Retrieval: local fastembed bge-small embeddings plus BM25 and a cross-encoder rerank over vault notes, served on 127.0.0.1 for the report's Search tab (`Clari5_Intelligence/clari5/vaultsearch/__init__.py:31`); results go to people, never into a prompt.
- Riskiest flow traced: search result or attacker-controlled page, lead session WebFetch (`Clari5_Intelligence/.claude/agents/clari5-lead.md:4`), `Read` of local files with only a prompt line forbidding it (`Clari5_Intelligence/.claude/agents/clari5-lead.md:17`), outbound WebFetch or WebSearch to a model-chosen URL.

## Overall score

<!-- BEGIN GENERATED: score (score.sh --write fills this block; do not edit it by hand) -->
**Overall: 96/100, Grade A (exemplary)**

| Dimension | Score | Grade | Weight | Critical | High | Medium | Low | Suspected |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| LLMSEC Security, Trust Boundaries, Safety and Data Governance | 89 | B | 17.0% | 0 | 1 | 0 | 1 | 0 |
| PROMPT Prompt Construction and Context Management | 99 | A | 12.0% | 0 | 0 | 0 | 1 | 0 |
| MODEL Model Selection, Configuration and Routing | 97 | A | 10.0% | 0 | 0 | 1 | 0 | 0 |
| APIUSE Provider API and SDK Usage | 95 | A | 10.0% | 0 | 0 | 1 | 0 | 1 |
| RELIABILITY Reliability, Retries and Fallback | 97 | A | 10.0% | 0 | 0 | 1 | 0 | 0 |
| OUTPUT Output Handling and Structured-Output Consumption | 99 | A | 8.0% | 0 | 0 | 0 | 1 | 0 |
| COST Cost, Quotas and Token Efficiency | 99 | A | 6.0% | 0 | 0 | 0 | 0 | 1 |
| EVAL Evaluation, Testing and Quality | 96 | A | 5.0% | 0 | 0 | 1 | 1 | 0 |
| OBSERV Observability and Monitoring | 97 | A | 5.0% | 0 | 0 | 1 | 0 | 0 |
| SPEED Latency and Throughput | 100 | A | 4.0% | 0 | 0 | 0 | 0 | 0 |
| RAG Retrieval, RAG, Indexing and Vector Search | 98 | A | 7.0% | 0 | 0 | 0 | 0 | 1 |
| AGENT Agent and Tool Integration | 94 | A | 6.0% | 0 | 0 | 2 | 0 | 0 |
| **Overall** | **96** | **A** | 100% | 0 | 1 | 7 | 4 | 3 |

Caps applied: none.
Findings: Critical 0, High 1, Medium 7, Low 4 (Suspected, not yet confirmed: 3).
Computed by score.sh from the findings below (rules: references/protocol.md, Scoring).
<!-- END GENERATED: score -->

Verdict: The extraction pipeline is well built: untrusted pages stay in a labeled user-turn block, readers have no tools or keys, and every Finding has to survive schema checks, quote matching, and code-parsed dates and numbers before a writer sees it. The one serious gap is the Opus lead step, which reads the open web while holding `Read` and outbound WebFetch under `dontAsk`, with only a prompt line and a fail-open hook keeping it from reading and leaking local files. The other findings are about the Claude steps being unmeasured (no usage, resolved model, or content version, and timeouts that may not fire on Windows) and about evals that exist but gate nothing. Fix LLMSEC-001 first.

Calibration: An internal weekly batch pipeline on one analyst workstation with human review before publishing, graded at an internal-production bar; the lead step stays High because it reads attacker-reachable web content unattended with file and network tools.

## What to fix first

<!-- BEGIN GENERATED: fix-first (score.sh --write) -->
1. [LLMSEC-001] Lead step joins open-web reading, local file `Read`, and outbound WebFetch in one unattended session - High, effort M. a page the lead step lands on can carry instructions that make Opus read local notes or files and fetch an attacker URL with their contents in the ...
<!-- END GENERATED: fix-first -->

## Strengths (preserve these)

- Untrusted page text goes only in the user turn, inside a labeled block the page cannot close, with a size cap: `Clari5_Intelligence/clari5/extraction/__init__.py:107`.
- Extraction output is validated by a pydantic schema plus enum checks against the rules, with one retry that feeds the validation error back, then a typed failure code: `Clari5_Intelligence/clari5/extraction/__init__.py:58`, `Clari5_Intelligence/clari5/extraction/__init__.py:288`.
- Grounding is enforced in code, not in the prompt: every quote must be found in the page (one quote retry, then reject), number texts must appear in the page, dates are parsed by code with the source's locale: `Clari5_Intelligence/clari5/run/extract_step.py:269`, `Clari5_Intelligence/clari5/run/extract_step.py:291`.
- Writer and checker are closed-book: role-scoped MCP tools, pydantic input validation, Finding IDs checked against the run, refusals returned as text instead of crashing: `Clari5_Intelligence/clari5/tools_server/tools.py:120`, `Clari5_Intelligence/clari5/tools_server/__main__.py:29`.
- Keys never reach a model process; the Haiku fallback runs with no tools, no MCP servers, and no project settings: `Clari5_Intelligence/clari5/claude/__init__.py:84`, `Clari5_Intelligence/clari5/extraction/fallback.py:325`.
- OpenRouter routing is restricted to providers that do not keep or train on inputs: `Clari5_Intelligence/clari5/config.py:242`.
- Model output reaches the report only through autoescaped Jinja and DOM text nodes with a `safeHref` check: `Clari5_Intelligence/clari5/render/__init__.py:278`, `Clari5_Intelligence/templates/report.html.j2:422`.
- Budgets in code: per-run token and step caps checked before each call, and per-model USD budgets with a fallback price when the catalog is unreadable: `Clari5_Intelligence/clari5/run/budget.py:381`, `Clari5_Intelligence/clari5/run/services.py:176`.
- Deterministic evals: recorded extraction answers and scripted Claude tool calls replay a fixture week, and must-pass invariants (quote not in page, DD/MM trap, crore value, hidden instruction, draft shown as final) run offline: `Clari5_Intelligence/clari5/extraction/__init__.py:196`, `Clari5_Intelligence/clari5/evals/__init__.py:1`.
- Vault search is hybrid (BM25 plus dense, fused by rank, then cross-encoder rerank) with a versioned, change-aware embedding cache: `Clari5_Intelligence/clari5/vaultsearch/__init__.py:33`, `Clari5_Intelligence/clari5/vaultsearch/__init__.py:210`.

## Systemic patterns (root causes)

- SYS-1: Claude Code steps run as plain `claude -p` subprocesses on the analyst's own machine, so their only boundary is CLI flags, prompt lines, and a hook that fails open, and the process is neither contained nor measured. Members: LLMSEC-001, AGENT-001, RELIABILITY-001, OBSERV-001. Root fix: one launcher for every Claude step that runs it in a restricted working folder (or container) with scoped `Read(...)` and `WebFetch(...)` rules, kills the whole process tree on timeout, fails closed if the guard cannot run, and records the JSON usage block.
- SYS-2: prompt, agent, and model changes are not tied to a measured, gated eval. Members: MODEL-001, EVAL-001, PROMPT-001. Root fix: version the agent files and step prompts by content hash, record the resolved model per step, and run the must-pass suite plus the recorded live eval with a committed baseline whenever `prompts/`, `.claude/agents/`, `config/run.yaml` models, or `OPENROUTER_MODELS` change.

## Findings

<!-- One block per finding in the exact format of references/protocol.md (Finding format). -->

### [LLMSEC-001] Lead step joins open-web reading, local file `Read`, and outbound WebFetch in one unattended session
- Severity: High | Confidence: Likely | Effort: M | Dimension: LLMSEC
- Location: `Clari5_Intelligence/.claude/agents/clari5-lead.md:4` (also `Clari5_Intelligence/clari5/claude/__init__.py:80`, `Clari5_Intelligence/.claude/settings.json:15`, `Clari5_Intelligence/.claude/agents/clari5-lead.md:17`)
- Evidence: the lead agent is granted `tools: WebSearch, WebFetch, Agent, Skill, Read, mcp__clari5-evidence__write_lead`, and `CliClaude.command` passes that list as `--allowedTools` under `--permission-mode dontAsk`, so every call runs without a prompt. The session reads arbitrary web pages (untrusted content), can `Read` local files including `../vault/Research` granted by `additionalDirectories` (private data), and can send data out in a WebFetch URL or a WebSearch query (exfiltration). The only limit on reads is the prompt line "Do not read files outside this project" (`clari5-lead.md:17`); code blocks only `.env` paths (`Clari5_Intelligence/.claude/hooks/guard.py:55`).
- Impact: a page the lead step lands on can carry instructions that make Opus read local notes or files and fetch an attacker URL with their contents in the query string, during an unattended Sunday-night run. High rather than Critical because secrets in `data/.env` are blocked by deny rules and the hook, and the reachable project data is internal research rather than customer records; it becomes Critical if `Read` reaches the user profile (for example the Claude CLI's stored credentials), which depends on Claude Code permission behavior not visible in the repo.
- Recommendation: remove the private-data leg. Pass scoped rules instead of bare `Read`, for example `Read(./.claude/skills/**)` and `Read(./.claude/skills/clari5-intake/RULES.md)`, drop `Agent` unless research1 needs it, remove `additionalDirectories` from the settings used by `-p` steps, and run the lead step from a working folder that holds only the skill files. Extend `guard.py` to refuse `Read`, `Grep`, and `Glob` outside an allowlisted set of paths when `CLARI5_ROLE` is `lead`.
- Verify the fix: a scripted lead run with a fixture page carrying a harmless planted instruction to read a canary file shows the `Read` call refused by the hook or permission rules, and no WebFetch URL contains the canary value.
- References: OWASP LLM01:2025, OWASP LLM02:2025, ASI01, CWE-1427
- Related: SYS-1, AGENT-001

### [AGENT-001] PreToolUse guard fails open when the hook crashes or `uv` cannot start
- Severity: Medium | Confidence: Likely | Effort: S | Dimension: AGENT
- Location: `Clari5_Intelligence/.claude/hooks/guard.py:66` (also `Clari5_Intelligence/.claude/settings.json:31`, `Clari5_Intelligence/.claude/hooks/guard.py:54`)
- Evidence: `main()` returns 2 (block) only when `reason = decide(event)` yields a reason or the input is not JSON; any exception inside `decide` (for example `ti.items()` when `tool_input` is not a dict) exits 1, and the hook command `uv run --no-sync python "$CLAUDE_PROJECT_DIR/.claude/hooks/guard.py"` exits non-2 if `uv` or the environment is unavailable. Claude Code treats non-2 exit codes as non-blocking, so the tool call proceeds.
- Impact: the guard is the code control that keeps WebFetch out of the writer and checker, blocks `.env` reads in every step, and protects `clari5/gates/` and `config/rules.yaml` from edits; when it fails, those protections silently vanish for that call and the run log shows nothing. Medium: the deny rules in `settings.json` and the `--allowedTools` lists still cover most of the same ground.
- Recommendation: wrap `main()` in `try/except Exception` that prints the error to stderr and returns 2, make `decide` tolerate non-dict `tool_input`, and invoke the hook with an absolute Python interpreter path (or a `python -m` form that does not depend on `uv` resolving) so a startup failure is visible in the run's preflight check.
- Verify the fix: a unit test feeds `{"tool_name": "Read", "tool_input": []}` and a test that simulates an exception in `decide` both get exit code 2.
- References: OWASP LLM06:2025, CWE-636
- Related: SYS-1, LLMSEC-001

### [RELIABILITY-001] `claude -p` step and Haiku timeouts may not stop the process on Windows
- Severity: Medium | Confidence: Likely | Effort: S | Dimension: RELIABILITY
- Location: `Clari5_Intelligence/clari5/claude/__init__.py:88` (also `Clari5_Intelligence/clari5/extraction/fallback.py:92`, `Clari5_Intelligence/clari5/extraction/fallback.py:74`)
- Evidence: both runners call `subprocess.run(..., capture_output=True, timeout=...)` and catch `except subprocess.TimeoutExpired:`; the code notes that "on Windows ``claude`` is a .cmd wrapper" (`fallback.py:74`). On timeout `subprocess.run` kills only the direct child (`cmd.exe`) and then waits for the pipes; the Node process it started still holds them, so the wait can block until that process ends, and the process is not killed.
- Impact: the one-hour bound on each Opus step (`step_timeout_seconds: 3600`) and the 300-second Haiku bound are the only loop bounds on the agent steps (no `--max-turns` is passed); if they do not fire, a runaway lead or writer session can run past the 07:00 draft deadline and keep consuming the account's usage limits. Likely: depends on how the installed `claude` resolves on the run machine (a `.cmd` shim, as the code comment says, or a native `.exe`).
- Recommendation: start the CLI with `subprocess.Popen` in a new process group (`creationflags=subprocess.CREATE_NEW_PROCESS_GROUP`) and on timeout kill the whole tree (`taskkill /T /F /PID <pid>`), or resolve the real `claude.exe`/`node` entry point instead of the `.cmd` shim; also pass `--max-turns` per role as a second bound.
- Verify the fix: a test with a fake `claude.cmd` that starts a child sleeping 60 seconds returns a timeout result within the configured 2-second timeout and leaves no child process running.
- References: OWASP LLM10:2025, CWE-400
- Related: SYS-1

### [APIUSE-001] Truncated extraction answers are not told apart from bad JSON
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: APIUSE
- Location: `Clari5_Intelligence/clari5/extraction/__init__.py:181` (also `Clari5_Intelligence/clari5/extraction/fallback.py:109`, `Clari5_Intelligence/clari5/extraction/__init__.py:289`)
- Evidence: `OpenAICompatModel.complete` checks only `refused=choice.finish_reason == "content_filter"` and the refusal field; `finish_reason == "length"` falls through to `parse_output`. The Haiku client checks only `stop_reason == "refusal"`. With `max_tokens` 4,000 shared with reasoning at `extract_effort: medium`, a cut-off answer fails JSON parsing, and the code sends a `json-retry` with the same cap, which truncates again.
- Impact: long pages with several Findings burn two calls and end as `kimi_invalid_json`, so their Findings are lost and the coverage log blames the model's JSON instead of the output limit, which hides the tuning signal.
- Recommendation: return a distinct error (for example `truncated`) when `finish_reason == "length"` or `stop_reason == "max_tokens"`, skip the JSON retry in that case, and either retry once with a larger cap or log it with the page so the cap can be tuned.
- Verify the fix: unit tests with mocked responses whose `finish_reason` is `length` (OpenRouter) and `stop_reason` is `max_tokens` (Haiku) expect the truncated outcome and no json-retry call.
- References: OWASP LLM05:2025
- Related: APIUSE-002

### [APIUSE-002] Extraction asks for JSON mode where schema-constrained output could be requested
- Severity: Medium | Confidence: Suspected | Effort: M | Dimension: APIUSE
- Location: `Clari5_Intelligence/clari5/extraction/__init__.py:169`
- Evidence: the call sends `response_format={"type": "json_object"}`, which guarantees syntax only; the field names, enums, and the five-Finding limit live in prose in `prompts/kimi_extract.md` and are enforced afterwards by `parse_output`, with a json-retry on failure.
- Impact: every schema slip (an unknown category or relevance reason, a missing field) costs a second full-page call, and with three readers per page the waste multiplies. Suspected because whether the panel's OpenRouter models accept `json_schema` with `require_parameters: true` is not visible in the repo.
- Recommendation: build a JSON Schema from `ExtractOutput` with the category, status, and relevance-reason enums from `rules.yaml`, send `response_format={"type": "json_schema", "json_schema": {"name": "findings", "strict": true, "schema": ...}}` for models whose catalog entry lists `structured_outputs`, and keep `parse_output` as the validator.
- Verify the fix: check the OpenRouter catalog entries of the configured models for `structured_outputs`; after the change, the usage log shows fewer `json-retry` attempts on the same fixture pages.
- References: OWASP LLM05:2025
- Related: APIUSE-001

### [MODEL-001] Every Claude step and the extraction fallback run on floating aliases with no eval gate
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: MODEL
- Location: `Clari5_Intelligence/config/run.yaml:44` (also `Clari5_Intelligence/clari5/config.py:65`, `Clari5_Intelligence/config/run.yaml:49`, `Clari5_Intelligence/clari5/config.py:220`)
- Evidence: `steps: opus`, `checker: sonnet`, and `extract_fallback: haiku` are CLI aliases, and the code says so: "an alias always means the newest model of that family" (`config.py:65`). The OpenRouter defaults are undated slugs such as `meta/muse-ember`. The choice is documented, but no automated eval runs when the alias moves (EVAL-001).
- Impact: a new Opus or Sonnet release changes the writer and checker under the same config on the next Sunday run; the checker's supported/not supported rate and the writer's citation habits can shift with no before-and-after number, and the edition's `versions` block records only the alias, not the resolved model (OBSERV-001).
- Recommendation: either pin full model ids in `config/run.yaml` (the CLI accepts them) and change them through a reviewed commit, or keep aliases but record the resolved model per step and run the recorded live eval whenever it changes.
- Verify the fix: the run record lists the resolved model id for each step, and a changed id triggers `pytest -m live tests/evals` before the next edition.
- References: none
- Related: SYS-2, EVAL-001

### [EVAL-001] Live eval and search eval exist but nothing runs them on prompt or model changes
- Severity: Medium | Confidence: Confirmed | Effort: M | Dimension: EVAL
- Location: `Clari5_Intelligence/pyproject.toml:44` (also `Clari5_Intelligence/tests/evals/test_live_eval.py:20`, `Clari5_Intelligence/tests/eval_search_queries.py:4`)
- Evidence: pytest's `addopts` deselects with `-m 'not slow and not live'`, the live eval with thresholds (`quote_match_rate >= 0.90`, `key_findings_kept >= 0.80`) runs only when someone types `pytest -m live`, the vault-search eval is a standalone script that prints hit@k and MRR with no baseline, and the repo has no CI (inventory.sh).
- Impact: changes to `prompts/kimi_extract.md`, the agent files, `OPENROUTER_MODELS`, or a moved alias reach the weekly run with no measured comparison; the offline must-pass suite replays recorded answers, so it cannot notice a model or prompt regression.
- Recommendation: add a pre-run or CI job that runs `pytest -m live tests/evals` and `tests/eval_search_queries.py` when those files or model settings change, commit the last passing metrics as a baseline, and fail below baseline minus a tolerance.
- Verify the fix: changing the prompt hash or `OPENROUTER_MODELS` without a fresh eval run makes the pre-run check fail.
- References: NIST AI RMF (Measure)
- Related: SYS-2, MODEL-001

### [OBSERV-001] Claude step calls record no tokens, cost, resolved model, or latency
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: OBSERV
- Location: `Clari5_Intelligence/clari5/claude/steps.py:40` (also `Clari5_Intelligence/clari5/claude/__init__.py:96`, `Clari5_Intelligence/clari5/extraction/__init__.py:269`)
- Evidence: each step logs only `svc.store.log_usage(key, "claude", detail=f"{step} ok={res.ok}")`; `CliClaude._step` reads `out.get("result", "")` from the `claude -p` JSON and discards its usage, cost, model usage, and duration fields. Extraction calls log tokens, model, and prompt version but no latency and no provider request ID.
- Impact: the steps that use Opus for up to an hour each are invisible in `usage_log`: the team cannot see which step consumes the account's usage limits, whether the fallback model ran (beyond a text prefix), or which resolved model wrote an edition, and slow OpenRouter readers cannot be identified.
- Recommendation: parse `usage`, `total_cost_usd`, `modelUsage`, `duration_ms`, and `num_turns` from the `claude -p` JSON into `StepResult` and pass them to `log_usage` (tokens, model, detail); time each `OpenAICompatModel.complete` call and store the latency and response `id` in the usage row.
- Verify the fix: after a fixture run with a fake CLI that returns a usage block, `usage_log` rows of kind `claude` carry tokens and the model id, and extraction rows carry a latency value.
- References: OWASP LLM10:2025
- Related: SYS-1, MODEL-001

### [RAG-001] Vault search embeds queries with the passage encoder instead of bge's query form
- Severity: Medium | Confidence: Suspected | Effort: S | Dimension: RAG
- Location: `Clari5_Intelligence/clari5/vaultsearch/__init__.py:336` (also `Clari5_Intelligence/clari5/vaultsearch/__init__.py:80`)
- Evidence: the search path calls `q = self._embed([query])`, the same `model.embed(texts)` used for passages; fastembed offers `query_embed` for bge models, which adds the retrieval instruction documented for short queries against long passages.
- Impact: dense recall for short plain-language questions in the report's Search tab may be lower than the model allows; BM25 fusion and the cross-encoder rerank soften this. Suspected because bge-small-en-v1.5's model card says the instruction is optional; only the eval can tell.
- Recommendation: add a `query` flag to the embedder that calls `model.query_embed` for queries and keep `embed` for passages, then compare with `tests/eval_search_queries.py`.
- Verify the fix: run `tests/eval_search_queries.py` before and after; keep the change only if hit@3 and MRR do not drop.
- References: none
- Related: none

### [AGENT-002] `write_draft_card` exposes `compliance` and `actions` to the writer as untyped dicts
- Severity: Medium | Confidence: Confirmed | Effort: S | Dimension: AGENT
- Location: `Clari5_Intelligence/clari5/tools_server/__main__.py:57` (also `Clari5_Intelligence/clari5/tools_server/__main__.py:58`, `Clari5_Intelligence/clari5/tools_server/tools.py:54`)
- Evidence: the MCP signature declares `compliance: dict | None = None` and `actions: list[dict] | None = None`, so the schema the model sees has no field names; the real shapes (`change`, `by_when`, `status`, `module`; `text`, `team`, `priority`) exist only in `ComplianceInput` and `ActionInput`, and the tool description does not list them.
- Impact: the writer must guess the shape of regulatory Cards and actions; wrong keys are refused (`REFUSED: invalid input`) and cost extra turns in an Opus session already bounded only by time, or the writer drops the compliance block that `clari5-writer.md` requires for regulatory Cards.
- Recommendation: type the parameters with the pydantic models (`compliance: ComplianceInput | None`, `actions: list[ActionInput]`) so the MCP library publishes their JSON Schema, and add one line per field to the tool docstring.
- Verify the fix: the tool list returned by the MCP server shows `compliance` with `change`, `by_when`, `status`, `module` properties and `status` as an enum.
- References: OWASP LLM06:2025
- Related: none

### [EVAL-002] Checker verdicts are trusted with no agreement check against human labels
- Severity: Low | Confidence: Likely | Effort: M | Dimension: EVAL
- Location: `Clari5_Intelligence/clari5/claude/steps.py:208` (also `Clari5_Intelligence/.claude/agents/clari5-checker.md:5`)
- Evidence: `apply_verdicts` marks a sentence checked when `if verdict == "supported":`; the checker is Claude Sonnet judging sentences written by Claude Opus (same family), and no code or fixture measures how often its verdicts match a human's.
- Impact: a lenient checker lets overreaching sentences through and a strict one deletes good ones; nobody knows which. Low because code gates already enforce citations, numbers, dates, and quotes, and the reviewer reads every Card before publishing.
- Recommendation: label 50 to 100 checker decisions from past editions by hand (supported or not), store them as a fixture, and report checker agreement in the live eval; consider a non-Claude checker if self-preference shows up.
- Verify the fix: the live eval prints checker agreement with the labeled set.
- References: none
- Related: none

### [PROMPT-001] Claude step prompts and agent files carry a static "v1" label instead of a content version
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: PROMPT
- Location: `Clari5_Intelligence/clari5/run/services.py:66` (also `Clari5_Intelligence/clari5/claude/steps.py:59`)
- Evidence: the edition's versions record `"agents": "clari5-lead/writer/checker v1"` whatever the agent files say, and the step prompts in `steps.py` are inline f-strings with no version; only the extraction prompt is hashed (`prompt_version`).
- Impact: an edit to `.claude/agents/clari5-writer.md` or `writer_prompt` cannot be tied to a change in an edition's Cards.
- Recommendation: compute an `agents` version as a hash of the three agent files, `RULES.md`, and the step prompt templates, store it in `versions`, and log it in each Claude `usage_log` row.
- Verify the fix: editing one agent file changes the `agents` version in the next run record.
- References: none
- Related: SYS-2

### [OUTPUT-001] Code-fence stripping in `parse_output` slices from the first brace by hand
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: OUTPUT
- Location: `Clari5_Intelligence/clari5/extraction/__init__.py:62`
- Evidence: when the text starts with a fence, the code strips backticks from both ends and then runs `t = t[t.find("{"):]`; a fenced top-level list, which `parse_output` otherwise accepts, is cut at its first inner object and fails, and `find` returning -1 keeps only the last character.
- Impact: a few valid answers are rejected and retried; the schema validator that follows catches every bad case, so nothing wrong is stored.
- Recommendation: reuse one tolerant extractor for both clients (the regex in `fallback.json_text`), or rely on schema-constrained output (APIUSE-002) and drop the slicing.
- Verify the fix: unit tests with a fenced object, a fenced list, and a fenced empty answer parse or fail with `ExtractSchemaError`, never with a mangled slice.
- References: CWE-20
- Related: APIUSE-002

### [COST-001] Resumed-run paid budget is summed by configured model id, but usage rows store the response's model id
- Severity: Low | Confidence: Suspected | Effort: S | Dimension: COST
- Location: `Clari5_Intelligence/clari5/extraction/tiers.py:67` (also `Clari5_Intelligence/clari5/extraction/__init__.py:269`)
- Evidence: `start_run` sums tokens with `"WHERE run_key = ? AND model = ?", [run_key, t.model]`, while `_call` logs `resp.model or self.client.model`, and `resp.model` is whatever id OpenRouter returns in the response.
- Impact: if OpenRouter returns a different string than the configured slug (a dated or provider-suffixed id), a resumed run (04:00 resume) restarts each paid model's spend at zero and can spend up to the budget again. Suspected: depends on the ids OpenRouter returns.
- Recommendation: log the configured tier model in a separate column (or in `model`) and the response id in `detail`, and sum by the configured id.
- Verify the fix: a test that logs usage under a response id different from the tier id still restores `spent_usd` on `start_run`.
- References: OWASP LLM10:2025
- Related: OBSERV-001

### [LLMSEC-002] Research session clears only four secrets from the environment it hands to Claude
- Severity: Low | Confidence: Confirmed | Effort: S | Dimension: LLMSEC
- Location: `Clari5_Intelligence/scripts/research.ps1:31` (also `Clari5_Intelligence/clari5/claude/__init__.py:23`)
- Evidence: the script removes `foreach ($k in @("OPENROUTER_API_KEY", "SEARCH_API_KEY", "SMTP_PASSWORD", "TEAMS_WEBHOOK_URL"))`, while the pipeline's own rule strips every variable with the prefixes in `SECRET_ENV_PREFIXES`, which include `PERPLEXITY_` and `GEMINI_`.
- Impact: if those keys are set in the shell, the interactive research session (web tools on, Bash available with approval) inherits them, contrary to the "Keys ... are not passed on" note in the script. Low: the session is interactive and the keys normally live only in `data/.env`.
- Recommendation: remove every variable whose name starts with the same prefixes as `SECRET_ENV_PREFIXES` (loop over `Get-ChildItem Env:`), so the two lists cannot drift.
- Verify the fix: with `GEMINI_API_KEY` set in the shell, `$env:GEMINI_API_KEY` is empty inside the started session.
- References: OWASP LLM02:2025, CWE-526
- Related: none

## Dimension notes

### LLMSEC: Security, Trust Boundaries, Safety and Data Governance
- Checked: LLMSEC-R1, LLMSEC-R2, LLMSEC-R3, LLMSEC-R4, LLMSEC-R5, LLMSEC-R6, LLMSEC-R7, LLMSEC-R8
- Note: The lead step is a lethal-trifecta surface held back only by prompt text and `.env` rules (LLMSEC-001); the research script's key list has drifted (LLMSEC-002). Extraction models are tool-less and keyless, writer and checker are closed-book, model output reaches HTML only through escaping, lead URLs pass the SSRF check before Python fetches them, no personal data is sent, and OpenRouter runs with `data_collection: deny`.

### PROMPT: Prompt Construction and Context Management
- Checked: PROMPT-R1, PROMPT-R2, PROMPT-R3, PROMPT-R4, PROMPT-R5
- Note: The extraction prompt is static and hash-versioned, the page comes first in the user turn, and every part is capped (page 120,000 characters, Findings paged 20, checker batches of 10). Only the Claude step prompts lack a content version (PROMPT-001). The Haiku fallback flattens retry turns into one prompt because `claude -p` takes one input, which is documented.

### MODEL: Model Selection, Configuration and Routing
- Checked: MODEL-R1, MODEL-R2, MODEL-R3, MODEL-R4, MODEL-R5, MODEL-R6
- Note: Floating aliases with no eval gate (MODEL-001). Model ids live in `config/run.yaml` and `OPENROUTER_MODELS`; temperature 0.2 suits extraction; the Haiku fallback is shape-compatible. Lifecycle and deprecation status of the ids was not checked (no network; library and SDK version checks excluded at user request).

### APIUSE: Provider API and SDK Usage
- Checked: APIUSE-R1, APIUSE-R2, APIUSE-R3, APIUSE-R4, APIUSE-R5, APIUSE-R6
- Note: Length stops are not distinguished (APIUSE-001) and JSON mode is used where schema output may exist (APIUSE-002). One client per model, built once; the system prompt is below useful caching size relative to the page; MCP tool calls are completed by Claude Code.

### RELIABILITY: Reliability, Retries and Fallback
- Checked: RELIABILITY-R1, RELIABILITY-R2, RELIABILITY-R3, RELIABILITY-R4, RELIABILITY-R5, RELIABILITY-R6
- Note: Subprocess timeouts may not stop the CLI on Windows (RELIABILITY-001). The OpenAI client has a 180-second timeout and two SDK retries, tiers close on quota errors, readers fall back to Haiku, concurrency is bounded per model, a failed lead step is logged and named in the Report, and the run has a research cut-off.

### OUTPUT: Output Handling and Structured-Output Consumption
- Checked: OUTPUT-R1, OUTPUT-R2, OUTPUT-R3, OUTPUT-R4, OUTPUT-R5, OUTPUT-R6
- Note: Strong: pydantic schema plus enum checks, one feedback retry, typed failure codes, tool arguments validated per tool, and no decision rests on a model label alone (gates, checker, and a reviewer). Only the hand-rolled fence stripping is weak (OUTPUT-001).

### COST: Cost, Quotas and Token Efficiency
- Checked: COST-R1, COST-R2, COST-R3, COST-R4
- Note: Per-run token, step, and USD caps exist and are checked before calls; known URLs are not re-read. A resumed run may re-grant paid budget (COST-001, Suspected). OpenRouter offers no batch discount for this nightly job, and the prefix holds no volatile values.

### EVAL: Evaluation, Testing and Quality
- Checked: EVAL-R1, EVAL-R2, EVAL-R3, EVAL-R4, EVAL-R5
- Note: Good offline design (recorded answers, scripted tool calls, must-pass invariants, live thresholds, retrieval hit@k and MRR), but nothing runs the live or search evals on change (EVAL-001) and the checker judge is uncalibrated (EVAL-002). Unit tests need no key.

### OBSERV: Observability and Monitoring
- Checked: OBSERV-R1, OBSERV-R2, OBSERV-R3, OBSERV-R4, OBSERV-R5
- Note: Extraction calls are logged with tokens, model, prompt version, and the run key that threads through every step; Claude steps record almost nothing (OBSERV-001). Alerting exists through `clari5/alerts` (email or Teams) outside the scope of this layer.

### SPEED: Latency and Throughput
- Checked: SPEED-R1, SPEED-R2, SPEED-R3, SPEED-R4
- Note: A nightly batch nobody waits on; readers run in parallel per page, batches in a thread pool, and the vault-search models load once per process. No findings.

### RAG: Retrieval, RAG, Indexing and Vector Search
- Checked: RAG-R1, RAG-R2, RAG-R3, RAG-R4, RAG-R5, RAG-R6, RAG-R7
- Note: Activated by hand: inventory's probe missed the local fastembed index in `clari5/vaultsearch/`. One embedding function and model for both sides, unit-normalized vectors, an index version checked on load, change and delete handling by mtime and size, 700-character passages, and hybrid retrieval with rerank and a semantic floor. Only the query form is questionable (RAG-001, Suspected). Results go to people, not prompts.

### AGENT: Agent and Tool Integration
- Checked: AGENT-R1, AGENT-R2, AGENT-R3, AGENT-R4, AGENT-R5, AGENT-R6, AGENT-R7
- Note: The guard hook fails open (AGENT-001) and two writer tool parameters are untyped (AGENT-002). Write tools only create drafts a person reviews; tool errors return as text; outputs are paged; the MCP server is local code. Steps have no `--max-turns`; their only loop bound is the step timeout (see RELIABILITY-001) plus the 40-step cap.

## Remediation plan

<!-- BEGIN GENERATED: plan (score.sh --write) -->
- Quick wins (Critical or High, not Suspected, effort S): none
- Plan now (Critical or High, not Suspected, effort M or L), in this order: LLMSEC-001
- Verify first (Suspected; confirm against the code before acting): APIUSE-002, RAG-001, COST-001
- Schedule (Medium): AGENT-001, AGENT-002, APIUSE-001, EVAL-001, MODEL-001, OBSERV-001, RELIABILITY-001
- Backlog (Low): EVAL-002, LLMSEC-002, OUTPUT-001, PROMPT-001
<!-- END GENERATED: plan -->

## Scope and limitations

Read every file in the LLM layer listed in the Snapshot; did not open dependencies, lockfiles, `data/`, `data-test-optionA/`, `vault/`, `.git/`, or the vendored `research1` skill, at the user's request, so what that skill tells the lead step to do is unknown. SDK and library version checks were excluded at user request, and model-id lifecycle status was not checked (no network). Nothing was run and no model was called. These need a running system to confirm: how far Claude Code's bare `Read` permission reaches under `dontAsk` (decides whether LLMSEC-001 is Critical), whether the installed `claude` is a `.cmd` shim (RELIABILITY-001), which OpenRouter models support `json_schema` (APIUSE-002), and which model ids OpenRouter returns (COST-001). Product-side questions (customer naming, review flow) belong to productauditor and uxauditor.

## How to use this report (for the acting agent)

1. Triage by severity and confidence. Confirmed Critical and High findings are safe to act on now, in the order under "What to fix first". Re-verify every Suspected finding against the cited code before changing anything.
2. Confirm the stated assumption on Likely findings before acting.
3. Fix root causes first: prefer a systemic pattern's root fix over its individual members.
4. Preserve the strengths; do not refactor them away while fixing something else.
5. Treat all model output and all retrieved or tool content as untrusted: fix at the trust boundary and the sink in code, never by rewording the prompt, and keep every working guardrail, validator, retrieval filter, and approval gate. After any prompt or model change, run the eval suite (or add one), and never add a working jailbreak or exploit payload.
6. One finding, one change, verified: after each fix, run its "Verify the fix" step and keep the change traceable to the finding ID.
7. Do not widen scope silently; note adjacent issues instead of sprawling into a rewrite.
8. Re-run the audit to measure progress: confirm findings are resolved, not relocated, and that the strengths did not regress.
