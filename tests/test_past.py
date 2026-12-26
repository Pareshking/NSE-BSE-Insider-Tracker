"""The ten-year history on company pages (insiders_clean/past.py, screens/company_past.py)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from test_track import _filing, market, panel

from insiders_clean import past

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))


def test_only_trades_before_the_live_tables_and_what_the_share_did_after():
    close, _ = panel(400)
    close.index = pd.bdate_range('2024-10-01', periods=400)
    d, late = close.index, pd.Timestamp('2025-10-20')
    t = pd.DataFrame([dict(_filing('Owner', 'promoter', 'BUY', 3e6, d[100])), dict(_filing('Owner', 'promoter', 'BUY', 1e6, d[101])),
                      dict(_filing('Owner', 'promoter', 'BUY', 9e6, late)), dict(_filing('Dir', 'director', 'SELL', 4e6, d[120]))])
    deals = pd.DataFrame({'isin': ['A', 'A'], 'day': [d[90], late], 'client': 'c', 'name': 'Some Fund', 'type': 'mutual_fund', 'value': [-5e6, 5e6]})
    pan = market(close)
    m = past.moves(t, deals, pan)
    assert list(zip(m['day'], m['who'], m['side'], m['kind'])) == [
        (d[90], 'Some Fund', 'SELL', 'deal'), (d[100], 'Owner', 'BUY', 'insider'), (d[120], 'Dir', 'SELL', 'insider')]     # under 25 lakh and live out
    b = m[m['side'] == 'BUY'].iloc[0]
    assert abs(b['after_6M'] - (close['A'].iloc[101 + 126] / close['A'].iloc[101] - 1) * 100) < 1e-3 and np.isfinite(b['peer_12M'])
    y = past.years(t).set_index(['year', 'owner'])
    assert y.at[(2025, True), 'bought'] == 4e6 and y.at[(2025, False), 'sold'] == 4e6      # every trade, not only the large
    p = past.prices(pan)
    a = p[p['line'] == 'A']
    assert len(a) == close.index.to_period('M').nunique() and a['close'].iloc[-1] == close['A'].iloc[-1]


def test_the_stored_line_follows_a_split_made_since():
    from screens import company_past as cp
    old = pd.DataFrame({'date': pd.to_datetime(['2026-10-30', '2026-11-30']), 'close': [980.0, 1000.0]})
    live = (pd.to_datetime(['2026-11-27', '2026-11-30', '2026-12-01']).to_numpy(), np.array([99.0, 100.0, 101.0]))
    assert abs(cp.on_todays_basis(old, live) - 0.1) < 1e-9
    assert cp.on_todays_basis(old, None) == 1.0 and cp.on_todays_basis(old.iloc[:0], live) == 1.0


def test_past_buys_are_counted_once_a_run_and_few_say_nothing():
    from screens import company_past as cp
    m = pd.DataFrame({'day': pd.to_datetime(['2020-01-01', '2020-01-10', '2020-03-01']), 'kind': 'insider', 'side': 'BUY', 'peer_6M': [10.0, 99.0, -4.0]})
    s = cp.after_buys(m)
    assert '2 past buys' in s and '+3.0%' in s and 'ahead 1 of 2' in s and 'too few' in s
    y = pd.DataFrame({'year': [2020, 2022], 'bought': [5e7, 0], 'sold': [0, 2e7]})
    assert [(b['label'], b['value']) for b in cp.yearly(y, None)] == [('2020', 5e7), ('2021', 0.0), ('2022', -2e7)]


def test_jumps_are_taken_out_of_the_line_and_nothing_else():
    import pandas as pd
    from research_test import without_jumps
    px = pd.DataFrame({'isin': ['A'] * 4 + ['B'] * 2, 'adj': [100.0, 200.0, 210.0, 105.0, 50.0, 55.0]})
    jump = pd.Series([None, 1.0, None, -0.5, None, None], dtype=float)
    got = without_jumps(px, jump)['adj'].round(6).tolist()
    assert got == [100.0, 100.0, 105.0, 105.0, 50.0, 55.0]
