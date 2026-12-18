"""Clocks. All run-control code takes a Clock so tests can fix and move time."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def __init__(self, tz: str | ZoneInfo = IST):
        self.tz = ZoneInfo(tz) if isinstance(tz, str) else tz

    def now(self) -> datetime:
        return datetime.now(self.tz)


class FixedClock:
    """A clock that only moves when told to. ``tick`` advances it after each ``now`` call."""

    def __init__(self, at: datetime | str, tick: timedelta = timedelta(0)):
        if isinstance(at, str):
            at = datetime.fromisoformat(at)
        if at.tzinfo is None:
            at = at.replace(tzinfo=IST)
        self._now = at
        self.tick = tick

    def now(self) -> datetime:
        current = self._now
        self._now = self._now + self.tick
        return current

    def advance(self, delta: timedelta) -> None:
        self._now = self._now + delta

    def set(self, at: datetime | str) -> None:
        if isinstance(at, str):
            at = datetime.fromisoformat(at)
        if at.tzinfo is None:
            at = at.replace(tzinfo=IST)
        self._now = at


def utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
