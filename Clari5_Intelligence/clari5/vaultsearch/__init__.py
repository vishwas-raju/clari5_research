"""Plain-language search over the Obsidian vault (read-only).

Each note is cut into short passages; passages are embedded locally (fastembed, bge-small). A query is ranked by
passage meaning and by keywords (BM25), the two ranks are fused, notes that contain the query's exact wording get
a boost, and the top results are re-read by a small cross-encoder. Cache: only new or changed notes are re-embedded,
so a new edition is searchable on the next query. Without fastembed, ranking is keyword only.

``serve`` exposes ``/search``, ``/refresh`` and ``/health`` on 127.0.0.1 for the report's Search tab.
It never touches the Store or data/.env.
"""

from __future__ import annotations

import json
import math
import re
import sys
import threading
import types
from collections import Counter
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

import numpy as np

from clari5.vault import _split

EMBED_MODEL = "BAAI/bge-small-en-v1.5"  # 67 MB
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-12-v2"  # 120 MB
INDEX_VERSION = f"{EMBED_MODEL}|passages-700-v2"
PASSAGE_CHARS = 700
MAX_PASSAGES = 30
RERANK_TOP = 30
RRF_K = 60
PHRASE_BOOST = 1.0  # added to the re-rank score (0..1) in proportion to how much of the query appears verbatim
HUB_PENALTY = {"clari5-edition": 0.4, "clari5-name": 0.3}  # overview and entity pages list many findings, so they match most questions
KW_COVER = 0.5  # a note matches on keywords only if it holds this share of the query words, weighted by rarity
SEM_FLOOR = 0.65  # a note with no query word in it must still match this closely in meaning (cosine of its best passage)
_TOKEN = re.compile(r"[a-z0-9]+")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_LINKS = re.compile(r"^## Links\s*$.*?(?=^## |\Z)", re.S | re.M)  # a finding's links list the linked Card's title, which is not the finding's text
_WIKI = re.compile(r"\[\[([^\]|]*\|)?([^\]]*)\]\]")
_MDLINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_STOP = frozenset("a an and are as at be by can for from how in is it of on or that the this to was what when where which who why with".split())

Embedder = Callable[[list[str]], np.ndarray]
Reranker = Callable[[str, list[str]], list[float]]


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


