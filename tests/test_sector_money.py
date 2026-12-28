"""Sector money adds up to the Insiders page, and one lender is one line (28 Dec 2026)."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / 'streamlit_app')]


def test_one_lender_written_two_ways_is_one_line():
    from screens import more_pages
    enc = pd.DataFrame({'symbol': ['A', 'B', 'C', 'D'], 'isin': list('abcd'), 'event_type': 'Creation', 'broadcast_date': '2026-12-20',
                        'lender': ['Jio Credit Limited', 'JIO CREDIT LTD.', 'Jio Credit Limited', None]})
    out = more_pages.lenders(SimpleNamespace(encumbrances=enc, ref=pd.Timestamp('2026-12-25')), 30).set_index('lender')
    assert out['companies'].to_dict() == {'Jio Credit Limited': 3, 'not named': 1}


def test_a_share_with_no_sector_keeps_its_money_and_small_trades_count(monkeypatch):
    from screens import dashboard, more_pages
    d = pd.DataFrame({'isin': ['a', 'b'], 'company': ['A', 'B'], 'value': [5e7, 1e5], 'promoter_group': [True, True]})
    monkeypatch.setattr(dashboard, 'sector_map', lambda i, s: ({'a': 'Chemicals'}, 'industry'))
    monkeypatch.setattr(more_pages.store, 'industry_table', lambda: None)
    monkeypatch.setattr(more_pages.ideas, 'decisions', lambda e, r, side, sh, n: d if side == 'BUY' else d.iloc[:0])
    monkeypatch.setattr(more_pages.ideas, '_qualifies', lambda x: x['value'].gt(1e6))
    ctx = SimpleNamespace(ref=pd.Timestamp('2026-12-25'), securities=None, eligible=None, shareholding=None, deals=None)
    f = more_pages.by_sector.__wrapped__ if hasattr(more_pages.by_sector, '__wrapped__') else more_pages.by_sector
    got = f(ctx, 'x', 7, every=True).set_index('sector')['bought'].to_dict()
    assert got == {'Chemicals': 5e7, 'Sector not known': 1e5}
    assert f(ctx, 'x', 7).set_index('sector')['bought'].to_dict() == {'Chemicals': 5e7}
