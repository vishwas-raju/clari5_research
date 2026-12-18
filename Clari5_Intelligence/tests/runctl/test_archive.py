from datetime import date

import pytest

from clari5.archive import ArchiveError, archive_old, is_readonly, restore, search
from clari5.clock import FixedClock
from clari5.review import approve, publish

from runctl.harness import card_call, run_week, supported

RK = "2026-12-20"
SCRIPT = {
    "writer": [card_call("RBI sets mule account rules", ["RBI issued final directions on mule accounts [F1]."], ["F1"],
                         status_label="Final")],
    "checker-1-0": [supported("C20261220-1")],
}


@pytest.fixture
def svc(tmp_path):
    s = run_week(tmp_path, SCRIPT)
    approve(s, RK, "Neeta Kini")
    publish(s, RK)
    return s


def test_not_archived_within_31_days(svc):
    assert archive_old(svc, date(2027, 1, 20)) == []  # 31 days old
    assert not svc.store.get_edition(RK)["archived"]


def test_archive_after_31_days_read_only_and_kept(svc):
    active = svc.settings.editions_dir / "active" / RK
    files = sorted(p.name for p in active.iterdir())
    assert archive_old(svc, date(2027, 1, 21)) == [RK]  # 32 days old
    ed = svc.store.get_edition(RK)
    assert ed["archived"] and ed["state"] == "Archived"
    arch = svc.settings.editions_dir / "archive" / RK
    assert not active.exists()
    assert sorted(p.name for p in arch.iterdir()) == files  # Report, data file, deck: nothing deleted
    assert all(is_readonly(p) for p in arch.iterdir())
    assert svc.store.get_finding("F1")  # evidence kept
    assert svc.store.get_snapshot(svc.store.get_finding("F1")["snapshot_hash"])
    assert RK not in [e["run_key"] for e in svc.store.editions(include_archived=False)]


def test_restore(svc):
    archive_old(svc, date(2027, 1, 21))
    restore(svc, RK, by="owner")
    ed = svc.store.get_edition(RK)
    assert not ed["archived"] and ed["state"] == "Published"
    active = svc.settings.editions_dir / "active" / RK
    assert active.exists() and not any(is_readonly(p) for p in active.iterdir())
    with pytest.raises(ArchiveError):
        restore(svc, RK)


def test_search_active_month_and_include_archive(svc):
    svc.clock = FixedClock("2027-01-25T10:00:00")
    archive_old(svc, date(2027, 1, 25))
    assert search(svc, "mule", today=date(2027, 1, 25)) == []
    hits = search(svc, "mule", include_archive=True, today=date(2027, 1, 25))
    assert hits and hits[0]["edition_date"] == RK and hits[0]["archived"] is True
    assert hits[0]["label"] == ""  # on a checked Card
    sbi = search(svc, "fraud shield", include_archive=True, today=date(2027, 1, 25))
    assert sbi and sbi[0]["label"] == "Not reviewed"
