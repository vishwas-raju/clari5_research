"""Document text with positions: the only text used for extraction and quote matching."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

PAGE_UNKNOWN = "unknown"


@dataclass
class TextSpan:
    start: int
    end: int
    page: int | None = None  # None means the page is unknown (never assume page 1)


@dataclass
class DocumentText:
    text: str
    title: str = ""
    kind: str = "html"  # html | pdf | feed | json
    spans: list[TextSpan] = field(default_factory=list)
    pages_total: int | None = None
    truncated: bool = False  # parsed to the page cap
    published: str = ""  # publish date from the page's own metadata (YYYY-MM-DD), if it states one

    def page_at(self, pos: int) -> int | str:
        """Page number at a character position, or "unknown"."""
        for s in self.spans:
            if s.start <= pos < s.end:
                return s.page if s.page is not None else PAGE_UNKNOWN
        return PAGE_UNKNOWN if self.kind == "pdf" else PAGE_UNKNOWN

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "DocumentText":
        d = json.loads(s)
        d["spans"] = [TextSpan(**x) for x in d.get("spans", [])]
        return cls(**d)

    def save(self, path: Path) -> None:
        path.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "DocumentText":
        return cls.from_json(path.read_text(encoding="utf-8"))
