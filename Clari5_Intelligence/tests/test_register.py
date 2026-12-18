from datetime import date, timedelta

import pytest
import yaml

from clari5.register import RegisterError, is_due, load_customers, load_profile, load_register


def test_register_has_115_unique_names_and_spec_counts():
    reg = load_register()
    assert len(reg.entries) == 115
    by_group: dict[str, list] = {}
    for e in reg.entries:
        by_group.setdefault(e.group, []).append(e)
    counts = {g: (len(v), sum(1 for e in v if e.tier == 1)) for g, v in by_group.items()}
    # architecture spec §6 batch table
    assert counts == {
        "regulators": (23, 11),
        "security_other": (6, 0),
        "banks_india_mena": (26, 5),
        "banks_apac_eu_au": (26, 7),
        "competitors_startups": (15, 10),
        "analysts_journals": (19, 11),
    }


def test_bank_in_two_regions_is_one_entry():
    reg = load_register()
    cba = [e for e in reg.entries if e.name == "Commonwealth Bank"]
    assert len(cba) == 1
    assert set(cba[0].regions) == {"APAC", "Australia"}


def test_duplicate_entry_rejected(tmp_path):
    data = {"entries": [
        {"id": "a", "name": "Same Bank", "group": "g", "pass": "B", "kind": "bank", "type": "watchlist",
         "tier": 1, "regions": ["India"], "locale": "IN", "source_rank": 2},
        {"id": "b", "name": "same  bank", "group": "g", "pass": "B", "kind": "bank", "type": "watchlist",
         "tier": 2, "regions": ["India"], "locale": "IN", "source_rank": 2},
    ]}
    p = tmp_path / "r.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(RegisterError) as e:
        load_register(p)
    assert "'a'" in str(e.value) and "'b'" in str(e.value)


def test_tier2_rotation_covers_all_in_four_runs():
    reg = load_register()
    start = date(2026, 12, 20)
    tier2 = [e for e in reg.entries if e.tier == 2]
    for offset in range(4):  # any four consecutive runs
        seen = set()
        for i in range(4):
            seen |= {e.id for e in tier2 if is_due(e, start + timedelta(weeks=offset + i))}
        assert seen == {e.id for e in tier2}
    due = reg.due(start)
    assert all(e.tier == 1 for e in reg.entries if e.tier == 1 and e in due)
    assert 44 <= len(due) <= 44 + len(tier2) // 2  # tier 1 + about a quarter of tier 2


def test_search_queries_hold_public_terms_only():
    reg = load_register()
    q = reg.by_id("rbi").search_queries()
    assert len(q) <= 2 and all("RBI" in x or "rbi.org.in" in x for x in q)


def test_profile_and_customers():
    assert "Genie" in load_profile().modules
    assert load_customers() == []
