"""scripts/nightly_watchdog.py: when a nightly run was due, and whether to start it."""
from __future__ import annotations

from datetime import datetime, timezone

import nightly_watchdog as w

UTC = timezone.utc


def test_due_is_the_last_weekday_slot_past_the_grace():
    # Tue 17 Nov 2026 01:37 UTC: R2 Storage Write was due Mon 16 Nov 18:00 (7h37 ago, past the 6h grace)
    assert w.last_due(datetime(2026, 11, 17, 1, 37, tzinfo=UTC), (0, 1, 2, 3, 4), 18) == datetime(2026, 11, 16, 18, tzinfo=UTC)
    # Mon 16 Nov 20:00: Monday's slot is only 2h old, so the last one past the grace is Friday 13 Nov
    assert w.last_due(datetime(2026, 11, 16, 20, 0, tzinfo=UTC), (0, 1, 2, 3, 4), 18) == datetime(2026, 11, 13, 18, tzinfo=UTC)
    # Sun 15 Nov: NSE events runs Mon-Sat, so Saturday 14 Nov 16:00
    assert w.last_due(datetime(2026, 11, 15, 7, 37, tzinfo=UTC), (0, 1, 2, 3, 4, 5), 16) == datetime(2026, 11, 14, 16, tzinfo=UTC)


def test_decide_starts_only_a_dropped_run():
    due = datetime(2026, 11, 16, 18, tzinfo=UTC)
    old = {'event': 'schedule', 'status': 'completed', 'conclusion': 'success', 'createdAt': '2026-11-14T02:45:25Z'}
    assert w.decide([old], due) == 'start'                       # 16 Nov 2026: nothing since Friday
    late = {**old, 'createdAt': '2026-11-17T00:10:00Z'}
    assert w.decide([late, old], due) == 'ok'                    # started late but succeeded
    waiting = {**old, 'status': 'queued', 'conclusion': None, 'createdAt': '2026-11-17T01:00:00Z'}
    assert w.decide([waiting, old], due) == 'busy'               # never queue a second behind it
    failed = {**late, 'conclusion': 'failure'}
    assert w.decide([failed, old], due) == 'start'


def test_a_results_backfill_is_not_the_nightly():
    due = datetime(2026, 11, 16, 16, tzinfo=UTC)
    name = 'NSE Corporate Events (all)'
    backfill = {'event': 'workflow_dispatch', 'status': 'completed', 'conclusion': 'success',
                'createdAt': '2026-11-16T20:00:00Z', 'displayTitle': 'NSE Corporate Events (results)'}
    assert w.decide([backfill], due, name) == 'start'
    assert w.decide([{**backfill, 'displayTitle': name}], due, name) == 'ok'


def test_a_run_red_only_from_the_data_alarm_is_not_restarted():
    due = datetime(2026, 11, 16, 18, tzinfo=UTC)
    alarm = {'event': 'schedule', 'status': 'completed', 'conclusion': 'failure', 'createdAt': '2026-11-17T00:10:00Z',
             'failed_steps': ['Alarm: data not written']}
    assert w.decide([alarm], due) == 'ok'
    crashed = {**alarm, 'failed_steps': ['NSE Bulk', 'Alarm: data not written']}
    assert w.decide([crashed], due) == 'start'
    unknown = {**alarm, 'failed_steps': None}
    assert w.decide([unknown], due) == 'start'


def test_a_run_its_guard_skipped_did_not_do_the_night():
    # Before 8 Dec 2026 a backup run whose guard skipped the work was green in seconds and counted as the night's run
    due = datetime(2026, 12, 7, 18, tzinfo=UTC)
    skipped = {'event': 'schedule', 'status': 'completed', 'conclusion': 'success', 'createdAt': '2026-12-08T01:00:00Z',
               'worked': False}
    assert w.decide([skipped], due) == 'start'
    assert w.decide([{**skipped, 'worked': True}], due) == 'ok'


