"""IRCTC, 31 December 2026: a dividend announced days before never showed until its day, because both lists were asked only up to today."""
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
for x in (ROOT, ROOT / 'tests'):
    sys.path.insert(0, str(x)) if str(x) not in sys.path else None
from insiders_clean import archive, bse_events  # noqa: E402

A = 'INE000A01010'


def acts(*days, **more):
    return pd.DataFrame([{'event_id': f'e{i}', 'isin': A, 'purpose': 'dividend', 'ex_date': pd.Timestamp(d), 'kept': True, 'drop_reason': None, **more} for i, d in enumerate(days)])


def test_what_is_ahead_stays_out_of_the_past():
    now, ahead = archive.not_yet(acts('2026-12-30', '2026-12-31', '2027-01-01'), date(2026, 12, 31))
    assert list(now['event_id']) == ['e0', 'e1'] and list(ahead['event_id']) == ['e2']
    assert archive.not_yet(acts('2027-01-01', kept=False), date(2026, 12, 31))[1].empty   # an interest payment is no share action
    assert archive.not_yet(pd.DataFrame(), date(2026, 12, 31))[1].empty


def test_one_action_on_both_exchanges_shows_once():
    n = acts('2027-01-01')
    b = acts('2027-01-01', '2027-01-05')
    assert len(bse_events.coming(n, b)) == 2
    assert len(bse_events.coming(pd.DataFrame(), b)) == 2 and len(bse_events.coming(n, pd.DataFrame())) == 1


def test_both_lists_are_asked_sixty_days_ahead(monkeypatch):
    from collectors.bse import events
    from collectors.nse_events import parsers, run_daily
    from test_bse import EventsBSE, js
    seen = {}
    listed = [{'symbol': 'AAA', 'series': 'EQ', 'isin': A, 'subject': 'Dividend - Rs 6 Per Share', 'exDate': d, 'recDate': d, 'faceVal': '10', 'comp': 'A Limited'} for d in ('01-Oct-2026', '20-Oct-2026')]
    monkeypatch.setattr(run_daily, 'fetch_actions', lambda nse, a, b, *r: seen.update(to=b) or parsers.parse_corporate_actions(listed, keep_all=True))
    kept, real = {}, run_daily.put_parquet
    monkeypatch.setattr(run_daily, 'put_parquet', lambda r2, k, df, *r: kept.update({k: df}) or real(r2, k, df, *r))
    from test_events_keep_all import FakeR2
    run_daily.run(FakeR2(), type('N', (), {'on_response': None, 'calls': 0})(), date(2026, 10, 7), 10, streams=('actions',))
    assert seen['to'] == date(2026, 10, 7) + timedelta(days=60)
    days = lambda t: {str(d)[:10] for d in kept[f'clean/current/{t}.parquet']['ex_date']}  # noqa: E731
    assert days('coming_actions') == {'2026-10-20'} and '2026-10-01' in days('actions') and '2026-10-20' not in days('actions')
    bse = EventsBSE(js('sast_202511.json'), js('actions_20251008_20251015.json'))
    rep = events.run(None, bse, date(2025, 10, 10), ('actions',), days=5, log=lambda *_: None)
    got = rep['streams']['actions']
    assert got['announced_ahead'] > 0 and got['fetched'] > got['announced_ahead']


def test_on_its_day_a_dividend_on_both_exchanges_shows_once():
    day = pd.Timestamp('2026-12-31')
    row = lambda isin, said, at: {'isin': isin, 'purpose': 'dividend', 'ex_date': day, 'subject': said, 'listed_on': at}  # noqa: E731
    main = pd.DataFrame([row('A', 'Interim Dividend - Rs 2 Per Share', 'nse'), row('C', 'Dividend - Rs. - 1.0000', 'bse')])
    bse = pd.DataFrame([row('A', 'Interim Dividend - Rs. - 2.0000', 'bse'), row('B', 'Dividend - Rs. - 5.0000', 'bse')])
    nse = pd.DataFrame([row('C', 'Dividend - Re 1 Per Share', 'nse')])
    x = bse_events.all_ahead(main, nse, bse)
    assert sorted(x['subject']) == ['Dividend - Re 1 Per Share', 'Dividend - Rs. - 5.0000', 'Interim Dividend - Rs 2 Per Share']
    assert len(bse_events.all_ahead(None, None, bse)) == 2 and len(bse_events.all_ahead(main, None, None)) == 2
