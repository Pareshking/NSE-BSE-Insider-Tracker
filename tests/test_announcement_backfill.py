"""Historical announcement AI backfill: bounded selection and source-linked persistent memory."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

import announcement_backfill as backfill
import announcement_reader as ar
from test_archive_and_writer import FakeR2


def _candidate(eid, day, isin='INE000A01001', status=None):
    return {
        'event_id': eid, 'exchange': 'NSE', 'market': 'equities', 'isin': isin,
        'symbol': 'ACME', 'company': 'Acme Ltd', 'subject': 'Outcome of Board Meeting',
        'detail': 'Board approved a project', 'group': 'to_sort',
        'file_url': f'https://example.test/{eid}.pdf', 'file_type': 'pdf',
        'broadcast_at': f'{day}T10:00:00+05:30', 'broadcast_date': day,
        'market_cap': 50_000_000_000, 'status': status, 'tries': 0,
    }


def test_unified_history_completion_does_not_depend_on_nightly_collector(monkeypatch):
    today = date(2026, 10, 15)
    r2 = FakeR2()
    state = {'collection_next_date': (today - timedelta(days=1)).isoformat()}
    monkeypatch.setattr(backfill, 'historical_day_collected', lambda *_: True)
    monkeypatch.setattr(backfill, 'recent_history_coverage_verified',
                        lambda *_: pytest.fail('unified pipeline must not depend on a separate nightly workflow'))
    assert backfill.pipeline_history_collected(r2, today, state, []) is True
    assert state['collection_complete'] is True
    assert state['collection_cutoff'] == '2026-10-14'


def test_continuous_worker_uses_only_checkpointed_completed_months():
    r2 = FakeR2()
    today = datetime.now(backfill.IST).date()
    current_month = today.strftime('%Y-%m')
    r2.objects.update({
        'archive/announcement_backfill/collection/2026-01.json': json.dumps(
            {'from': '2026-01-01', 'to': '2026-01-31', 'status': 'collection_verified'}).encode(),
        'archive/announcement_backfill/collection/2026-02.json': json.dumps(
            {'from': '2026-02-01', 'to': '2026-02-28', 'status': 'collection_verified'}).encode(),
        'archive/announcement_backfill/collection/2026-03.json': json.dumps(
            {'from': '2026-03-01', 'to': '2026-03-31', 'status': 'collection_commands_succeeded'}).encode(),
        f'archive/announcement_backfill/collection/{current_month}.json': json.dumps(
            {'from': f'{current_month}-01', 'to': today.isoformat(), 'status': 'collection_verified'}).encode(),
        'archive/announcement_backfill/collection/not-a-month.json': b'{}',
    })
    months = backfill.completed_collection_months(r2, date(2026, 1, 1), today)
    assert months == [m for m in ('2026-01', '2026-02') if m != current_month]


def test_choose_accepts_explicit_inclusive_history_range_and_excludes_outside_dates():
    candidates = pd.DataFrame([
        _candidate('old', '2025-12-31'),
        _candidate('start', '2026-01-01', 'INE000A01002'),
        _candidate('inside', '2026-05-12', 'INE000A01003'),
        _candidate('end', '2026-10-14', 'INE000A01004'),
        _candidate('future', '2026-10-15', 'INE000A01005'),
    ])
    selected, _, counts = ar.choose(candidates, None, date(2026, 10, 14),
                                    date_from=date(2026, 1, 1), date_to=date(2026, 10, 14))
    assert set(selected['event_id']) == {'start', 'inside', 'end'}
    assert counts['candidates'] == 3


def test_verified_event_only_persists_checked_claims_with_filing_provenance():
    row = _candidate('nse:1', '2026-02-01')
    row.update({
        'status': 'read', 'category': 'acquisition', 'read_at': '2026-02-01T12:00:00Z',
        'headline': json.dumps({'text': 'Acme buys 51% of Beta', 'quote': 'acquires 51%', 'shown': True}),
        'points': json.dumps([
            {'text': '51% stake acquired', 'quote': 'acquires 51%', 'shown': True},
            {'text': 'Unsupported claim', 'quote': 'not found', 'shown': False},
        ]),
        'fields': json.dumps([{'name': 'stake', 'value': '51%', 'quote': 'acquires 51%', 'shown': True}]),
        'metrics': json.dumps([{'label': 'stake', 'value': '51', 'quote': 'acquires 51%', 'shown': True}]),
    })
    event = backfill.verified_event(row)
    assert event['event_id'] == 'nse:1'
    assert event['source_url'] == row['file_url']
    assert len(event['points']) == 1 and event['points'][0]['shown']
    assert event['fields'][0]['quote'] == 'acquires 51%'
    assert backfill.verified_event({**row, 'status': 'failed'}) is None


def test_upsert_company_memory_is_idempotent_and_keeps_source_linked_events():
    r2 = FakeR2()
    row = _candidate('nse:1', '2026-02-01')
    row.update({
        'status': 'read', 'category': 'rights', 'read_at': '2026-02-01T12:00:00Z',
        'headline': json.dumps({'text': 'Acme sets rights issue', 'quote': 'rights issue', 'shown': True}),
        'points': json.dumps([]), 'fields': json.dumps([]), 'metrics': json.dumps([]),
    })
    assert backfill.upsert_company_memories(r2, [row]) == 1
    assert backfill.upsert_company_memories(r2, [row]) == 1
    stored = json.loads(r2.objects['archive/company_memory/INE000A01001.json'])
    assert stored['event_count'] == 1
    assert stored['events'][0]['event_id'] == 'nse:1'
    assert stored['events'][0]['source_url'] == row['file_url']


def test_memory_context_only_includes_earlier_events_and_prompt_carries_provenance(monkeypatch):
    r2 = FakeR2()
    import clean_writer
    clean_writer.put(r2, 'archive/company_memory/INE000A01001.json', json.dumps({
        'schema_version': 1, 'isin': 'INE000A01001', 'events': [
            {'date': '2026-01-05', 'event_id': 'nse:past', 'headline': {'text': 'Acme approved a plant'},
             'points': [], 'source_url': 'https://example.test/past.pdf'},
            {'date': '2026-03-05', 'event_id': 'nse:future', 'headline': {'text': 'Future event'},
             'points': [], 'source_url': 'https://example.test/future.pdf'},
        ]}).encode(), 'application/json')
    frame = ar.with_company_memory(r2, pd.DataFrame([_candidate('nse:new', '2026-02-01')]))
    assert 'nse:past' in frame.iloc[0]['_company_memory']
    assert 'nse:future' not in frame.iloc[0]['_company_memory']
    prompt = ar.card_prompt(frame.iloc[0].to_dict(), 'The board approved a project.')
    assert 'Earlier verified company history' in prompt
    assert 'https://example.test/past.pdf' in prompt



def test_historical_day_checkpoint_requires_verified_both_exchange_scope():
    r2 = FakeR2()
    day = date(2026, 1, 2)
    key = f'{backfill.COLLECTION_DAY_PREFIX}{day.isoformat()}.json'
    r2.objects[key] = json.dumps({
        'date': day.isoformat(), 'from': day.isoformat(), 'to': day.isoformat(),
        'status': 'collection_commands_succeeded',
    }).encode()
    assert not backfill.historical_day_collected(r2, day)

    # Legacy NSE-only markers must not skip collection: they lack BSE history.
    r2.objects[key] = json.dumps({
        'date': day.isoformat(), 'from': day.isoformat(), 'to': day.isoformat(),
        'status': 'collection_verified', 'scope': ['NSE'],
        'verification': {'bse_skipped': True},
    }).encode()
    assert not backfill.historical_day_collected(r2, day)

    r2.objects[key] = json.dumps({
        'date': day.isoformat(), 'from': day.isoformat(), 'to': day.isoformat(),
        'status': 'collection_verified', 'scope': ['NSE', 'BSE'],
        'verification': {'exchanges_verified': ['NSE', 'BSE'], 'reports_checked': True, 'bse_skipped': False},
    }).encode()
    assert backfill.historical_day_collected(r2, day)


def test_ai_day_checkpoint_requires_verified_collection_and_terminal_status():
    r2 = FakeR2()
    day = date(2026, 1, 2)
    day_text = day.isoformat()
    import clean_writer

    clean_writer.put(r2, f'{backfill.COLLECTION_DAY_PREFIX}{day_text}.json', json.dumps({
        'date': day_text, 'from': day_text, 'to': day_text,
        'status': 'collection_verified', 'scope': ['NSE'],
        'verification': {'bse_skipped': True},
    }).encode(), 'application/json')
    clean_writer.put(r2, f'{backfill.AI_DAY_PREFIX}{day_text}.json', json.dumps({
        'date': day_text, 'from': day_text, 'to': day_text,
        'status': 'running', 'remaining': 0, 'scope': ['NSE'],
    }).encode(), 'application/json')
    assert not backfill.historical_day_ai_complete(r2, day)

    clean_writer.put(r2, f'{backfill.COLLECTION_DAY_PREFIX}{day_text}.json', json.dumps({
        'date': day_text, 'from': day_text, 'to': day_text,
        'status': 'collection_verified', 'scope': ['NSE', 'BSE'],
        'verification': {'exchanges_verified': ['NSE', 'BSE'], 'reports_checked': True, 'bse_skipped': False},
    }).encode(), 'application/json')
    clean_writer.put(r2, f'{backfill.AI_DAY_PREFIX}{day_text}.json', json.dumps({
        'date': day_text, 'from': day_text, 'to': day_text,
        'status': 'complete', 'remaining': 0, 'scope': ['NSE', 'BSE'],
    }).encode(), 'application/json')
    assert backfill.historical_day_ai_complete(r2, day)


def test_next_unfinished_history_day_ignores_legacy_state_list_without_ai_checkpoint():
    r2 = FakeR2()
    start, cutoff = date(2026, 1, 1), date(2026, 1, 3)
    state = {'completed_history_dates': ['2026-01-01', '2026-01-02']}
    assert backfill.next_unfinished_history_day(r2, start, cutoff, state) == start


def test_next_unfinished_history_day_skips_only_verified_two_exchange_complete_days():
    r2 = FakeR2()
    import clean_writer
    for day in (date(2026, 1, 1), date(2026, 1, 2)):
        text_day = day.isoformat()
        clean_writer.put(r2, f'{backfill.COLLECTION_DAY_PREFIX}{text_day}.json', json.dumps({
            'date': text_day, 'from': text_day, 'to': text_day,
            'status': 'collection_verified', 'scope': ['NSE', 'BSE'],
            'verification': {'exchanges_verified': ['NSE', 'BSE'], 'reports_checked': True, 'bse_skipped': False},
        }).encode(), 'application/json')
        clean_writer.put(r2, f'{backfill.AI_DAY_PREFIX}{text_day}.json', json.dumps({
            'date': text_day, 'from': text_day, 'to': text_day,
            'status': 'complete', 'remaining': 0, 'scope': ['NSE', 'BSE'],
        }).encode(), 'application/json')
    assert backfill.next_unfinished_history_day(
        r2, date(2026, 1, 1), date(2026, 1, 3), {'next_history_date': '2026-01-01'}
    ) == date(2026, 1, 3)

def test_next_unfinished_history_day_reopens_legacy_nse_only_completion():
    r2 = FakeR2()
    import clean_writer
    for day in (date(2026, 1, 1), date(2026, 1, 2)):
        text_day = day.isoformat()
        clean_writer.put(r2, f'{backfill.COLLECTION_DAY_PREFIX}{text_day}.json', json.dumps({
            'date': text_day, 'from': text_day, 'to': text_day,
            'status': 'collection_verified', 'scope': ['NSE'],
            'verification': {'bse_skipped': True},
        }).encode(), 'application/json')
        clean_writer.put(r2, f'{backfill.AI_DAY_PREFIX}{text_day}.json', json.dumps({
            'date': text_day, 'from': text_day, 'to': text_day,
            'status': 'complete', 'remaining': 0, 'scope': ['NSE'],
        }).encode(), 'application/json')
    assert backfill.next_unfinished_history_day(
        r2, date(2026, 1, 1), date(2026, 1, 3), {'next_history_date': '2026-01-03'}
    ) == date(2026, 1, 1)


def test_targeted_history_filter_only_keeps_target_isins_and_inclusive_dates():
    frame = pd.DataFrame([
        _candidate('target-start', '2026-01-01', 'INE-TARGET'),
        _candidate('other-company', '2026-03-01', 'INE-OTHER'),
        _candidate('target-inside', '2026-05-12', 'INE-TARGET'),
        _candidate('target-end', '2026-10-14', 'INE-TARGET'),
        _candidate('target-before', '2025-12-31', 'INE-TARGET'),
        _candidate('target-after', '2026-10-15', 'INE-TARGET'),
    ])
    selected = backfill.filter_target_company_history(
        frame, {'INE-TARGET'}, date(2026, 1, 1), date(2026, 10, 14))
    assert set(selected['event_id']) == {'target-start', 'target-inside', 'target-end'}
    assert set(selected['isin']) == {'INE-TARGET'}


def test_recent_history_coverage_requires_verified_nse_feeds_and_complete_bse_pages(monkeypatch):
    r2 = FakeR2()
    import clean_writer
    monkeypatch.setattr(clean_writer, 'get', lambda client, key: client.objects.get(key))
    today = date(2026, 1, 5)
    report_day = '2026-01-04'
    window = ['2026-01-02', '2026-01-04']
    r2.objects[f'clean/reports/announcements/{report_day}.json'] = json.dumps({
        'window': window, 'notes': [],
        'calls': [
            {'market': 'equities', 'from': window[0], 'to': window[1]},
            {'market': 'sme', 'from': window[0], 'to': window[1]},
        ],
    }).encode()
    r2.objects[f'clean/reports/announcements_bse/{report_day}.json'] = json.dumps({
        'window': window, 'notes': [],
        'days': [{'day': day, 'bse_count': 10, 'unique': 10, 'short': False}
                 for day in ('2026-01-02', '2026-01-03', '2026-01-04')],
    }).encode()
    assert backfill.recent_history_coverage_verified(r2, today) == (True, '')

    report = json.loads(r2.objects[f'clean/reports/announcements_bse/{report_day}.json'])
    report['days'][1]['short'] = True
    r2.objects[f'clean/reports/announcements_bse/{report_day}.json'] = json.dumps(report).encode()
    verified, reason = backfill.recent_history_coverage_verified(r2, today)
    assert verified is False
    assert 'BSE nightly page coverage incomplete' in reason


def test_unified_pipeline_keeps_company_queue_until_history_is_fully_collected(monkeypatch):
    r2 = FakeR2()
    import clean_writer
    monkeypatch.setattr(clean_writer, 'get', lambda client, key: client.objects.get(key))
    monkeypatch.setattr(clean_writer, 'put', lambda client, key, body, content_type=None:
                        client.objects.__setitem__(key, body if isinstance(body, bytes) else str(body).encode()))
    monkeypatch.setattr(backfill, 'pipeline_history_collected', lambda *args, **kwargs: False)
    monkeypatch.setattr(backfill, 'run_targeted_company_backfill',
                        lambda client, isins, *args, **kwargs:
                        {'companies': len(isins), 'historical_candidates': 0, 'read': 0, 'remaining': 0})
    today = date(2026, 10, 14)
    backfill.unified_company_history_stage(r2, {'INE-TARGET'}, today, None, {}, {}, [])
    state = backfill.read_pipeline_state(r2)
    assert state['target_isins'] == ['INE-TARGET']

    monkeypatch.setattr(backfill, 'pipeline_history_collected', lambda *args, **kwargs: True)
    backfill.unified_company_history_stage(r2, set(), today, None, {}, {}, [])
    state = backfill.read_pipeline_state(r2)
    assert state['target_isins'] == []


def test_memory_context_puts_each_earlier_event_on_its_own_line():
    r2 = FakeR2()
    import clean_writer
    events = [{'date': f'2026-01-0{i}', 'event_id': f'nse:{i}', 'headline': {'text': f'Event {i}'}, 'points': [],
               'source_url': f'https://example.test/{i}.pdf'} for i in (1, 2, 3)]
    clean_writer.put(r2, 'archive/company_memory/INE000A01001.json',
                     json.dumps({'schema_version': 1, 'isin': 'INE000A01001', 'events': events}).encode(),
                     'application/json')
    frame = ar.with_company_memory(r2, pd.DataFrame([_candidate('nse:new', '2026-02-01')]))
    lines = frame.iloc[0]['_company_memory'].split('\n')
    assert len(lines) == 3 and all(line.startswith('- 2026-01-0') for line in lines)
    assert '\\n' not in frame.iloc[0]['_company_memory']


def test_by_date_reading_takes_the_oldest_collected_filings_within_the_daily_cap(monkeypatch):
    today = date(2026, 10, 18)
    r2 = FakeR2()
    state = {'collection_next_date': '2026-01-20', 'target_isins': []}
    saved = {}
    monkeypatch.setattr(backfill, 'read_pipeline_state', lambda _r: dict(saved.get('s', state)))
    monkeypatch.setattr(backfill, 'save_pipeline_state', lambda _r, s: saved.update(s=s))
    monkeypatch.setattr(backfill, 'month_parquet', lambda _r, prefix, month: pd.DataFrame({'x': [1]}) if month == '2026-01' and 'announcements' in prefix else pd.DataFrame())
    cands = pd.DataFrame([_candidate(f'e{d}', f'2026-01-{d:02d}') for d in (3, 9, 5, 25)])
    monkeypatch.setattr(ar, 'candidates', lambda nse, bse, master: cands)
    asked = {}

    def fake_run(to_read, lanes, reads, seconds, max_filings=None, on_row=None, text_cache=None):
        asked.update(ids=list(to_read['event_id']), max=max_filings)
        return [{'event_id': e, 'status': 'read'} for e in to_read['event_id']], []
    monkeypatch.setattr(ar, 'run', fake_run)
    monkeypatch.setattr(ar, 'Saver', lambda *a, **k: type('S', (), {'pending': [], 'flush': lambda self, final=False: None, 'add': None})())
    monkeypatch.setattr(backfill, 'add_memory_context', lambda r2, df: df)
    monkeypatch.setattr(backfill, 'upsert_company_memories', lambda r2, rows: 0)
    monkeypatch.setattr(backfill, '_text_cache', lambda r2: None)

    out = backfill.read_history_by_date(r2, today, None, {}, [], cap=3, batch_size=40, batch_minutes=1)
    assert asked['ids'] == ['e3', 'e5', 'e9']            # oldest first, e25 is past the collected days (pointer 20 Jan)
    assert asked['max'] == 3 and out['taken'] == 3 and out['left_today'] == 0
    assert backfill.read_history_by_date(r2, today, None, {}, [], cap=3, batch_size=40, batch_minutes=1)['by_date'] == 'daily cap reached'
    tomorrow = backfill.history_left_today(saved['s'], today + timedelta(days=1), 3)
    assert tomorrow == 3                                   # the count restarts with the day


def test_history_stops_at_the_hard_stop_and_is_marked_complete(monkeypatch):
    r2 = FakeR2()
    state = {'collection_next_date': '2026-10-19', 'target_isins': []}
    saved = {'s': dict(state)}
    monkeypatch.setattr(backfill, 'read_pipeline_state', lambda _r: dict(saved['s']))
    monkeypatch.setattr(backfill, 'save_pipeline_state', lambda _r, s: saved.update(s=s))
    seen = []
    monkeypatch.setattr(backfill, 'month_parquet', lambda _r, prefix, month: (seen.append(month), pd.DataFrame())[1])
    out = backfill.read_history_by_date(r2, date(2026, 11, 5), None, {}, [], cap=10, batch_size=40, batch_minutes=1)
    assert out['by_date'] == 'done' and out['through'] == '2026-10-18'   # never past 18 Oct, whatever today is
    assert max(seen) == '2026-10' and '2026-11' not in seen
    # before the stop is reached, an empty month is not "done"
    saved['s'] = {'collection_next_date': '2026-10-17', 'target_isins': []}
    assert backfill.read_history_by_date(r2, date(2026, 10, 18), None, {}, [], cap=10, batch_size=40, batch_minutes=1)['by_date'] != 'done'
    # once marked complete, the stage does nothing: live only from then on
    saved['s'] = {'history_complete': '2026-10-19T00:00:00+00:00'}
    assert backfill.unified_company_history_stage(r2, {'INE000A01001'}, date(2026, 11, 5), None, {}, {}, [])['history'] == 'complete'


def test_history_leaves_out_the_catch_all_subjects_only():
    df = pd.DataFrame([
        _candidate('a', '2026-01-05') | {'subject': 'General Updates'},
        _candidate('b', '2026-01-05') | {'subject': 'Outcome of Board Meeting'},
        _candidate('c', '2026-01-05') | {'subject': 'Press Release / Media Release'},
        _candidate('d', '2026-01-05') | {'subject': 'Others'},
        _candidate('e', '2026-01-05') | {'subject': None},
    ])
    out = backfill.worth_reading_in_history(df)
    assert list(out['event_id']) == ['b', 'c', 'e']
    assert backfill.worth_reading_in_history(pd.DataFrame()).empty


def _pipeline_r2(monkeypatch):
    r2 = FakeR2()
    import clean_writer
    monkeypatch.setattr(clean_writer, 'get', lambda client, key: client.objects.get(key))
    monkeypatch.setattr(clean_writer, 'put', lambda client, key, body, content_type=None:
                        client.objects.__setitem__(key, body if isinstance(body, bytes) else str(body).encode()))
    return r2


def test_history_cursor_moves_only_over_dates_announcement_collection_verified(monkeypatch):
    # Owner, 8 Dec 2026: the reader does not collect; it waits at the first date without a verified marker
    r2 = _pipeline_r2(monkeypatch)
    verified = {'2026-01-01'}
    monkeypatch.setattr(backfill, 'historical_day_collected', lambda client, day: day.isoformat() in verified)
    today = date(2026, 1, 4)   # cutoff is 3 Jan
    notes = []
    state = backfill.read_pipeline_state(r2)
    assert backfill.pipeline_history_collected(r2, today, state, notes) is False
    saved = backfill.read_pipeline_state(r2)
    assert saved['collection_next_date'] == '2026-01-02'
    assert 'the reader does not collect' in notes[0]
    verified |= {'2026-01-02', '2026-01-03'}
    assert backfill.pipeline_history_collected(r2, today, backfill.read_pipeline_state(r2), []) is True
    assert backfill.read_pipeline_state(r2)['collection_next_date'] == '2026-01-04'


def test_the_history_stage_never_collects(monkeypatch):
    r2 = _pipeline_r2(monkeypatch)
    import collectors.bse.client as bse_client
    import collectors.nse_events.client as nse_client
    import subprocess

    def forbidden(*args, **kwargs):
        raise AssertionError('the reader must not collect announcements')

    for mod, name in ((nse_client, 'NSEClient'), (bse_client, 'BSEClient'), (subprocess, 'run')):
        monkeypatch.setattr(mod, name, forbidden)
    monkeypatch.setattr(backfill, 'historical_day_collected', lambda client, day: False)
    monkeypatch.setattr(backfill, 'run_targeted_company_backfill',
                        lambda client, isins, *args, **kwargs: {'companies': len(isins), 'read': 0, 'remaining': 1})
    setup = []
    backfill.unified_company_history_stage(r2, {'INE-TARGET'}, date(2026, 10, 14), None, {}, {}, setup)
    assert any('the reader does not collect' in n for n in setup)
    assert not hasattr(backfill, 'collect_historical_day')
