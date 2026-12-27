"""One shareholding filing out of line with the filings on both sides of it is held, not read as a sale (28 Dec 2026)."""
import pandas as pd

from insiders_clean.ownership import hold_passing_jumps

Q = ['2025-12-31', '2026-02-21', '2026-03-31', '2026-06-30']


def table(pct, shares):
    return pd.DataFrame({'symbol': 'A', 'quarter_end': Q[:len(pct)], 'promoter_holding_pct': pct, 'mf_pct': 1.0, 'total_shares': shares, 'categories_check': 'match'})


def test_a_slip_in_one_filing_is_held_with_what_was_filed():
    d, n = hold_passing_jumps(table([37.5, 94.2, 37.5, 37.5], [65e6, 21e6, 65e6, 65e6]), 'symbol')
    assert n == 1 and d['promoter_holding_pct'].isna().tolist() == [False, True, False, False]
    assert d.loc[1, 'promoter_holding_pct_filed'] == 94.2 and d.loc[1, 'total_shares_filed'] == 21e6
    assert d.loc[1, 'categories_check'] == 'doubt' and isinstance(d.loc[1, 'figures_doubt'], str) and pd.isna(d.loc[0, 'figures_doubt'])


def test_a_real_sale_and_the_latest_filing_are_kept():
    assert hold_passing_jumps(table([60.0, 30.0, 30.0, 29.0], [1e6] * 4), 'symbol')[1] == 0      # sold, and stayed sold
    assert hold_passing_jumps(table([60.0, 60.0, 60.0, 20.0], [1e6] * 4), 'symbol')[1] == 0      # the latest: nothing after it
    assert hold_passing_jumps(table([60.0, 60.0, 60.0, 60.0], [1e6, 1e6, 5e6, 5e6]), 'symbol')[1] == 0    # a split or bonus
    a = pd.concat([table([60.0], [1e6]), table([10.0], [9e6]).assign(symbol='B'), table([60.0], [1e6]).assign(symbol='C')], ignore_index=True)
    assert hold_passing_jumps(a, 'symbol')[1] == 0                                              # other companies are not neighbours
