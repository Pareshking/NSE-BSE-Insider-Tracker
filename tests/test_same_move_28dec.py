"""One move counted once: the last copies across the exchanges, re-filed stakes and rows where nothing moved (28 Dec 2026)."""
import pandas as pd

from collectors.nse_events.parsers import drop_sast_refilings
from insiders_clean.insider import _pair_same_move
from insiders_clean.sast import hold_back


def _row(**k):
    return {'isin': 'INE1', 'person_id': 'a-b', 'side': 'SELL', 'quantity': 222766.0, 'trade_date_from': '2025-12-03',
            'trade_date_to': '2025-12-03', 'kind': 'market', 'price': 30.5, **k}


def test_one_odd_sale_on_both_exchanges_is_one():
    n = pd.DataFrame([_row(), _row(quantity=1000.0)])
    b = pd.DataFrame([_row(kind='other', price=28.15), _row(quantity=1000.0, kind='other')], index=[10, 11])
    assert _pair_same_move(n, b) == [(0, 10)]                                    # a round number may be two trades
    assert _pair_same_move(n, b.assign(price=20.0)) == []                        # another price: another trade
    assert _pair_same_move(n, pd.concat([b, b.set_axis([20, 21])])) == []        # two candidates: not guessed
    assert _pair_same_move(n, b.assign(trade_date_to='2025-12-04')) == []


def _stake(**k):
    return {'symbol': 'X', 'acquirer_id': 'a', 'acquirer_name': 'A', 'action_type': 'Acquisition', 'trade_date_from': '2026-03-28',
            'trade_date_to': '2026-03-30', 'shares_traded': 1032591.0, 'shares_acquired': 1032591.0, 'shares_sold': None, 'pct_acquired': 31.3,
            'pct_sold': None, 'percent_equity_traded': 31.3, 'shares_after': 1446703.0, 'post_stake_pct': 43.84, 'mode': 'Off Market',
            'broadcast_ts': '31 Mar 2026', **k}


def test_a_stake_filed_again_with_another_start_day_is_one():
    d, n = drop_sast_refilings(pd.DataFrame([_stake(), _stake(trade_date_from='2026-03-30', broadcast_ts='14 Apr 2026')]))
    assert n == 1 and d['broadcast_ts'].tolist() == ['14 Apr 2026']


def test_nothing_moved_is_held_back():
    d, n = hold_back(pd.DataFrame([_stake(), _stake(shares_acquired=0.0, pct_acquired=0.0), _stake(shares_acquired=None, pct_acquired=None),
                                   _stake(shares_acquired=None)]))
    assert d['held_back_reason'].fillna('').tolist() == ['', 'no_shares_moved', 'no_shares_moved', '']
