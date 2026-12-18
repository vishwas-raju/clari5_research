"""Rebuild the extraction prompt (prompts/kimi_extract.md) and .claude/skills/clari5-intake/RULES.md from config/rules.yaml.

Same as `uv run clari5 build-rules`.
"""

from clari5.rules.build import build

if __name__ == "__main__":
    for name, path in build().items():
        print(f"built {path}")
