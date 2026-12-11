"""Start a nightly run GitHub dropped (owner, 17 Nov 2026: "Yes I want" a safety net), and the guard that keeps a
late scheduled run from repeating one that already did the night's work.

On 16 Nov 2026 GitHub started neither R2 Storage Write (18:00 UTC) nor its 23:00 backup, so the clean step did not run
and the site stayed on 13 Nov data until it was started by hand. GitHub's scheduler only got worse from there: from 1
Nov to 8 Dec 2026 the repo's scheduled runs started a median 4-6 hours late (p90 about 10, worst 22), and half of this
watchdog's own slots never started at all, so the site's data landed 10-23 hours after it was due in the first week
of December. A safety net on the same scheduler fails with it, so the watchdog also runs as the last job of the other
nightly workflows and when one finishes (`workflow_run`, which fires only sometimes here), whichever comes first.

For each nightly workflow it finds the last time the workflow was due, allowing `GRACE_HOURS` for GitHub's late
starts, and:

  ok       a full run that started after that time did the work (succeeded, not just skipped by its guard): done;
  busy     a run is queued or running: wait for it (GitHub keeps one waiting run per group, a second would replace it);
  start    neither: start it (workflow_dispatch, default inputs) and say so in the job summary;
  gave-up  `MAX_STARTS` full runs since it was due all failed: stop asking the exchanges (a crash that repeats is not
           GitHub's dropped schedule; restarting it every hour would only hammer NSE and BSE). Each failed run is
           already red and emailed; the watchdog only warns, so an hourly check does not send an email an hour.

A run that failed only at its last step, the alarm that some data was not written (scripts/nightly_alarm.py), counts as
done: it fetched what it could, and starting it again would ask the exchanges for the same thing.

A run that succeeded only because its guard job skipped the work (every other job skipped) does NOT count: before 8 Dec
2026 such a run was green in seconds and the watchdog took it for the night's work.

A full run is a scheduled one, or a manual one of the whole workflow, told by the run name (`run-name` in the
workflow): a backfill of one dataset or a date range is not the nightly.

    python scripts/nightly_watchdog.py                    # the watchdog; needs GH_TOKEN and GITHUB_REPOSITORY (gh CLI)
    python scripts/nightly_watchdog.py --guard r2-storage.yml
        # inside a scheduled run: writes run=true/false to $GITHUB_OUTPUT. false when a full run already did the work
        # since the last slot, or another run of the workflow is queued or running. Any error: run=true (fail open).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

GRACE_HOURS = 4
# 3-4 Dec 2026: NSE Insider failed five full runs in a row (two of them started here); the sixth wrote the night. Four
# failures since the slot is where a restart stops looking like GitHub's dropped schedule; the schedule still fires.
MAX_STARTS = 4
# Jobs that do no work of their own: the guard, and the watchdog run as a workflow's last job.
NOT_WORK_JOBS = ('guard', 'watchdog')
# workflow file -> (weekdays due, Monday 0; slot hours UTC; run name of a full manual run)
# 11 Dec 2026 (owner): an early slot each day besides the evening one. On 9 and 10 Dec GitHub started every scheduled
# run 12-14 hours late, so the evening slot landed the next midday IST; an early slot that is as late lands by about
# 06:00-07:00 IST. When GitHub is on time the early run takes the day so far and the evening run the rest: every
# collector re-reads a window of days (90 for insider, bulk and block; 10 for prices and BSE; 3 for announcements),
# so nothing taken early is left short. Each slot is its own due time: the evening run does the work again after an
# early run of the same day, and a late run of either slot skips when a run since the latest slot did the work.
WATCHED = {
    'r2-storage.yml': ((0, 1, 2, 3, 4), (10, 18), 'R2 Storage Write (NSE + BSE)'),
    'nse-events.yml': ((0, 1, 2, 3, 4, 5), (10, 16), 'NSE Corporate Events (all)'),
    'announcement-collect.yml': ((0, 1, 2, 3, 4, 5, 6), (11, 17), 'Announcement collection (nightly)'),
}


def last_due(now: datetime, weekdays, hours, grace_hours: int = GRACE_HOURS) -> datetime:
    """The latest due time, of any of the slot `hours` (one int or several), at least `grace_hours` before now."""
    limit = now - timedelta(hours=grace_hours)
    due = []
    for hour in ((hours,) if isinstance(hours, int) else hours):
        d = limit.replace(hour=hour, minute=0, second=0, microsecond=0)
        if d > limit:
            d -= timedelta(days=1)
        while d.weekday() not in weekdays:
            d -= timedelta(days=1)
        due.append(d)
    return max(due)


def _created(r: dict) -> datetime:
    return datetime.fromisoformat(str(r.get('createdAt', '')).replace('Z', '+00:00'))


def _full(run: dict, full_name: str | None) -> bool:
    if run.get('event') == 'schedule':
        return True
    return full_name is None or run.get('displayTitle') == full_name


ALARM_STEP = 'Alarm: data not written'


def _done(r: dict) -> bool:
    if r.get('conclusion') == 'success':
        # `worked` is False when every job but the guard was skipped; unknown (None) counts as worked.
        return r.get('worked') is not False
    failed = r.get('failed_steps')
    return r.get('conclusion') == 'failure' and bool(failed) and set(failed) <= {ALARM_STEP}


def _failed(r: dict) -> bool:
    return r.get('status') == 'completed' and r.get('conclusion') in ('failure', 'timed_out', 'startup_failure')


def decide(runs: list[dict], due: datetime, full_name: str | None = None, self_id: int | None = None) -> str:
    """'ok', 'busy', 'start' or 'gave-up' for runs as `gh run list --json
    databaseId,event,status,conclusion,createdAt,displayTitle` gives (with `failed_steps`, the names of a failed run's
    failed steps, and `worked`, whether a successful run did more than its guard, where known). `self_id`: the run
    asking (the guard), which is running and is not a reason to wait."""
    if any(r.get('status') != 'completed' and (self_id is None or r.get('databaseId') != self_id) for r in runs):
        return 'busy'
    since = [r for r in runs if _created(r) >= due and _full(r, full_name)]
    if any(_done(r) for r in since):
        return 'ok'
    if sum(1 for r in since if _failed(r) and not _done(r)) >= MAX_STARTS:
        return 'gave-up'
    return 'start'


def gh(*args: str) -> str:
    return subprocess.run(['gh', *args], check=True, capture_output=True, text=True).stdout


def runs_since(repo: str, wf: str, due: datetime) -> list[dict]:
    """The workflow's recent runs, with `failed_steps` and `worked` filled in for completed runs since `due`."""
    runs = json.loads(gh('run', 'list', '-R', repo, '--workflow', wf, '--limit', '30',
                         '--json', 'databaseId,event,status,conclusion,createdAt,displayTitle'))
    for r in runs:
        if r.get('status') != 'completed' or _created(r) < due or r.get('conclusion') not in ('success', 'failure'):
            continue
        jobs = json.loads(gh('run', 'view', str(r['databaseId']), '-R', repo, '--json', 'jobs')).get('jobs', [])
        r['failed_steps'] = [st.get('name') for j in jobs for st in j.get('steps', []) if st.get('conclusion') == 'failure']
        work = [j for j in jobs if j.get('name') not in NOT_WORK_JOBS]
        r['worked'] = any(j.get('conclusion') not in ('skipped', None, '') for j in work) if work else None
    return runs