def _words(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def _stub_mmh3() -> None:
    """Windows App Control can block mmh3's DLL; fastembed imports it only for sparse search, which we do not use."""
    try:
        import mmh3  # noqa: F401
    except ImportError:
        sys.modules["mmh3"] = types.ModuleType("mmh3")


def default_embedder(cache_dir: Path | None = None) -> Embedder | None:
    """Local embedding model (one-time download, then offline); None if not usable."""
    _stub_mmh3()
    try:
        from fastembed import TextEmbedding

        model = TextEmbedding(EMBED_MODEL, cache_dir=str(cache_dir) if cache_dir else None)
    except Exception:
        return None

    def embed(texts: list[str]) -> np.ndarray:
        return np.array(list(model.embed(texts)), dtype=np.float32)

    return embed


def default_reranker(cache_dir: Path | None = None) -> Reranker | None:
    """Local cross-encoder; None if not usable (results then keep their fused order)."""
    _stub_mmh3()
    try:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        model = TextCrossEncoder(RERANK_MODEL, cache_dir=str(cache_dir) if cache_dir else None)
    except Exception:
        return None

    def rerank(query: str, passages: list[str]) -> list[float]:
        return [float(s) for s in model.rerank(query, passages)]

    return rerank


@dataclass
class Doc:
    path: str  # relative to the vault, forward slashes
    mtime: float
    size: int
    title: str
    kind: str
    edition: str
    name: str
    category: str
    tags: list[str]
    url: str
    body: str
    file: str = ""  # the note on disk, when this Doc is one Card inside an edition note (path is then "<note>#card-N")


_CARD_SEC = re.compile(r"^## Cards \(\d+\)\s*$(.*?)(?=^## |\Z)", re.S | re.M)
_CARD_META = re.compile(r"^\*([^|*]+?)\s*\|", re.M)


def _card_docs(ed: Doc) -> list[Doc]:
    """Each Card in an edition note as its own searchable Doc. Cards have no note of their own, and the edition note
    is a hub (penalised, capped passages), so without this a Card could never be a result."""
    m = _CARD_SEC.search(ed.body)
    if not m:
        return []
    parts = re.split(r"^### (.+)$", m.group(1), flags=re.M)
    out = []
    for n in range(1, len(parts) - 1, 2):
        title, body = parts[n].strip(), parts[n + 1].strip()
        meta = _CARD_META.search(body)
        # what happened, why it matters and the quotes; not the label line or the action checklist
        body = "\n".join(ln for ln in body.splitlines() if not ln.startswith(("*", "- [ ]", "- [x]")))
        out.append(Doc(path=f"{ed.path}#card-{n // 2 + 1}", mtime=ed.mtime, size=ed.size, title=title,
                       kind="clari5-card", edition=ed.edition, name="", category=meta.group(1).strip() if meta else "",
                       tags=["clari5/card"], url="", body=f"# {title}\n\n{body}", file=ed.path))
    return out


def _read_doc(root: Path, p: Path) -> Doc:
    text = p.read_text(encoding="utf-8", errors="replace")
    fm, body = _split(text)
    body = _COMMENT.sub("", body)
    if fm.get("type") == "clari5-finding":
        body = _LINKS.sub("", body)
    body = body.strip()
    title = next((ln[2:].strip() for ln in body.splitlines() if ln.startswith("# ")), "") or str(fm.get("name") or p.stem)
    tags = fm.get("tags") or []
    tags = [str(t) for t in tags] if isinstance(tags, list) else [str(tags)]
    st = p.stat()
    return Doc(path=p.relative_to(root).as_posix(), mtime=st.st_mtime, size=st.st_size, title=title,
               kind=str(fm.get("type") or ""), edition=str(fm.get("edition") or ""), name=str(fm.get("name") or ""),
               category=str(fm.get("category") or ""), tags=tags, url=str(fm.get("url") or ""), body=body)


def _passages(d: Doc) -> list[str]:
    """~700-character sentence-aligned pieces of the body (headings and quote marks dropped), at least one."""
    flat = _MDLINK.sub(r"\1", _WIKI.sub(r"\2", re.sub(r"[>*]", " ", re.sub(r"^#+ .*$", "", d.body, flags=re.M))))
    flat = re.sub(r"\s+", " ", flat).strip()
    if not flat:
        return [d.title]
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?])\s+", flat):
        if cur and len(cur) + len(s) + 1 > PASSAGE_CHARS:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out[:MAX_PASSAGES]


def _cat_key(name: str) -> str:
    """Menu says "Top Banks", notes say "Banks": compare without the leading "Top"."""
    n = name.strip().lower()
    return n[4:] if n.startswith("top ") else n


def _norm(text: str) -> str:
    return " ".join(_words(text))


