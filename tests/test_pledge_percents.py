"""A pledge filing whose % of the company contradicts its own share count (28 Dec 2026)."""
import pandas as pd

from insiders_clean.sast import pledge_percents


def _e(**k):
    return {'isin': 'INE1', 'event_from': '2025-12-02', 'broadcast_date': '2025-12-19', 'shares': 64646464.0, 'pct_of_company': 40.62,
            'encumbered_shares': 32323232.0, 'encumbered_pct': 60.93, 'pre_event_holding': None, 'pre_event_holding_pct': None,
            'post_event_holding': 96969696.0, 'post_event_holding_pct': 0.0, **k}


HELD = pd.DataFrame({'isin': 'INE1', 'quarter_end': ['2025-09-30', '2025-12-31'], 'total_shares': [53050000.0, 159150000.0]})   # a 2:1 bonus between


def test_a_percent_that_contradicts_the_shares_is_worked_out():
    got, n = pledge_percents(pd.DataFrame([_e()]), HELD, None)
    r = got.iloc[0]
    assert n == 1 and r['pct_from_shares'] == 'post_event_holding_pct' and round(r['post_event_holding_pct'], 2) == 60.93
    assert r['pct_of_company'] == 40.62
    assert r['encumbered_pct'] == 60.93     # right on the shares in issue before the bonus: left as filed


def test_no_share_count_or_an_impossible_one_is_left_as_filed():
    assert pledge_percents(pd.DataFrame([_e(isin='INE2')]), HELD)[1] == 0
    assert pledge_percents(pd.DataFrame([_e()]), None)[1] == 0
    assert pledge_percents(pd.DataFrame([_e(post_event_holding=9e9)]), HELD)[1] == 0