def test_the_guard_does_not_wait_for_itself():
    due = datetime(2026, 12, 7, 18, tzinfo=UTC)
    me = {'databaseId': 7, 'event': 'schedule', 'status': 'in_progress', 'conclusion': None,
          'createdAt': '2026-12-08T03:00:00Z'}
    assert w.decide([me], due, self_id=7) == 'start'
    other = {**me, 'databaseId': 8, 'status': 'queued'}
    assert w.decide([me, other], due, self_id=7) == 'busy'


def test_repeated_crashes_stop_restarting():
    due = datetime(2026, 12, 3, 18, tzinfo=UTC)
    crash = {'event': 'schedule', 'status': 'completed', 'conclusion': 'failure', 'createdAt': '2026-12-03T19:25:00Z',
             'failed_steps': ['NSE Insider', 'Alarm: data not written']}
    assert w.decide([crash] * (w.MAX_STARTS - 1), due) == 'start'
    assert w.decide([crash] * w.MAX_STARTS, due) == 'gave-up'


def test_a_backfill_of_the_nightly_workflow_is_not_the_nightly():
    due = datetime(2026, 12, 7, 18, tzinfo=UTC)
    backfill = {'event': 'workflow_dispatch', 'status': 'completed', 'conclusion': 'success',
                'createdAt': '2026-12-08T02:00:00Z', 'displayTitle': 'R2 Storage Write (NSE + BSE) backfill 2026-11-30'}
    name = w.WATCHED['r2-storage.yml'][2]
    assert w.decide([backfill], due, name) == 'start'
    assert w.decide([{**backfill, 'displayTitle': name}], due, name) == 'ok'


def test_precompute_is_owed_after_a_newer_nightly():
    nightly = [{'status': 'completed', 'conclusion': 'success', 'createdAt': '2026-12-08T05:08:00Z'}]
    old = {'status': 'completed', 'conclusion': 'success', 'createdAt': '2026-12-05T04:16:00Z'}
    assert w.precompute_state(nightly, [old]) == 'start'      # dropped or replaced in the group
    new = {**old, 'createdAt': '2026-12-08T05:30:00Z'}
    assert w.precompute_state(nightly, [new, old]) == 'ok'
    assert w.precompute_state(nightly, [{**new, 'conclusion': 'failure'}, old]) == 'start'
    assert w.precompute_state(nightly, [{**new, 'status': 'queued'}]) == 'busy'
    assert w.precompute_state([], [old]) == 'ok'


def test_a_failing_precompute_is_not_restarted_in_a_loop():
    nightly = [{'status': 'completed', 'conclusion': 'success', 'createdAt': '2026-12-08T05:08:00Z'}]
    fail = {'status': 'completed', 'conclusion': 'failure', 'createdAt': '2026-12-08T05:30:00Z'}
    assert w.precompute_state(nightly, [fail]) == 'start'
    assert w.precompute_state(nightly, [fail] * w.PRECOMPUTE_TRIES) == 'gave-up'


def test_the_watchdog_job_inside_a_workflow_is_not_work(monkeypatch):
    # 8 Dec 2026: the watchdog runs as the last job of other workflows; a run whose guard skipped the work must still
    # read as not having worked, although its watchdog job succeeded
    import json as _json
    jobs = {'jobs': [{'name': 'guard', 'conclusion': 'success', 'steps': []},
                     {'name': 'collect', 'conclusion': 'skipped', 'steps': []},
                     {'name': 'watchdog', 'conclusion': 'success', 'steps': []}]}
    runs = [{'databaseId': 1, 'event': 'schedule', 'status': 'completed', 'conclusion': 'success',
             'createdAt': '2026-12-08T20:00:00Z', 'displayTitle': 'NSE Corporate Events (daily)'}]

    def fake_gh(*args):
        return _json.dumps(runs) if args[:2] == ('run', 'list') else _json.dumps(jobs)

    monkeypatch.setattr(w, 'gh', fake_gh)
    got = w.runs_since('o/r', 'nse-events.yml', datetime(2026, 12, 8, 16, tzinfo=UTC))
    assert got[0]['worked'] is False
    assert w.decide(got, datetime(2026, 12, 8, 16, tzinfo=UTC), 'NSE Corporate Events (all)') == 'start'


