"""A result that contradicts itself ranks nowhere (whole-site audit, 27 Dec 2026)."""
import pandas as pd

from insiders_clean.results import hold_doubtful, same_result_twice


def rows(*r):
    base = {'quarter_revenue': 4.2e9, 'quarter_total_income': 4.3e9, 'quarter_profit': 1.4e8, 'quarter_profit_owners': None,
            'quarter_eps_basic': 0.8, 'quarter_profit_before_tax': 1.7e8}
    return pd.DataFrame([base | x for x in r])


def test_a_profit_with_a_loss_per_share_is_held_back_and_kept_as_filed():
    d = hold_doubtful(rows({}, {'quarter_eps_basic': -0.8}))
    assert d['quarter_profit'].isna().tolist() == [False, True]
    assert d['quarter_profit_filed'].tolist() == [1.4e8, 1.4e8]
    assert 'opposite signs' in d.at[1, 'figures_doubt'] and pd.isna(d.at[0, 'figures_doubt'])


def test_the_owners_share_is_what_earnings_per_share_follow():
    d = hold_doubtful(rows({'quarter_profit': 1.0e10, 'quarter_total_income': 9e10, 'quarter_profit_owners': -2.3e9, 'quarter_eps_basic': -3.45}))
    assert d.at[0, 'quarter_profit'] == 1.0e10


def test_a_tax_typed_in_another_unit():
    d = hold_doubtful(rows({'quarter_profit': 7.9e9, 'quarter_profit_before_tax': 1.68e8}, {'quarter_profit': 7.9e9, 'quarter_profit_before_tax': 8.1e9}))
    assert d['quarter_profit'].isna().tolist() == [True, False]     # the second is a real one-off gain


def test_one_result_under_two_symbols_counts_once():
    r = {'isin': 'INE289A01011', 'period_end': '2026-06-30', 'consolidated': 'Consolidated', 'superseded': False}
    d = pd.DataFrame([r | {'event_id': 'nse:result:187298'}, r | {'event_id': 'nse:result:187303'}, r | {'event_id': 'nse:result:9', 'consolidated': 'Standalone'},
                      r | {'event_id': 'nse:result:187304'}]).assign(quarter_revenue=[1., 1., 1., 5.], quarter_profit=1.)
    assert same_result_twice(d)['superseded'].tolist() == [True, False, False, False]
