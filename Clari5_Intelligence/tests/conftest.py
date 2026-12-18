import pytest

from clari5.clock import FixedClock
from clari5.store import Store


@pytest.fixture
def clock():
    return FixedClock("2026-12-20T21:00:00")


@pytest.fixture
def store(tmp_path, clock):
    s = Store(tmp_path / "data" / "store.db", tmp_path / "data" / "snapshots", clock)
    yield s
    s.close()
