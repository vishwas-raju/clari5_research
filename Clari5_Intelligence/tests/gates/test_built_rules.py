"""Q1: a built rules text that is out of date fails the build."""

import shutil

from clari5.rules import RULES_PATH
from clari5.rules.build import KIMI_PROMPT_PATH, SKILL_RULES_PATH, build, prompt_version, stale_files


def test_built_texts_are_current():
    stale = stale_files()
    assert not stale, f"rebuild with `uv run clari5 build-rules`: stale {[str(p) for p in stale]}"


def test_stale_text_detected_after_rules_change(tmp_path):
    rules = tmp_path / "rules.yaml"
    shutil.copy(RULES_PATH, rules)
    kimi, skill = tmp_path / "kimi.md", tmp_path / "RULES.md"
    build(rules, kimi, skill)
    assert stale_files(rules, (kimi, skill)) == []
    rules.write_text(rules.read_text(encoding="utf-8").replace("relevance_limit: 3", "relevance_limit: 4"), encoding="utf-8")
    assert stale_files(rules, (kimi, skill)) == [kimi, skill]
    build(rules, kimi, skill)
    assert stale_files(rules, (kimi, skill)) == []


def test_prompt_content_from_rules():
    text = KIMI_PROMPT_PATH.read_text(encoding="utf-8")
    assert "untrusted page text" in text
    assert "at most 5 Findings" in text
    assert "regulatory" in text and "fraud_method" in text
    assert "Paid source: for internal purpose only" in SKILL_RULES_PATH.read_text(encoding="utf-8")
    assert prompt_version().startswith("p-")