class VaultIndex:
    def __init__(self, vault_dir: Path, cache_dir: Path, embedder: Embedder | None | str = "default",
                 reranker: Reranker | None | str = "default"):
        self.root = Path(vault_dir)
        self.cache = Path(cache_dir)
        self._embedder_arg, self._reranker_arg = embedder, reranker
        self._embedder: Embedder | None = None
        self._reranker: Reranker | None = None
        self._embedder_ready = self._reranker_ready = False
        self.docs: list[Doc] = []
        self.passages: list[list[str]] = []  # per doc
        self.pvecs = np.zeros((0, 0), dtype=np.float32)  # all passages, doc order
        self._offsets: list[tuple[int, int]] = []  # per doc: (start, end) rows in pvecs
        self._norm: list[str] = []
        self._tf: list[Counter] = []
        self._df: Counter = Counter()
        self._avg = 1.0
        self._lock = threading.Lock()
        self._cached: dict[str, tuple[float, int, np.ndarray]] = {}
        self._load_cache()

    # ---- models --------------------------------------------------------------------------------
    def _embed(self, texts: list[str]) -> np.ndarray | None:
        if not self._embedder_ready:
            self._embedder = default_embedder(self.cache / "model") if self._embedder_arg == "default" else self._embedder_arg
            self._embedder_ready = True
        if self._embedder is None or not texts:
            return None
        out = self._embedder(texts)
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)

    def _rerank(self, query: str, passages: list[str]) -> list[float] | None:
        if not self._reranker_ready:
            self._reranker = default_reranker(self.cache / "model") if self._reranker_arg == "default" else self._reranker_arg
            self._reranker_ready = True
        return self._reranker(query, passages) if self._reranker else None

    @property
    def semantic(self) -> bool:
        return bool(self.docs) and self.pvecs.shape[0] == sum(len(p) for p in self.passages) and self.pvecs.size > 0

    # ---- cache ---------------------------------------------------------------------------------
    def _load_cache(self) -> None:
        meta, npy = self.cache / "index.json", self.cache / "vectors.npy"
        if not (meta.exists() and npy.exists()):
            return
        try:
            info = json.loads(meta.read_text(encoding="utf-8"))
            vecs = np.load(npy)
            if info.get("version") != INDEX_VERSION or sum(f[3] for f in info["files"]) != len(vecs):
                return
            pos = 0
            for path, mtime, size, n in info["files"]:
                self._cached[path] = (mtime, size, vecs[pos:pos + n])
                pos += n
        except (OSError, ValueError, KeyError, IndexError):
            self._cached = {}

    def _save_cache(self) -> None:
        if not self.semantic:
            return
        self.cache.mkdir(parents=True, exist_ok=True)
        files = [[d.path, d.mtime, d.size, len(self.passages[i])] for i, d in enumerate(self.docs)]
        (self.cache / "index.json").write_text(json.dumps({"version": INDEX_VERSION, "files": files}), encoding="utf-8")
        np.save(self.cache / "vectors.npy", self.pvecs)

    # ---- refresh -------------------------------------------------------------------------------
    def refresh(self) -> dict:
        """Pick up new, changed and deleted notes. Returns counts."""
        with self._lock:
            old: dict[str, list] = {}  # note on disk -> its Docs (the note, plus its Cards for an edition note)
            for i, d in enumerate(self.docs):
                old.setdefault(d.file or d.path, []).append((d, self.passages[i]))
            docs, plist, reuse, todo = [], [], {}, []
            for p in sorted(self.root.rglob("*.md")):
                rel = p.relative_to(self.root)
                if any(part.startswith(".") for part in rel.parts):
                    continue
                st = p.stat()
                key = rel.as_posix()
                prev = old.get(key)
                if prev and prev[0][0].mtime == st.st_mtime and prev[0][0].size == st.st_size:
                    items = prev
                else:
                    d = _read_doc(self.root, p)
                    items = [(d, _passages(d))]
                    if d.kind == "clari5-edition":
                        items += [(c, _passages(c)) for c in _card_docs(d)]
                for d, ps in items:
                    docs.append(d)
                    plist.append(ps)
                    c = self._cached.get(d.path)
                    if c and c[0] == d.mtime and c[1] == d.size and len(c[2]) == len(ps):
                        reuse[d.path] = c[2]
                    else:
                        todo.append(len(docs) - 1)
            removed = len(set(old) - {d.file or d.path for d in docs})
            texts = [f"{docs[i].title}. {s}" for i in todo for s in plist[i]]
            new = self._embed(texts) if todo else None
            by_path = dict(reuse)
            if new is not None:
                pos = 0
                for i in todo:
                    n = len(plist[i])
                    by_path[docs[i].path] = new[pos:pos + n]
                    pos += n
            if docs and all(d.path in by_path for d in docs):
                self.pvecs = np.concatenate([by_path[d.path] for d in docs]).astype(np.float32)
            else:
                self.pvecs = np.zeros((0, 0), dtype=np.float32)
            self.docs, self.passages = docs, plist
            self._offsets, pos = [], 0
            for ps in plist:
                self._offsets.append((pos, pos + len(ps)))
                pos += len(ps)
            self._cached = {d.path: (d.mtime, d.size, self.pvecs[a:b]) for d, (a, b) in zip(docs, self._offsets)} if self.semantic else {}
            self._build_text_index()
            self._save_cache()
            return {"notes": len(docs), "embedded": len(todo) if new is not None else 0, "removed": removed,
                    "semantic": self.semantic}

    def _build_text_index(self) -> None:
        full = [f"{d.title} {d.name} {d.category} {d.body}" for d in self.docs]
        self._norm = [_norm(t) for t in full]
        self._tf = [Counter(_tokens(t)) for t in full]
        self._df = Counter(t for tf in self._tf for t in tf)
        lens = [sum(tf.values()) for tf in self._tf]
        self._avg = (sum(lens) / len(lens)) if lens else 1.0

    def _bm25(self, i: int, terms: list[str]) -> float:
        tf, n = self._tf[i], len(self.docs)
        dl, score = sum(tf.values()) or 1, 0.0
        for t in terms:
            f = tf.get(t, 0)
            if not f:
                continue
            idf = math.log(1 + (n - self._df[t] + 0.5) / (self._df[t] + 0.5))
            score += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * dl / self._avg))
        return score

    def _idf(self, t: str) -> float:
        return math.log(1 + (len(self.docs) - self._df[t] + 0.5) / (self._df[t] + 0.5))

    def _coverage(self, i: int, terms: list[str]) -> float:
        """Share of the query's words (rare words count more) that the note contains."""
        uniq = list(dict.fromkeys(terms))
        total = sum(self._idf(t) for t in uniq)
        return sum(self._idf(t) for t in uniq if self._tf[i].get(t)) / total if total else 0.0

    # ---- query ---------------------------------------------------------------------------------
    @staticmethod
    def _phrase_share(qwords: list[str], doc_norm: str) -> float:
        """Share of the query's word runs (4 words, or the whole query if shorter) found verbatim in the note."""
        if not qwords:
            return 0.0
        k = min(4, len(qwords))
        grams = [" ".join(qwords[i:i + k]) for i in range(len(qwords) - k + 1)]
        padded = f" {doc_norm} "
        return sum(f" {g} " in padded for g in grams) / len(grams)

    def search(self, query: str, category: str = "", edition: str = "", tag: str = "", kind: str = "",
               limit: int = 20) -> list[dict]:
        self.refresh()
        terms, qwords = _tokens(query), _words(query)
        if not terms or not self.docs:
            return []
        keep = [i for i, d in enumerate(self.docs)
                if (not category or _cat_key(d.category) == _cat_key(category))
                and (not edition or d.edition == edition)
                and (not tag or tag in d.tags)
                and (not kind or d.kind == kind)]
        if not keep:
            return []
        fused = {i: 0.0 for i in keep}
        best_p = {i: 0 for i in keep}
        kw = {i: self._bm25(i, terms) for i in keep}
        for r, i in enumerate(sorted((i for i in keep if kw[i] > 0), key=lambda i: -kw[i])):
            fused[i] += 1.0 / (RRF_K + r)
        q, best = None, {}
        if self.semantic:
            q = self._embed([query])
            if q is not None:
                sims = self.pvecs @ q[0]
                for i in keep:
                    a, b = self._offsets[i]
                    j = int(np.argmax(sims[a:b]))
                    best[i], best_p[i] = float(sims[a + j]), j
                for r, i in enumerate(sorted(keep, key=lambda i: -best[i])):
                    fused[i] += 1.0 / (RRF_K + r)
        sem_best = best if self.semantic and q is not None else {}
        keep = [i for i in keep if self._coverage(i, terms) >= KW_COVER or sem_best.get(i, -1.0) >= SEM_FLOOR]  # nothing relevant at all -> no results
        if not keep:
            return []
        share = {i: self._phrase_share(qwords, self._norm[i]) if len(qwords) >= 3 else 0.0 for i in keep}
        pool = sorted(keep, key=lambda i: -(fused[i] + 0.05 * share[i]))[:RERANK_TOP]
        # the passage shown / re-read: the one with most query words, else the best by meaning
        qset = set(terms)
        for i in pool:
            ps = self.passages[i]
            hits = [len(qset & set(_tokens(p))) for p in ps]
            if max(hits) > hits[best_p[i]]:
                best_p[i] = hits.index(max(hits))
        scores = self._rerank(query, [f"{self.docs[i].title}. {self.passages[i][best_p[i]]}" for i in pool])
        final = {}
        for n, i in enumerate(pool):
            base = (1 / (1 + math.exp(-scores[n]))) if scores is not None else fused[i] * 10
            final[i] = base + PHRASE_BOOST * share[i]
            final[i] -= HUB_PENALTY.get(self.docs[i].kind, 0.0)
        order = sorted(pool, key=lambda i: -final[i])[:limit]
        out = []
        for i in order:
            d = self.docs[i]
            out.append({"path": d.file or d.path, "title": d.title, "category": d.category, "edition": d.edition, "type": d.kind,
                        "name": d.name, "tags": d.tags, "url": d.url, "score": round(final[i], 4),
                        "snippet": _snippet(self.passages[i][best_p[i]], terms)})
        return out

    def facets(self) -> dict:
        cats = Counter(d.category for d in self.docs if d.category)
        eds = Counter(d.edition for d in self.docs if d.edition)
        return {"categories": dict(cats), "editions": dict(sorted(eds.items(), reverse=True))}


