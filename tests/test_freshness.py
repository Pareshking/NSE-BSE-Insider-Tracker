"""insiders_clean/freshness.py: the top bar says when the nightly update is late (8 Dec 2026)."""
from __future__ import annotations

from datetime import datetime, timezone

from insiders_clean.freshness import last_slot_due, update_late

UTC = timezone.utc


def test_the_last_slot_allows_for_githubs_late_starts():
    # Tue 8 Dec 2026 05:08 UTC: Monday's 18:00 slot is only 11 hours old, so Friday's is the last one owed
    assert str(last_slot_due(datetime(2026, 12, 8, 5, 8, tzinfo=UTC))) == '2026-12-04'
    # Tue 8 Dec 09:00 UTC: Monday's slot is 15 hours old
    assert str(last_slot_due(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))) == '2026-12-07'
    # Sunday: Friday's
    assert str(last_slot_due(datetime(2026, 12, 6, 12, 0, tzinfo=UTC))) == '2026-12-04'


def test_late_when_a_whole_slot_was_missed():
    now = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    assert update_late('2026-12-05', now)          # Friday's run (started 03:55 Sat UTC), Monday's never ran
    assert not update_late('2026-12-07', now)      # Monday's ran on time
    assert not update_late('2026-12-08', now)      # Monday's ran late, after midnight UTC
    assert not update_late(None, now)
    assert not update_late('garbage', now)
    # the weekend is not late: Friday's run is the newest owed until Monday 18:00 + 14 h
    assert not update_late('2026-12-05', datetime(2026, 12, 7, 20, 0, tzinfo=UTC))