def test_every_nightly_workflow_ends_with_the_watchdog():
    # Plain text, no PyYAML (not installed in CI): the watchdog job is the last block of each file.
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / '.github' / 'workflows'
    for wf in ('nse-events.yml', 'announcement-collect.yml', 'industry.yml', 'precompute-slim.yml'):
        text = (root / wf).read_text(encoding='utf-8')
        top_jobs = re.findall(r'(?m)^  ([a-z][a-z0-9_-]*):\s*$', text[text.index('\njobs:'):])
        assert top_jobs[-1] == 'watchdog', wf
        job = text[text.index('\n  watchdog:'):]
        needs = re.search(r'needs: \[([^\]]*)\]', job).group(1)
        assert {n.strip() for n in needs.split(',')} == set(top_jobs[:-1]), wf
        assert "github.event_name != 'pull_request'" in job and "github.ref == 'refs/heads/main'" in job, wf
        assert 'actions: write' in job, wf
        assert 'concurrency:' not in job, wf          # a cancelled waiting job would turn the whole run cancelled
        assert 'continue-on-error: true' in job and job.rstrip().endswith('scripts/nightly_watchdog.py'), wf


def test_two_slots_a_day_each_is_due():
    days, hours = w.WATCHED['r2-storage.yml'][:2]
    assert hours == (10, 18)
    # Thu 10 Dec 2026 12:00 UTC, no grace (the guard): the early 10:00 slot is the latest
    assert w.last_due(datetime(2026, 12, 10, 12, tzinfo=UTC), days, hours, 0) == datetime(2026, 12, 10, 10, tzinfo=UTC)
    # 20:00: the evening slot
    assert w.last_due(datetime(2026, 12, 10, 20, tzinfo=UTC), days, hours, 0) == datetime(2026, 12, 10, 18, tzinfo=UTC)
    # Fri 11 Dec 01:00 with the watchdog's 4 h grace: Thursday's evening slot
    assert w.last_due(datetime(2026, 12, 11, 1, tzinfo=UTC), days, hours) == datetime(2026, 12, 10, 18, tzinfo=UTC)
    # Sat 12 Dec 12:00: weekdays only, so Friday's evening slot
    assert w.last_due(datetime(2026, 12, 12, 12, tzinfo=UTC), days, hours, 0) == datetime(2026, 12, 11, 18, tzinfo=UTC)


def test_early_run_on_time_then_evening_run_does_the_rest():
    early = {'event': 'schedule', 'status': 'completed', 'conclusion': 'success', 'createdAt': '2026-12-10T10:40:00Z'}
    # the 18:07 run: the early run was before the evening slot, so it works again (the day's later filings)
    assert w.decide([early], datetime(2026, 12, 10, 18, tzinfo=UTC)) == 'start'


def test_late_early_run_makes_the_late_evening_run_skip():
    # 9-10 Dec 2026: both slots started 12-14 h late. The early slot's run (01:00 next day) did the work after the
    # evening slot, so the evening slot's run (08:00 next day) skips: one run of the night, not two.
    early = {'event': 'schedule', 'status': 'completed', 'conclusion': 'success', 'createdAt': '2026-12-11T01:00:00Z'}
    due = w.last_due(datetime(2026, 12, 11, 8, tzinfo=UTC), *w.WATCHED['r2-storage.yml'][:2], grace_hours=0)
    assert due == datetime(2026, 12, 10, 18, tzinfo=UTC)
    assert w.decide([early], due) == 'ok'
