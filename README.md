# Clari5 Research

Clari5 Weekly Intelligence: a weekly, quotable report of external change (regulators, banks,
competitors, analysts, journals) for Clari5 leadership. Every statement cites a Finding, and every
Finding carries a quote that matches a saved copy of its source page.

## Repository layout

```
Clari5_Intelligence/   Application: Python package, config, prompts, templates, tests, Claude agents
docs/
  specs/               Product spec, agent architecture spec, setup guide
  reference/           Company profile, research papers, source list, current-system analysis
extractor/             Reference Docling PDF parser and sample PDF (used by the PDF parser tests)
openspec/              OpenSpec change proposal, design, specs and tasks for v1
data/                  Runtime data: store, snapshots, editions, runs (git-ignored)
vault/                 Generated Obsidian notes (git-ignored)
```

## Getting started

1. Read `docs/specs/Clari5_Setup_Guide.html` (Python 3.12, uv, Claude Code, keys).
2. See `Clari5_Intelligence/README.md` for how a weekly run works, the CLI and the tests.

Copy `.env.example` to `data/.env` and fill in your keys. Secrets (`.env`), databases, `data/` and `vault/` are never committed.