def _snippet(passage: str, terms: list[str], width: int = 260) -> str:
    low = passage.lower()
    hits = [low.find(t) for t in terms if low.find(t) >= 0]
    start = max(0, min(hits) - 60) if hits else 0
    s = passage[start:start + width]
    return ("…" if start else "") + s + ("…" if start + width < len(passage) else "")


# ---- query understanding (rules, no extra model) -----------------------------------------------
_CAT_ALIASES = {  # words people use -> category key (matched after _cat_key)
    "banks": "banks", "bank": "banks", "competitors": "competitors", "competitor": "competitors",
    "analysts": "analysts", "analyst": "analysts", "journals": "journals", "journal": "journals",
    "regulatory": "regulatory", "regulation": "regulatory", "regulations": "regulatory", "regulator": "regulatory",
    "regulators": "regulatory", "fraud trends": "fraud trends", "fraud trend": "fraud trends",
    "product innovation": "product innovation", "innovation": "product innovation",
    "beyond banking": "beyond banking", "new ideas": "new ideas", "ideas": "new ideas",
    "emerging players": "emerging players", "emerging": "emerging players",
}
_CAT_TRIGGER = r"(?:in|under|from|within|only|category|section|top|inside)"
_FILLER = re.compile(r"^(?:please\s+)?(?:can you\s+)?(?:show|find|search|get|give|list|tell)(?:\s+me)?(?:\s+(?:for|all|the|any))*\s+"
                     r"|^(?:(?:are|is|were|was)\s+there\s+)?(?:any|all|some)\s+(?:new\s+|recent\s+|latest\s+)?(?:news|updates?|notes?|findings?|cards?)?\s*(?:about|on|of|for|regarding|around)?\s*"
                     r"|^(?:what(?:'s| is| are| was| were)|any|all)\s+(?:the\s+)?(?:news|updates?|notes?|findings?)?\s*(?:about|on|of|for)?\s*"
                     r"|^(?:news|updates?|notes?|findings?)\s+(?:about|on|of|for|from)\s+", re.I)


