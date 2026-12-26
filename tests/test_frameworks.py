"""docs/FRAMEWORKS.md on cases small enough to work out by hand."""
from types import SimpleNamespace

import numpy as np
import pandas as pd

from insiders_clean import frameworks as fw
from insiders_clean import portfolio_test as pt

D = pd.Timestamp


def ev(*rows):
    return pd.DataFrame(rows, columns=['isin', 'day', 'value']).assign(day=lambda d: pd.to_datetime(d['day']))


def test_routine_needs_the_same_month_in_each_of_three_years():
    past = ev(('A', '2020-03-02', 1), ('A', '2021-03-09', 1), ('A', '2022-03-20', 1), ('B', '2021-03-09', 1), ('B', '2022-03-20', 1))
    assert fw.routine(past, ev(('A', '2023-03-01', 1), ('A', '2023-04-01', 1), ('B', '2023-03-01', 1))).tolist() == [True, False, False]


def test_follows_looks_back_only():
    a = ev(('A', '2022-06-30', 1), ('A', '2022-03-01', 1), ('B', '2022-06-30', 1))
    assert fw.follows(a, ev(('A', '2022-05-01', 1)))['day'].tolist() == [D('2022-06-30')]
    assert len(fw.follows(a, ev(('A', '2022-03-31', 1)))) == 0      # 91 days


def test_two_different_funds_within_30_days():
    d = pd.DataFrame([('A', '2022-01-03', 'f1', 'fpi', 5e6), ('A', '2022-01-10', 'f1', 'fpi', 5e6), ('A', '2022-01-20', 'f2', 'mutual_fund', 5e6),
                      ('A', '2022-06-20', 'f1', 'fpi', 5e6), ('A', '2022-01-21', 'x', 'individual', 9e9)], columns=['isin', 'day', 'client', 'type', 'value'])
    assert fw.two_funds(d.assign(day=pd.to_datetime(d['day'])))['day'].tolist() == [D('2022-01-20')]


def test_market_cap_of_the_day_is_carried_across_a_split():
    days = pd.bdate_range('2020-01-01', periods=130)
    raw = np.r_[np.full(60, 100.0), np.full(70, 50.0)]          # 1:2 split: the adjusted price is 50 throughout
    panel = SimpleNamespace(sessions=days, lines=pd.Index(['A', 'B']), raw=pd.DataFrame({'A': raw, 'B': raw}), close=np.full((130, 2), 50.0))
    units = fw.shares_in_issue(['A', 'A'], [days[5], days[100]], [10, 20], [10.0, 10.0], panel)
    cap = fw.caps(units, panel)
    assert np.allclose(cap[:, 0], 100 * 100.0) and np.isnan(cap[:, 1]).all()


def test_a_fall_from_the_peak_sells_at_the_next_close():
    close = np.array([[100.0, 100, 200, 160, 149, 140, 140, 140, 140, 140]]).T
    e = pd.DataFrame({'p': [1], 'c': [0], 'signal': ['x'], 'size': [0]})
    r = pt.simulate(e, close, pd.bdate_range('2020-01-01', periods=10), 0, slots=1, hold=99, cost=0.0, stop=0.25)
    assert r['held'].tolist() == [0, 1, 1, 1, 1, 0, 0, 0, 0, 0] and round(r['trades']['ret'][0], 6) == 0.4
