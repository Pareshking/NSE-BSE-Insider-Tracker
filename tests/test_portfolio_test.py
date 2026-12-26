"""The portfolio test (docs/PORTFOLIO_TEST.md) on prices small enough to work out by hand."""
import numpy as np
import pandas as pd

from insiders_clean import longtest as lt
from insiders_clean import portfolio_test as pt

DAYS = pd.bdate_range('2020-01-01', periods=10)


def ev(*rows):
    return pd.DataFrame(rows, columns=['p', 'c', 'signal']).assign(size=0)


def test_buys_a_share_of_the_portfolio_and_sells_after_the_holding_time():
    close = np.full((10, 3), 100.0)
    close[4:, 0] = 150.0
    r = pt.simulate(ev((1, 0, 'cluster')), close, DAYS, 0, slots=2, hold=5, cost=0.0)
    assert r['eq'].round(6).tolist() == [1.0] * 4 + [1.25] * 6 and r['held'].tolist() == [0, 1, 1, 1, 1, 1, 0, 0, 0, 0]
    assert round(r['trades']['ret'][0], 6) == 0.5
    paid = pt.simulate(ev((1, 0, 'cluster')), np.full((10, 3), 100.0), DAYS, 0, slots=2, hold=5, cost=0.01)
    assert round(paid['eq'].iloc[-1], 6) == round(1 - 0.5 + 0.5 * 0.99 * 0.99, 6)


def test_no_slot_no_buy_and_a_company_held_is_not_bought_twice():
    r = pt.simulate(ev((1, 0, 'cluster'), (2, 0, 'cluster'), (2, 1, 'cluster'), (2, 2, 'cluster')), np.full((10, 3), 100.0), DAYS, 0, slots=2, hold=5, cost=0.0)
    assert r['held'].max() == 2 and r['no_slot'] == 1 and len(r['trades']) == 2


def test_waiting_money_can_follow_the_index_and_tax_takes_a_share_of_the_gain():
    r = pt.simulate(ev(), np.full((10, 1), 100.0), DAYS, 0, idle=np.full(10, 1.01))
    assert round(r['eq'].iloc[-1], 6) == round(1.01 ** 9, 6)
    days = pd.bdate_range('2020-03-25', periods=10)
    close = np.full((10, 1), 100.0)
    close[3:, 0] = 200.0
    t = pt.simulate(ev((0, 0, 'cluster')), close, days, 0, slots=1, hold=4, cost=0.0, tax=True)
    assert round(t['eq'].iloc[-1], 6) == round(2.0 - 0.15, 6)


def test_the_history_takes_out_rights_and_large_dividends_but_not_a_guessed_bonus():
    d = pd.bdate_range('2020-01-01', periods=4)
    def line(i, closes, prev=None, full=None, series='EQ'):  # noqa: E306
        return pd.DataFrame({'isin': full or [i + '011'] * 4, 'symbol': i, 'series': series, 'date': d, 'open': closes, 'high': closes, 'low': closes,
                             'close': closes, 'prev_close': prev or [closes[0], *closes[:3]], 'value': 1e6, 'volume': 1e4})
    nse = pd.concat([line('INE000A01', [100.0, 100, 75, 75]), line('INE000B01', [100.0, 100, 80, 80]), line('INE000C01', [10.0, 10, 5.1, 5.1], [10.0, 10, 5, 5.1]),
                     line('INE000D01', [100.0, 100, 100, 100]), line('INE000D01', [115.0, 115, 115, 115], series='IL').assign(value=9e9)])
    acts = pd.DataFrame({'isin': ['INE000A01011', 'INE000B01011'], 'purpose': ['rights', 'dividend'], 'ex_date': d[2], 'ratio': ['1:1', None],
                         'rights_issue_price': [50.0, None], 'dividend_per_share': [None, 20.0], 'subject': ['Rights 1:1', 'Special Dividend']})
    px, f = lt.adjusted(lt.one_series(nse, None), acts)
    adj = px.pivot(index='date', columns='isin', values='adj').round(4)
    assert adj['INE000A01'].tolist() == [75.0] * 4          # (100 + 50) / 200
    assert adj['INE000B01'].tolist() == [80.0] * 4
    assert adj['INE000C01'].tolist() == [10.0, 10.0, 5.1, 5.1]      # base halved, nothing filed, same ISIN: a fall
    assert adj['INE000D01'].tolist() == [100.0] * 4         # the foreign institutions' window is not the price


def test_insiders_selling_ends_a_holding():
    r = pt.simulate(ev((1, 0, 'cluster')), np.full((10, 2), 100.0), DAYS, 0, slots=2, hold=99, cost=0.0, sold={(1, 0), (4, 0), (3, 1)})
    assert r['held'].tolist() == [0, 1, 1, 1, 0, 0, 0, 0, 0, 0]


def test_every_buy_is_spread_equally_at_the_start_of_each_month():
    days = pd.bdate_range('2020-01-30', periods=10)     # 30 Jan, 31 Jan, 3 Feb ...
    close = np.full((10, 2), 100.0)
    close[5:, 0] = 200.0
    r = pt.follow_all(ev((1, 0, 'cluster'), (2, 1, 'cluster')), close, days, 0, hold=20, cost=0.0)
    assert r['held'].tolist() == [0, 0] + [2] * 8 and r['eq'].round(6).tolist() == [1.0] * 5 + [1.5] * 5
    paid = pt.follow_all(ev((1, 0, 'cluster')), np.full((10, 1), 100.0), days, 0, hold=20, cost=0.01)
    assert round(paid['eq'].iloc[-1], 6) == 0.99