def understand(query: str, facets: dict) -> dict:
    """Read a plain sentence: pick out the category / edition / note type it asks for and the words to search.
    Only phrases that clearly state a filter are applied ("under Banks", "latest edition"); the rest stays in the query."""
    q = " " + re.sub(r"\s+", " ", query.strip()) + " "
    out = {"query": query.strip(), "category": "", "edition": "", "type": "", "applied": []}
    cats = {_cat_key(c): c for c in facets.get("categories", {})}
    for alias in sorted(_CAT_ALIASES, key=len, reverse=True):
        key = _CAT_ALIASES[alias]
        if key not in cats:
            continue
        m = re.search(rf"\s{_CAT_TRIGGER}\s+(?:the\s+)?(?:top\s+)?{re.escape(alias)}\b(?:\s+(?:category|section))?", q, re.I) \
            or re.search(rf"\s(?:top\s+){re.escape(alias)}\b", q, re.I) \
            or re.search(rf"\s{re.escape(alias)}\s+(?:category|section)\b", q, re.I)
        if m:
            out["category"] = cats[key]
            out["applied"].append(f"category {cats[key]}")
            q = q[:m.start()] + " " + q[m.end():]
            break
    eds = list(facets.get("editions", {}))  # newest first
    m = re.search(r"\s(?:in\s+|from\s+|of\s+)?(?:the\s+)?(?:latest|last|newest|current|this week'?s?)\s+(?:weekly\s+)?edition\b", q, re.I)
    if m and eds:
        out["edition"] = eds[0]
    else:
        m = re.search(r"\s(?:in\s+|from\s+|of\s+)?(?:the\s+)?(?:previous|prior|earlier)\s+(?:weekly\s+)?edition\b", q, re.I)
        if m and len(eds) > 1:
            out["edition"] = eds[1]
        else:
            m = re.search(r"\s(?:in\s+|from\s+|of\s+)?(?:edition\s+)?(20\d\d-\d\d-\d\d)\b", q)
            if m and m.group(1) in eds:
                out["edition"] = m.group(1)
            else:
                m = None
    if out["edition"] and m:
        out["applied"].append(f"edition {out['edition']}")
        q = q[:m.start()] + " " + q[m.end():]
    m = re.search(r"\s(?:only\s+)?(?:the\s+)?(?:name|entity|profile)\s+pages?\b", q, re.I)
    if m:
        out["type"] = "clari5-name"
        out["applied"].append("name pages")
        q = q[:m.start()] + " " + q[m.end():]
    cleaned = re.sub(r"\s+", " ", q).strip(" ?.!,;")
    cleaned = _FILLER.sub("", cleaned).strip(" ?.!,;")
    if _tokens(cleaned):
        out["query"] = cleaned
    return out


