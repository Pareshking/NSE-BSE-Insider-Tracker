"""A results filing typed in the wrong unit (insiders_clean/results.wrong_unit). Figures are made up."""
import pandas as pd

from insiders_clean.results import wrong_unit


def filings(*last, n=4):
    base = [{'symbol': 'ALPHA', 'consolidated': 'Consolidated', 'quarter_revenue': 4.0e9 + k * 2e8, 'quarter_profit': 3e8 + k * 1e7,
             'quarter_eps_basic': (3e8 + k * 1e7) / 1e8, 'quarter_tax': 1e8} for k in range(n)]
    return pd.DataFrame(base + [base[0] | r for r in last])


def test_crores_typed_as_lakhs_are_put_right():
    d = wrong_unit(filings({'quarter_revenue': 4.3e7, 'quarter_profit': 3.4e6, 'quarter_eps_basic': 3.4, 'quarter_tax': 1e6}))
    r = d.iloc[-1]
    assert r['quarter_unit_factor'] == 100 and r['quarter_revenue'] == 4.3e9 and r['quarter_profit'] == 3.4e8 and r['quarter_tax'] == 1e8
    assert r['quarter_revenue_typed'] == 4.3e7 and r['quarter_eps_basic'] == 3.4 and d['quarter_unit_factor'].notna().sum() == 1


def test_one_sign_alone_changes_nothing():
    same = lambda d: d['quarter_unit_factor'].isna().all()   # noqa: E731
    assert same(wrong_unit(filings({'quarter_eps_basic': .3})))                                                   # a 1:10 split: revenue as before
    assert same(wrong_unit(filings({'quarter_revenue': 4.3e7})))                                                  # a quarter without sales
    assert same(wrong_unit(filings({'quarter_revenue': 4.3e7, 'quarter_profit': 3.4e6, 'quarter_eps_basic': 3.4}, n=2)))   # too few to compare with
    assert same(wrong_unit(filings({'quarter_revenue': 4.3e7, 'quarter_profit': 2e6, 'quarter_eps_basic': 3.4})))  # not a power of ten
