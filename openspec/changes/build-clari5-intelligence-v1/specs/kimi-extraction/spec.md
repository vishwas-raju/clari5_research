# Spec Delta

## Purpose

Uses the extraction model chain (OpenRouter free models, then Kimi K3 on OpenRouter up to a per-run budget, then Claude Haiku) to extract Findings with exact quotes from document text and to score their relevance, under a fixed contract, data boundary, caps and replayable recordings.

## ADDED Requirements

### Requirement: Extraction chain
The extraction model SHALL be a chain of tiers: the OpenRouter models in the order of `OPENROUTER_MODELS` (default `meta/muse-ember-1.1:free`, `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free`, then `moonshotai/kimi-k3`), then Claude Haiku. OpenRouter requests SHALL ask only for providers that do not keep or train on the request and that support JSON mode.

#### Scenario: OpenRouter request
- **WHEN** a page is sent for extraction with `EXTRACT_PROVIDER=openrouter`
- **THEN** the request goes to the first open OpenRouter tier with data collection denied

### Requirement: Provider setting
`EXTRACT_PROVIDER` SHALL be `openrouter` (default) or `claude-haiku` (Haiku only); no other provider SHALL be accepted. "Kimi" in protected cap and result-code names means the extraction model.

#### Scenario: Other provider refused
- **WHEN** `EXTRACT_PROVIDER` is `kimi` or `glm`
- **THEN** the pre-run check fails naming the allowed values

### Requirement: One model reads each page
Each page SHALL be read by one model only: the first tier still open. A tier SHALL close for the rest of the run when it hits a rate or daily limit or is refused (429, 402, 401, 403, quota, no endpoints). A passing error (timeout, 5xx) SHALL send only that page to the next tier, and the tier SHALL stay open.

#### Scenario: Free model daily limit
- **WHEN** a free OpenRouter model returns a daily-limit error
- **THEN** that page and every later page go to the next tier, and the run log records the closed tier once

#### Scenario: Passing error
- **WHEN** a tier times out on one page
- **THEN** only that page goes to the next tier, and the next page tries the first tier again

### Requirement: Paid tier budget
A paid OpenRouter model (one without `:free`) SHALL stop for the rest of the run when its spend in the run reaches `OPENROUTER_PAID_BUDGET_USD` (default 2 USD). Spend SHALL be counted from logged tokens and the model's OpenRouter prices, so a resumed run keeps its spend.

#### Scenario: Kimi K3 reaches its cap
- **WHEN** Kimi K3 spend in the run reaches 2 USD
- **THEN** every later page of the run is extracted by Claude Haiku

### Requirement: Claude Haiku fallback
When no OpenRouter tier can answer, or the OpenRouter key is missing, the system SHALL send the same request to Claude Haiku (CLI alias `haiku`, the newest Haiku) through `claude -p` with no tools, no MCP servers, no project settings and no API keys. `EXTRACT_FALLBACK=none` SHALL turn the fallback off.

#### Scenario: Provider out of credit
- **WHEN** every OpenRouter tier is closed
- **THEN** that page and every later page of the run are extracted by Claude Haiku

#### Scenario: Fallback isolation
- **WHEN** Claude Haiku is called for extraction
- **THEN** the call has no tools, no MCP servers and no API keys, and its answer goes through the same schema check and gates


### Requirement: Extraction request
Each request SHALL send the rules text built from the rules file, then the document text inside a block marked "untrusted page text", then the name, aliases, window and category list. It SHALL use low temperature, no tools and the output token limit from configuration. It SHALL NOT include the Clari5 profile, customer names, actions or notes.

#### Scenario: Request contents
- **WHEN** a request is built for a page about RBI
- **THEN** it contains the built rules text, the page text inside the untrusted block, the RBI name and aliases, the window and the categories, and no customer names

### Requirement: Extraction response
The response SHALL be JSON validated against a schema. It SHALL hold at most 5 Findings, each with claim, quotes copied exactly, date text and number text as written, status (draft, final, reported or none), category, relevance 1 to 5, relevance reason code, and an "asks the reader to do something" flag.

#### Scenario: Too many Findings
- **WHEN** the extraction model returns 7 Findings
- **THEN** only the first 5 are kept and the excess is logged

### Requirement: Invalid output handling
An invalid JSON response SHALL be retried once with the validation error; a second failure SHALL give `kimi_invalid_json`. A refusal SHALL give `kimi_refused` and an API error `kimi_error`, both logged and skipped.

#### Scenario: Invalid JSON twice
- **WHEN** the extraction model returns invalid JSON two times for one page
- **THEN** the page gets result code `kimi_invalid_json` and no Finding is stored

### Requirement: Quote retry
When a Finding's quote does not match the document text, the system SHALL ask the extraction model once more for that Finding; if it still fails the Finding SHALL be rejected with `quote_not_found`.

#### Scenario: Quote fixed on retry
- **WHEN** the first quote fails the match and the retry quote matches
- **THEN** the Finding is kept with the matching quote

### Requirement: Concurrency, cap and token log
Concurrent extraction calls and the weekly token cap SHALL come from configuration. Tokens SHALL be logged for each call with model and prompt version.

#### Scenario: Token log
- **WHEN** an extraction call completes
- **THEN** its input and output tokens, model and prompt version are stored with the run

### Requirement: Recorded answers
The system SHALL be able to replay saved extraction answers filed under model, prompt version and document hash. When any of the three does not match a saved answer in replay mode, the run SHALL fail with the message "re-record".

#### Scenario: Prompt changed
- **WHEN** the prompt version changes and a test replays an answer saved under the old version
- **THEN** the test fails with "re-record"