def suggest(results: list[dict], chosen: dict) -> list[dict]:
    """One-click refinements from what the results contain: each chip is a filter plus how many results it keeps."""
    chips = []
    if not chosen.get("category"):
        cats = Counter(r["category"] for r in results if r["category"])
        for c, n in cats.most_common(3):
            if n < len(results):
                chips.append({"label": f"Only {c}", "count": n, "params": {"category": c}})
    if not chosen.get("edition"):
        eds = Counter(r["edition"] for r in results if r["edition"])
        for e, n in sorted(eds.items(), reverse=True)[:2]:
            if n < len(results):
                chips.append({"label": f"Only edition {e}", "count": n, "params": {"edition": e}})
    if not chosen.get("type"):
        kinds = Counter(r["type"] for r in results)
        for k, label in (("clari5-name", "Name pages"), ("clari5-finding", "Findings only")):
            if 0 < kinds.get(k, 0) < len(results):
                chips.append({"label": label, "count": kinds[k], "params": {"type": k}})
    return chips


# ---- HTTP service ------------------------------------------------------------------------------
def _allowed(origin: str | None) -> bool:
    """The report opens from a file (Origin: null) or localhost; any website origin is refused."""
    if origin is None or origin == "null":
        return True
    host = urlparse(origin).hostname
    return host in ("127.0.0.1", "localhost")


def _host_ok(host_header: str | None) -> bool:
    """Refuse any Host that is not this machine; blocks DNS-rebinding pages that resolve to 127.0.0.1."""
    if not host_header:
        return False
    host = host_header.rsplit(":", 1)[0] if not host_header.startswith("[") else host_header.split("]")[0] + "]"
    return host.lower() in ("127.0.0.1", "localhost", "[::1]")


