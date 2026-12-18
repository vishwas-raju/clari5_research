"""Shared test helpers."""


def finding_row(run_key="2026-12-20", name_id="rbi", name="RBI", claim="RBI issued directions on mule accounts",
                quotes=None, state="to_writer", **kw):
    base = {
        "run_key": run_key, "batch_id": "b", "name_id": name_id, "name": name, "category": "regulatory",
        "title": "RBI circular", "claim": claim,
        "quotes": quotes or [{"text": "banks shall report mule accounts", "snapshot": "h", "start": 0, "end": 10, "page": "unknown"}],
        "url": "https://www.rbi.org.in/x", "state": state, "relevance": 4,
    }
    base.update(kw)
    return base
