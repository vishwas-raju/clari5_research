# Spec Delta

## Purpose

Finds and fetches candidate pages for each due name from feeds, listing pages, a search API, journal indexes, vulnerability feeds and leads, safely and politely, and records one result code for every attempt.

## ADDED Requirements

### Requirement: Source order
For each name the system SHALL read its feeds first, then its listing pages, then use the search API (at most two queries with a date filter) only when the name has no feed or listing page or they gave no items. Lead URLs SHALL be fetched like any other link.

#### Scenario: Name with a feed
- **WHEN** a regulator has an RSS feed with items in the window
- **THEN** the items are fetched and no search API call is made for it

### Requirement: Search provider
The system SHALL support Brave and Tavily search behind one interface, chosen by configuration. Each call SHALL count against the search call cap. If the search key does not work, the run SHALL use feeds and listing pages only and the Report SHALL say so.

#### Scenario: Invalid search key
- **WHEN** the search API rejects the key
- **THEN** names that need search get `failed` coverage with reason "search unavailable" and the Report shows a notice

### Requirement: Journals and vulnerabilities
The system SHALL read journal metadata (title, date, abstract, DOI) from OpenAlex and Crossref, and full text only when the article is open. The system SHALL read the CISA Known Exploited Vulnerabilities feed and CERT-In, and SHALL label those items "vulnerability", not "fraud method".

#### Scenario: Vulnerability label
- **WHEN** a CISA KEV item is stored as a Finding
- **THEN** its category label is "vulnerability"

### Requirement: Polite fetching
The fetcher SHALL run at most four fetches at a time in total and one at a time for each host, with at least 10 seconds between calls to one host, and SHALL obey robots rules.

#### Scenario: Robots disallow
- **WHEN** robots rules disallow a URL
- **THEN** the URL is not fetched and gets result code `robots` (coverage "Not checked, with reason")

### Requirement: Refused pages
The fetcher SHALL refuse non-HTTPS URLs, private network addresses, redirects to another site, sign-in pages and CAPTCHA pages, and SHALL never go around them.

#### Scenario: Redirect to another site
- **WHEN** a URL redirects to a different registrable domain
- **THEN** the fetch stops with result code `redirect_offsite`

#### Scenario: Private address
- **WHEN** a URL resolves to 10.0.0.5
- **THEN** it is not fetched and is logged as refused

### Requirement: Conditional fetch and unchanged pages
The fetcher SHALL send ETag or Last-Modified when known. When the content hash equals the last stored hash for the URL, the result SHALL be `unchanged` and the page SHALL NOT be sent to the extraction model. For listing pages only new items since the last hash SHALL be processed.

#### Scenario: Unchanged page
- **WHEN** a page's content hash is the same as last week
- **THEN** the result code is `unchanged` and no extraction call is made

### Requirement: Snapshots
Each fetched page or PDF SHALL be saved unchanged as a snapshot file named by its content hash, with URL and fetch time recorded.

#### Scenario: Snapshot saved
- **WHEN** a page is fetched with new content
- **THEN** a snapshot file named by its SHA-256 hash exists and the Store records its URL, hash and fetch time

### Requirement: Result codes
Every fetch, parse and extraction outcome SHALL be recorded with exactly one code from the configured list: found, unchanged, no_new_items, rate_limited, server_error, redirect_offsite, sign_in, captcha, robots, paywall_teaser, no_date, too_large, parse_failed, kimi_invalid_json, kimi_refused, kimi_error, quote_not_found, cap_reached, duplicate, correction. `rate_limited` and `server_error` SHALL be retried three times with backoff.

#### Scenario: Rate limited
- **WHEN** a host answers 429 four times in a row
- **THEN** three retries are made with backoff, then the batch stops for that host and the code is `rate_limited` (coverage Failed)

### Requirement: Paywall previews
For a page that shows only a public teaser the system SHALL use the public part only and mark the record "preview only" with result code `paywall_teaser`.

#### Scenario: Teaser page
- **WHEN** a Risk.net article shows only a headline and preview
- **THEN** the Finding is marked preview only and paid source
