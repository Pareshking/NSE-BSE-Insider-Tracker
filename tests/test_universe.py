"""Study universe (insiders_clean/universe.py): every company since 17 Dec 2026; a floor can be set again."""
import pandas as pd

from insiders_clean import universe

S = pd.DataFrame({'isin': ['A', 'B', 'C', 'A'], 'display_name': ['Big', 'Small', 'Unknown', 'Big'],
                  'market_cap': [250e7, 40e7, None, 250e7]})


def test_no_floor_keeps_every_company():
    assert universe.MIN_MARKET_CAP is None   # owner, 17 Dec 2026: all caps
    u = universe.table(S)
    assert list(u['in_universe']) == [True, True, True] and list(u['why']) == ['', '', '']
    assert u['company'].iloc[0] == 'Big'
    assert universe.report(u) == {'min_market_cap': None, 'isins': 3, 'in_universe': 3, 'under_cutoff': 0, 'no_market_cap': 1}


def test_a_floor_set_again_cuts(monkeypatch):
    monkeypatch.setattr(universe, 'MIN_MARKET_CAP', 100e7)
    u = universe.table(S)
    assert list(u['in_universe']) == [True, False, False] and list(u['why']) == ['', 'under Rs 100 Cr', 'no market cap']
    assert universe.report(u) == {'min_market_cap': 100e7, 'isins': 3, 'in_universe': 1, 'under_cutoff': 1, 'no_market_cap': 1}
