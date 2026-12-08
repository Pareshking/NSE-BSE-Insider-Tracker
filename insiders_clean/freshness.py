"""Is the site's nightly update late? (8 Dec 2026)

The top bar's "Data to" date is the newest filing in the data, never compared with the clock: when GitHub dropped the
nightly run (16 Nov, 7 Dec 2026) the site looked current while it was a day or more behind. This compares the clean
step's own run date (clean/latest.json, written by scripts/clean_writer.py) with the clock.

The nightly is due 18:00 UTC Monday to Friday (.github/workflows/r2-storage.yml). A run started late, after midnight UTC,
writes the next day's date, so the run for a slot D always carries D or later. The update is late when some slot D,
`ALLOW_HOURS` past due, has no run dated D or later. NSE holidays need no calendar: the nightly runs on them too.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

DUE_HOUR_UTC = 18
DUE_WEEKDAYS = (0, 1, 2, 3, 4)
# GitHub started the nightly a median 4-6 hours late (Nov-Dec 2026), p90 about 10; the watchdog restarts a dropped one.
ALLOW_HOURS = 14


def last_slot_due(now: datetime, allow_hours: int = ALLOW_HOURS) -> date:
    """The latest weekday slot that is at least `allow_hours` past its 18:00 UTC due time."""
    limit = now.astimezone(timezone.utc) - timedelta(hours=allow_hours)
    d = limit.date() if limit.hour >= DUE_HOUR_UTC else limit.date() - timedelta(days=1)
    while d.weekday() not in DUE_WEEKDAYS:
        d -= timedelta(days=1)
    return d


def update_late(run_date: str | None, now: datetime | None = None) -> bool:
    """True when the clean step's run date is older than the last slot that should have run by now. An unreadable or
    missing date is not called late here (the page says "No clean data yet" for that)."""
    try:
        ran = date.fromisoformat(str(run_date)[:10])
    except (TypeError, ValueError):
        return False
    return ran < last_slot_due(now or datetime.now(timezone.utc))