def make_handler(index: VaultIndex, vault_name: str, settings=None, runner=None):
    """``settings`` adds the Report's Send button: POST /review saves a change list to data/inbox.

    Saving is all this server does itself. Applying runs the code gates and the Claude checker, which take
    minutes, so a ``runner`` (``clari5.learning.auto.AutoRunner``) does it in the background and the page
    asks GET /review/status how it went. Without a runner the reviewer runs ``clari5 ingest``.
    """
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, obj) -> None:
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            origin = self.headers.get("Origin")
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            if not _host_ok(self.headers.get("Host")) or not _allowed(self.headers.get("Origin")):
                return self._send(403, {"error": "origin not allowed"})
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", "null"))
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Clari5-Token")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.end_headers()

        def do_POST(self):
            """The Report's Send button. The change list is saved, never applied here."""
            from clari5.learning import (CHANGE_LIST_MAX_BYTES, InboxError, already_ingested, save_change_list,
                                         token_ok)

            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            # Read the body before answering, even when refusing: a reply to an unread request reaches the
            # browser as a dropped connection instead of the reason.
            raw = self.rfile.read(length) if 0 < length <= CHANGE_LIST_MAX_BYTES else b""
            if not _host_ok(self.headers.get("Host")) or not _allowed(self.headers.get("Origin")):
                return self._send(403, {"error": "origin not allowed"})
            if urlparse(self.path).path != "/review":
                return self._send(404, {"error": "not found"})
            if settings is None:
                return self._send(503, {"error": "this server was started without a data folder"})
            if length < 0:
                return self._send(400, {"error": "bad Content-Length"})
            if length <= 0 or length > CHANGE_LIST_MAX_BYTES:
                return self._send(413, {"error": "change list missing or too large"})
            if not token_ok(settings, self.headers.get("X-Clari5-Token", "")):
                return self._send(403, {"error": "this Report was not made for this data folder"})
            try:
                path, sha = save_change_list(settings, raw)
            except InboxError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                print(f"vault-serve error: {e!r}", file=sys.stderr)
                return self._send(500, {"error": "internal error"})
            done = already_ingested(settings, sha)
            if runner is None or done:
                return self._send(200, {"ok": True, "file": path.name, "applied": done, "auto": False,
                                        "next": "already applied" if done else "run: clari5 ingest"})
            # Answer now and apply in the background: the checker takes minutes and the button must not wait.
            try:
                runner.submit(path.name)
            except Exception as e:
                print(f"vault-serve error: {e!r}", file=sys.stderr)
                return self._send(200, {"ok": True, "file": path.name, "applied": False, "auto": False,
                                        "next": "run: clari5 ingest"})
            return self._send(200, {"ok": True, "file": path.name, "applied": False, "auto": True,
                                    "status": "/review/status", "next": "applying your review"})

        def do_GET(self):
            if not _host_ok(self.headers.get("Host")) or not _allowed(self.headers.get("Origin")):
                return self._send(403, {"error": "origin not allowed"})
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/search":
                    try:
                        limit = max(1, min(int(q.get("limit", 20)), 100))
                    except ValueError:
                        limit = 20
                    index.refresh()
                    u2 = understand(q.get("q", ""), index.facets()) if q.get("smart", "1") != "0" else \
                        {"query": q.get("q", ""), "category": "", "edition": "", "type": "", "applied": []}
                    chosen = {k: q.get(k, "") or u2[k] for k in ("category", "edition", "type")}  # what you picked beats what I read
                    res = index.search(u2["query"], chosen["category"], chosen["edition"], q.get("tag", ""),
                                       chosen["type"], max(limit, 50))
                    u2.update({k: chosen[k] for k in chosen})
                    u2["applied"] = [a for a in u2["applied"] if not any(q.get(k) for k in ("category", "edition", "type")
                                                                          if a.startswith({"category": "category", "edition": "edition", "type": "name"}[k]))]
                    return self._send(200, {"vault": vault_name, "semantic": index.semantic, "results": res[:limit],
                                            "understood": u2, "chips": suggest(res, chosen)})
                if u.path == "/review/status":
                    # How the background ingest is going. Behind the same token as sending a review:
                    # it carries the reasons changes were refused, which are the reviewer's business.
                    from clari5.learning import token_ok

                    if runner is None:
                        return self._send(200, {"state": "off", "waiting": 0, "last": None})
                    if settings is None or not token_ok(settings, self.headers.get("X-Clari5-Token", "")):
                        return self._send(403, {"error": "this Report was not made for this data folder"})
                    return self._send(200, runner.status())
                if u.path == "/refresh":
                    return self._send(200, index.refresh())
                if u.path == "/health":
                    index.refresh()
                    return self._send(200, {"ok": True, "vault": vault_name, "notes": len(index.docs),
                                            "semantic": index.semantic, "review_inbox": settings is not None,
                                            "auto_ingest": runner is not None, **index.facets()})
            except Exception as e:  # keep the service up
                print(f"vault-serve error: {e!r}", file=sys.stderr)  # the detail stays in this window, not the browser
                return self._send(500, {"error": "internal error"})
            self._send(404, {"error": "not found"})

    return Handler


def serve(vault_dir: Path, cache_dir: Path, port: int = 8765, embedder="default", reranker="default",
          settings=None, runner=None) -> None:
    index = VaultIndex(vault_dir, cache_dir, embedder, reranker)
    print(f"indexing {vault_dir} ...", flush=True)
    info = index.refresh()
    mode = "plain-language + keyword" if info["semantic"] else "keyword only (model not available)"
    print(f"{info['notes']} notes ready ({mode}). Listening on http://127.0.0.1:{port}  (Ctrl+C to stop)", flush=True)
    if settings is not None and runner is not None:
        print(f"the Report's Send button writes to {settings.inbox_dir} and is applied here "
              f"(ingest, then learn). Progress appears in this window.", flush=True)
    elif settings is not None:
        print(f"the Report's Send button writes to {settings.inbox_dir}; apply it with: clari5 ingest", flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port),
                              make_handler(index, Path(vault_dir).resolve().name, settings, runner))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
