"""Search accuracy check on the real vault (slow, needs the downloaded models).

Run:  uv run python tests/eval_vaultsearch.py
Samples finding notes and asks: does an exact quote, a mid-note quote or the title bring that note to the top?
"""

import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clari5.vaultsearch import VaultIndex  # noqa: E402


def words(d, n, off=0):
    body = re.sub(r"^#+ .*$", "", d.body, flags=re.M)
    return " ".join(re.sub(r"[>\[\]*]", "", body).split()[off:off + n])


def main(n: int = 80) -> None:
    ix = VaultIndex(ROOT.parent / "vault", ROOT.parent / "data" / "vault_index")
    ix.refresh()
    random.seed(1)
    pool = [d for d in ix.docs if d.kind == "clari5-finding" and len(d.body) > 300]
    sample = random.sample(pool, min(n, len(pool)))
    kinds = {"exact 12 words": lambda d: words(d, 12), "mid-note 10 words": lambda d: words(d, 10, 25),
             "title": lambda d: d.title}
    for name, make in kinds.items():
        ranks = []
        for d in sample:
            paths = [r["path"] for r in ix.search(make(d), limit=30)]
            ranks.append(paths.index(d.path) + 1 if d.path in paths else 999)
        t1 = sum(r == 1 for r in ranks) / len(ranks)
        t5 = sum(r <= 5 for r in ranks) / len(ranks)
        print(f"{name:18s} top1={t1:.2f} top5={t5:.2f} miss={sum(r == 999 for r in ranks)}/{len(ranks)}")


if __name__ == "__main__":
    main()
