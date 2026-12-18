"""Run key, report window and schedule times (product spec §3 Date rules, architecture spec §8)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta


def run_key_for(now: datetime, run_weekday: int = 6) -> date:
    """The date of the run's Sunday start: the most recent run weekday on or before today."""
    d = now.date()
    return d - timedelta(days=(d.weekday() - run_weekday) % 7)


def compute_window(run_key: date, last_success_end: date | None, days: int = 7, max_catchup: int = 30) -> tuple[date, date]:
    """Window: the 7 days before the run date; after a missed run, from the last successful run, up to 30 days."""
    end = run_key
    if last_success_end is None:
        return end - timedelta(days=days), end
    start = max(last_success_end, end - timedelta(days=max_catchup))
    if start >= end:
        start = end - timedelta(days=days)
    return start, end


def at(day: date, t: time, tz) -> datetime:
    return datetime.combine(day, t, tzinfo=tz)


def cutoff_time(run_key: date, cutoff: time, tz) -> datetime:
    """The research cut-off: Monday at 05:00 after a Sunday start."""
    return at(run_key + timedelta(days=1), cutoff, tz)


def draft_due_time(run_key: date, due: time, tz) -> datetime:
    return at(run_key + timedelta(days=1), due, tz)
