"""Price paid restated for splits and bonuses after the trade (streamlit_app/screens/ctx.py)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))
from screens.ctx import split_since  # noqa: E402


def test_split_since():
    prices = pd.DataFrame({'isin': ['A', 'B', 'C'], 'last_split_date': pd.to_datetime(['2026-06-01', '2026-06-01', None]),
                           'last_split_factor': [0.5, 0.2, None], 'n_splits': [1, 2, 0]})
    trades = pd.DataFrame({'isin': ['A', 'A', 'B', 'B', 'C', 'D', 'A'],
                           'trade_date_to': pd.to_datetime(['2026-05-01', '2026-06-01', '2026-07-01', '2026-05-01',
                                                            '2026-05-01', '2026-05-01', None])})
    f = split_since(trades, prices)
    assert f.iloc[0] == 0.5        # bought before the one split: paid x 0.5
    assert f.iloc[1] == 1.0        # bought on the ex-date: already on the new basis
    assert f.iloc[2] == 1.0        # after the last of two splits
    assert pd.isna(f.iloc[3])      # before the last of two: the earlier factor is unknown
    assert f.iloc[4] == 1.0 and f.iloc[5] == 1.0   # no split, or no price row
    assert pd.isna(f.iloc[6])      # no trade date, and the stock has split


def test_pre_public_move(monkeypatch):
    import numpy as np
    from screens import ctx
    d = pd.to_datetime(['2026-06-01', '2026-06-02', '2026-06-03', '2026-06-04']).to_numpy()
    monkeypatch.setattr(ctx.store, 'price_history', lambda: {'A': (d, np.array([100.0, 104.0, 110.0, 99.0]))})
    t = pd.DataFrame({'isin': ['A', 'A', 'B'], 'trade_date_to': pd.to_datetime(['2026-06-01', '2026-06-04', '2026-06-01']),
                      'broadcast_date': pd.to_datetime(['2026-06-03 18:00', '2026-06-02 10:00', '2026-06-03 10:00'])})
    m = ctx.pre_public_move(t)
    assert abs(m.iloc[0] - 10.0) < 1e-9 and pd.isna(m.iloc[1]) and pd.isna(m.iloc[2])


def test_kapston_decision_is_on_todays_basis_and_since_applies_no_second_factor():
    """Owner, 17 Dec 2026: Kapston's promoter sold before and after the 1:5 split of 10 Dec; the decision averaged
    Rs 277.7 as traded and read '-54.8% since' against Rs 151. With the trades' factors set once on the context the
    average is Rs 125.2 on today's basis, and the move since is measured against it as it stands."""
    from types import SimpleNamespace

    from insiders_clean import ideas
    from screens import moves
    from screens.ctx import with_split_factors
    prices = pd.DataFrame({'isin': ['K'], 'last_split_date': pd.to_datetime(['2026-12-10']), 'last_split_factor': [0.2],
                           'n_splits': [1]})
    rows = [('2026-11-20', 50372, 534.92), ('2026-12-05', 100000, 583.25), ('2026-12-11', 343638, 151.02)]
    elig = pd.DataFrame({'isin': 'K', 'company': 'Kapston', 'nse_symbol': 'KAPSTON', 'person_id': 'sk', 'person_name': 'Srikanth Kodali',
                         'person_role': 'promoter', 'side': 'SELL', 'quantity': [q for _, q, _ in rows],
                         'value': [q * p for _, q, p in rows], 'pct_of_mcap': 0.1,
                         'trade_date_to': pd.to_datetime([d for d, _, _ in rows]), 'trade_date_from': pd.to_datetime([d for d, _, _ in rows]),
                         'seen': pd.to_datetime([d for d, _, _ in rows]), 'is_token': False})
    sh = pd.DataFrame({'isin': ['K'], 'quarter_end': ['2026-09-30'], 'total_shares': [1e7]})
    e2, sh2 = with_split_factors(elig, sh, prices)
    assert list(e2['split_factor']) == [0.2, 0.2, 1.0] and sh2['split_factor'].iloc[0] == 0.2
    assert 'split_factor' not in elig and 'split_factor' not in sh      # the cached tables are not changed
    r = ideas.decisions(e2, pd.Timestamp('2026-12-16'), 'SELL', sh2, 30).iloc[0]
    ctx = SimpleNamespace(prices=prices)
    _, move = moves._paid_now(ctx, 'K', r['avg_price'], r['trade_to'], 151.0, r['price_basis'])
    assert abs(r['avg_price'] - 125.21) < 0.01 and abs(move - (151.0 / r['avg_price'] - 1) * 100) < 1e-9 and move > 0
    # an average as traded, with the split after its last trade, still gets the factor
    _, old = moves._paid_now(ctx, 'K', 583.25, pd.Timestamp('2026-12-05'), 151.0)
    assert abs(old - (151.0 / (583.25 * 0.2) - 1) * 100) < 1e-9
