"""A month read again never loses what is archived, and a re-read corrects the house's rows too (28 Dec 2026)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import mf_portfolios as mp  # noqa: E402
from clean_writer import put_parquet, read_parquet  # noqa: E402
from collectors.mf_portfolios.find import House  # noqa: E402
from insiders_clean import mf_holdings as mh  # noqa: E402
from test_archive_and_writer import FakeR2  # noqa: E402

H = House('x', 'X Mutual Fund', 'https://x.example/')
A, B = 'INE001A01010', 'INE002A01010'
KEY = f'{mp.ARCHIVE}month=2026-04/x.parquet'


def _rows(*r):
    return pd.DataFrame([{'sheet': s, 'scheme': s, 'isin': i, 'name': i, 'quantity': float(q), 'value_lakh': q * 100.0} for s, i, q in r])


def _archived(rows):
    r2 = FakeR2()
    put_parquet(r2, KEY, mh.holdings(rows, 'x', '2026-04').assign(kind='mf'))
    return r2


def _fetch(monkeypatch, r2, rows):
    monkeypatch.setattr(mp, 'collect_house', lambda h, months, b=None: [{'house': 'x', 'month': m, 'found': True, 'rows': rows} for m in months])
    monkeypatch.setattr(mp, 'keep_lines', lambda *a: None)
    return mp.run_house(H, ['2026-04'], r2=r2)[0]


def test_a_shorter_answer_does_not_replace_the_archive(monkeypatch):
    r2 = _archived(_rows(('X Flexi Cap Fund', A, 100), ('X Mid Cap Fund', B, 100)))
    res = _fetch(monkeypatch, r2, _rows(('X Flexi Cap Fund', A, 100)))
    assert 'not replaced' in res['kept_archive'] and len(read_parquet(r2, KEY)) == 2
    assert not [k for k in r2.objects if k.startswith(mp.SCHEME_ARCHIVE)]


def test_a_fuller_answer_does(monkeypatch):
    r2 = _archived(_rows(('X Flexi Cap Fund', A, 100)))
    res = _fetch(monkeypatch, r2, _rows(('X Flexi Cap Fund', A, 100), ('X Mid Cap Fund', B, 100)))
    assert 'kept_archive' not in res and len(read_parquet(r2, KEY)) == 2


def test_a_reread_corrects_what_is_read_from_the_scheme_name(monkeypatch):
    r2 = _archived(_rows(('( Pursuant to Regulation 59A', A, 100)))      # an index fund under the wrong name counted as a manager's choice
    assert read_parquet(r2, KEY)['active_shares'].sum() == 100
    monkeypatch.setattr(mp, 'raw_rows', lambda r2_, h, months: {'2026-04': _rows(('X Nifty 50 Index Fund', A, 100))})
    rep = {'from_raw': [], 'fetched': [], 'not_written': {}}
    mp._backfill_months(r2, H, ['2026-04'], None, False, rep)
    got = read_parquet(r2, KEY)
    assert rep['from_raw'] == ['2026-04'] and got['active_shares'].sum() == 0 and got['shares'].sum() == 100
