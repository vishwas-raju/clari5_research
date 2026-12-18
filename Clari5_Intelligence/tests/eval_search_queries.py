"""Retrieval eval: ~30 plain-language questions against the real vault, scored automatically.

A finding note is "relevant" to a query if its title+text matches ALL the patterns listed for it.
Metrics: hit@1, hit@3, hit@5, MRR, and how often a non-finding page (Name / Edition hub) is ranked first.
Run:  uv run python tests/eval_search_queries.py        (needs the downloaded models; first run indexes the vault)
Exit code 1 if hit@5 < 0.90 or hit@1 < 0.70.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clari5.vaultsearch import VaultIndex  # noqa: E402

# (query as a person would type it, [patterns that must ALL appear in a relevant finding], filters)
QUERIES = [
    ("which banks can freeze suspected mule accounts", [r"mule", r"hold|freez|block"], {}),
    ("what happened to Kotak Mahindra Bank's digital services", [r"Kotak", r"suspend|restor"], {}),
    ("Vietnam central bank rules for AI", [r"State Bank of Vietnam|SBV", r"\bAI\b|artificial intelligence"], {}),
    ("Kuwait ban on cash payments for online orders", [r"Kuwait", r"cash"], {}),
    ("SBI warning about AI voice cloning scams", [r"voice", r"SBI|State Bank of India"], {}),
    ("SEON AI agents fraud detection accuracy", [r"SEON", r"agent"], {}),
    ("what guidelines did AMLA publish", [r"AMLA", r"guideline"], {}),
    ("I4C arrests in cybercrime crackdown", [r"I4C", r"arrest"], {}),
    ("FATF report on gaming and gambling money laundering", [r"FATF", r"gaming|gambling"], {}),
    ("Visa scam disruption billion in fraud", [r"Visa", r"scam"], {}),
    ("does open banking increase digital transactions", [r"open banking", r"transaction"], {}),
    ("BioCatch stopped attempted fraud at mid-market banks", [r"BioCatch"], {}),
    ("Feedzai partnership for digital onboarding", [r"Feedzai", r"partner"], {}),
    ("HDFC Bank glitch repeated transaction alerts", [r"HDFC", r"glitch|alert"], {}),
    ("Germany replacing its money laundering act", [r"German", r"Money Laundering Act|GwG|GwBG"], {}),
    ("Javelin Best in Class scorecard", [r"Javelin", r"Best in Class|scorecard"], {}),
    ("Lloyds rating upgrade by Shore Capital", [r"Shore Capital", r"Lloyds"], {}),
    ("Thawani Pay licence from Central Bank of Oman", [r"Thawani"], {}),
    ("which startup raised funding from FGV Capital", [r"FaceSign|FGV Capital", r"raised"], {}),
    ("behavioral biometrics and device signals for digital trust", [r"biometric", r"device"], {}),
    ("NPCI using infrastructure as code tools", [r"NPCI", r"Infrastructure as Code|GitOps|NetBox"], {}),
    ("Singapore police charging people over money mule scams", [r"Singapore", r"mule|scam"], {}),
    ("Bank of Thailand freezing accounts", [r"Thailand", r"freez|frozen"], {}),
    ("Group-IB view on separate hacking and fraud response teams", [r"Group-IB"], {}),
    ("what will Commonwealth Bank never ask customers", [r"Commonwealth|CommBank", r"never ask|scam"], {}),
    ("Department of Telecommunications Financial Fraud Risk Indicator", [r"Fraud Risk Indicator|\bFRI\b"], {}),
    ("SAMA digital assets regulatory sandbox", [r"SAMA", r"sandbox|digital asset"], {}),
    ("attack tree distance measures paper", [r"attack tree"], {}),
    ("dynamic friction for low risk customers", [r"friction"], {}),
    ("Canara Bank FIR against asset recovery officers", [r"Canara"], {}),
    # messy / short / abbreviation queries
    ("kotak bank outage??", [r"Kotak", r"suspend|restor|disrupt"], {}),
    ("rbi kyc debit hold sop", [r"Reserve Bank|RBI", r"debit hold|Standard Operating Procedure"], {}),
    ("WAMD KNET instant transfer", [r"WAMD|KNET"], {}),
]

# filter cases: every returned result must satisfy `check`, and at least one result must come back
FILTER_CASES = [
    ("mule accounts", {"category": "Regulatory"}, lambda r: r["category"] == "Regulatory"),
    ("scam warnings", {"edition": "2026-12-13"}, lambda r: r["edition"] == "2026-12-13"),
    ("Kotak outage", {"category": "Top Banks"}, lambda r: r["category"] == "Banks"),
    ("fraud prevention partnership", {"category": "Top Competitors"}, lambda r: r["category"] == "Competitors"),
    ("open banking", {"category": "Top Journals", "edition": "2026-12-16"}, lambda r: r["category"] == "Journals" and r["edition"] == "2026-12-16"),
]


# off-topic or nonsense: nothing in the vault answers these, so no results should come back
NEGATIVE = ["zzzqxv plugh xyzzy", "zebra unicorn", "banana smoothie recipe", "how to bake sourdough bread", "best pizza in naples",
            "the weather in paris tomorrow", "asdfghjkl", "who won the football world cup"]


def main() -> int:
    ix = VaultIndex(ROOT.parent / "vault", ROOT.parent / "data" / "vault_index")
    info = ix.refresh()
    print(f"index: {info}")
    by_path = {d.path: d for d in ix.docs}

    def relevant(path: str, pats: list[str]) -> bool:
        d = by_path[path]
        if d.kind != "clari5-finding":
            return False
        text = d.title + " " + d.body
        return all(re.search(p, text, re.I) for p in pats)

    totals = {"h1": 0, "h3": 0, "h5": 0, "mrr": 0.0, "hub1": 0, "norel": 0}
    print(f"\n{'#':>2} {'rank':>4}  query  ->  top result")
    for n, (q, pats, filt) in enumerate(QUERIES, 1):
        n_rel = sum(relevant(d.path, pats) for d in ix.docs)
        res = ix.search(q, limit=10, **filt)
        rank = next((i for i, r in enumerate(res, 1) if relevant(r["path"], pats)), None)
        totals["h1"] += rank == 1
        totals["h3"] += bool(rank and rank <= 3)
        totals["h5"] += bool(rank and rank <= 5)
        totals["mrr"] += 1 / rank if rank else 0
        totals["hub1"] += bool(res and by_path[res[0]["path"]].kind != "clari5-finding")
        totals["norel"] += n_rel == 0
        top = res[0] if res else {"title": "(no results)", "path": ""}
        flag = "OK " if rank == 1 else ("~  " if rank else "MISS")
        print(f"{n:2d} {str(rank or '-'):>4} {flag} {q[:58]:58s} -> {top['title'][:60]}  [relevant notes in vault: {n_rel}]")
    n = len(QUERIES)
    print(f"\nhit@1={totals['h1']/n:.2f}  hit@3={totals['h3']/n:.2f}  hit@5={totals['h5']/n:.2f}  MRR={totals['mrr']/n:.2f}  "
          f"hub-page-first={totals['hub1']}/{n}  queries with no relevant note at all (bad test)={totals['norel']}")

    print("\nfilter cases:")
    bad = 0
    for q, filt, check in FILTER_CASES:
        res = ix.search(q, limit=20, **filt)
        ok = bool(res) and all(check(r) for r in res)
        bad += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {q!r} {filt} -> {len(res)} results")
    print("\nnonsense / off-topic queries (expect no results):")
    for q in NEGATIVE:
        res = ix.search(q, limit=10)
        good = not res
        bad += not good
        print(f"  {'PASS' if good else 'FAIL'}  {q!r} -> {len(res)} results" + (f" (top: {res[0]['title'][:50]})" if res else ""))
    ok = totals["h5"] / n >= 0.90 and totals["h1"] / n >= 0.70 and not bad
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
