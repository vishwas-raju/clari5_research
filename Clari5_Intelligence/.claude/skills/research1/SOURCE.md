# Source

Copy of the Research skill (MIT, Daniel Miessler), installed as `research1`.

- Repository: https://github.com/danielmiessler/lifeos
- Path: LifeOS/install/skills/Research
- Commit: b0f3e2457e94c15e747c1f5bc0167ee46e916c66 (2026-12-13)
- Skill version: 1.0.9.4
- Installed: 2026-12-14, by copying the folder (the `npx skills add danielmiessler/lifeos/Research`
  path no longer resolves; the skill moved under LifeOS/install/skills/).

## Local changes (2026-12-14)

- Renamed to `research1`: folder `.claude/skills/research1`, `name: research1` in SKILL.md.
- Tool paths `skills/Research/...` and `~/.claude/skills/Research/...` now point to `.claude/skills/research1/...`.
  The upstream settings folder `LIFEOS/USER/CUSTOMIZATIONS/SKILLS/Research/` is unchanged.
- DeepInvestigation turned on: restored from commit 8eccb301^ (the last version before upstream removed it on
  2026-12-11): `Intents/DeepInvestigation.md`, `Templates/MarketResearch.md`, `Templates/ThreatLandscape.md`,
  `SourceRoutingProtocol.md`. SKILL.md routes "deep investigation", "investigate [topic]" and "map the [X] landscape"
  to it. Edits: template path, Extensive pattern points to `Answer.md`, fallback to general-purpose agents when the
  LifeOS researcher agents are not installed.
- Storage moved to the Obsidian vault `C:/Projects/Clari5/vault/Research/`: research folders (DeepInvestigation,
  Investigate, Prospect), and entity notes with wikilinks in place of Cortex, KnowledgeGraph and Vera
  (`Rules.md` § Storage). `Answer.md` sends "map the landscape" to DeepInvestigation. Working files stay in
  `LIFEOS/MEMORY/WORK/`.

- Clari5 adaptations (architecture spec §7 A2, setup guide §9):
  - `Rules.md` § Clari5 install: Claude WebSearch and WebFetch only until other vendors are approved;
    Reddit, YouTube, X and TikTok sentiment off; public pages only; no Clari5 data leaves.
  - `SKILL.md` § Clari5 lead step: in the weekly run the skill writes Lead records only and keeps nothing.
  - The voice endpoint call was already gone upstream.
  - Deep Investigation stays on for interactive use (decision of 2026-12-14), storing to the Obsidian vault;
    the spec's "remove the Deep Investigation memory" holds for the lead step only.
  - `SKILL.md` § Clari5 research mode: in a research session (`scripts/research.ps1`) DeepInvestigation is the
    start point for every new topic.