PRECOMPUTE = 'precompute-slim.yml'
PRECOMPUTE_TRIES = 2


def precompute_state(nightly: list[dict], pre: list[dict]) -> str:
    """'ok', 'busy', 'start' or 'gave-up' for Precompute slim assets, which the nightly only dispatches at its end
    (it can be replaced in the shared concurrency group, or never dispatched when the nightly times out). It is owed
    when the newest nightly that did the work started after the newest Precompute that succeeded; after
    `PRECOMPUTE_TRIES` failures since that nightly it is left for a person (the watchdog also runs when Precompute
    finishes, so without a limit a failing Precompute would restart itself in a loop)."""
    if any(r.get('status') != 'completed' for r in pre):
        return 'busy'
    worked = [_created(r) for r in nightly if r.get('status') == 'completed' and _done(r)]
    if not worked:
        return 'ok'
    newest = max(worked)
    if any(r.get('conclusion') == 'success' and _created(r) >= newest for r in pre):
        return 'ok'
    if sum(1 for r in pre if _failed(r) and _created(r) >= newest) >= PRECOMPUTE_TRIES:
        return 'gave-up'
    return 'start'


def guard(wf: str) -> int:
    """For a scheduled run: write run=false when the night's work is done or under way, else run=true."""
    out = os.environ.get('GITHUB_OUTPUT')
    run = 'true'
    try:
        days, hours, full_name = WATCHED[wf]
        due = last_due(datetime.now(timezone.utc), days, hours, grace_hours=0)
        self_id = int(os.environ.get('GITHUB_RUN_ID') or 0) or None
        state = decide(runs_since(os.environ['GITHUB_REPOSITORY'], wf, due), due, full_name, self_id)
        run = 'false' if state in ('ok', 'busy') else 'true'
        print(f'{wf}: last slot {due:%a %d %b %H:%M} UTC -> {state}: '
              + ('this run skips (the work is done or under way)' if run == 'false' else 'this run does the work'))
    except Exception as e:  # noqa: BLE001 - a guard that cannot look must not stop the night's run
        print(f'guard could not decide ({e!r}): this run does the work')
    if out:
        with open(out, 'a') as fh:
            fh.write(f'run={run}\n')
    return 0


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == '--guard':
        return guard(sys.argv[2])
    now = datetime.now(timezone.utc)
    repo = os.environ['GITHUB_REPOSITORY']
    lines = []
    for wf, (days, hours, full_name) in WATCHED.items():
        due = last_due(now, days, hours)
        state = decide(runs_since(repo, wf, due), due, full_name)
        if state == 'start':
            gh('workflow', 'run', wf, '-R', repo)
        if state == 'gave-up':
            print(f'::warning title=Nightly not restarted::{wf}: {MAX_STARTS} full runs failed since {due:%d %b %H:%M} UTC')
        lines.append(f'- {wf}: due {due:%a %d %b %H:%M} UTC -> {state}'
                     + (' (started: no full run did the work since it was due, none waiting)' if state == 'start' else '')
                     + (f' ({MAX_STARTS} full runs failed since it was due: not restarted, look at the logs)'
                        if state == 'gave-up' else ''))
        if wf == 'r2-storage.yml' and state in ('ok', 'gave-up'):
            pre = json.loads(gh('run', 'list', '-R', repo, '--workflow', PRECOMPUTE, '--limit', '20',
                                '--json', 'databaseId,status,conclusion,createdAt'))
            nightly = runs_since(repo, wf, due)
            p_state = precompute_state([r for r in nightly if _created(r) >= due], pre)
            if p_state == 'start':
                gh('workflow', 'run', PRECOMPUTE, '-R', repo)
            lines.append(f'- {PRECOMPUTE}: after the nightly -> {p_state}'
                         + (' (started: no Precompute succeeded since the last nightly)' if p_state == 'start' else ''))
    print('\n'.join(lines))
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a') as fh:
            fh.write('## Nightly watchdog\n\n' + '\n'.join(lines) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
