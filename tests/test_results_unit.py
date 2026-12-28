"""A results filing typed in the wrong unit (insiders_clean/results.wrong_unit). Figures are made up."""
import pandas as pd

from insiders_clean.results import mark_superseded, wrong_unit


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


def test_a_result_sent_twice_at_one_moment_is_live_once():
    r = {'symbol': 'ALPHA', 'period_end': '2026-09-30', 'consolidated': 'Standalone', 'broadcast_at': '2026-11-15T10:00:00+05:30', 'quarter_revenue': 1.0, 'quarter_profit': None}
    d = mark_superseded(pd.DataFrame([r | {'event_id': 'x:1', 'quarter_profit': 2.0}, r | {'event_id': 'x:2'}, r | {'event_id': 'x:3', 'consolidated': 'Consolidated'},
                                      r | {'event_id': 'x:0', 'broadcast_at': '2026-11-14T10:00:00+05:30', 'quarter_profit': 9.0}]))
    assert d.set_index('event_id')['superseded'].to_dict() == {'x:1': False, 'x:2': True, 'x:3': False, 'x:0': True}


def test_a_time_stamp_with_fractions_of_a_second_is_read_too():
    r = {'symbol': 'ALPHA', 'period_end': '2026-09-30', 'consolidated': 'Standalone', 'quarter_revenue': 1.0}
    d = mark_superseded(pd.DataFrame([r | {'event_id': 'a', 'broadcast_at': '2026-11-15T10:00:00+05:30'}, r | {'event_id': 'b', 'broadcast_at': '2026-11-16T10:00:00.073000+05:30'}]))
    assert d['superseded'].tolist() == [True, False]


def test_the_years_own_sum_puts_a_filing_right_when_its_eps_is_off():
    """Year to September 1,000, quarter 300, year to December 1,300 (crores), December typed 100 times too small with an EPS of its own."""
    import pandas as pd
    def frame(q, y, half=1e10):    # noqa: E306
        rows = [('2025-06-30', 5e9, None, 2.0), ('2025-09-30', 5e9, half, 2.0), ('2025-12-31', q, y, 3.46), ('2026-03-31', 4e9, 1.7e10, 1.5)]
        return pd.DataFrame([{'symbol': 'ABC', 'consolidated': 'Consolidated', 'period_end': e, 'ytd_start': '2025-04-01', 'quarter_revenue': a, 'ytd_revenue': b,
                              'quarter_profit': 1e8, 'ytd_profit': 2e8, 'quarter_eps_basic': p, 'ytd_eps_basic': p} for e, a, b, p in rows])
    d = wrong_unit(frame(3e7, 1.3e8))
    assert d.loc[2, ['quarter_revenue', 'ytd_revenue', 'quarter_unit_factor', 'ytd_unit_factor']].tolist() == [3e9, 1.3e10, 100, 100]
    assert d['quarter_unit_factor'].notna().sum() == 1
    assert wrong_unit(frame(3e9, 1.3e10))['quarter_unit_factor'].isna().all()             # right as filed
    assert wrong_unit(frame(3e7, 1.5e8))['quarter_unit_factor'].isna().all()              # the sum does not say so
    assert wrong_unit(frame(3e9, 1.3e10, half=1e8))['quarter_unit_factor'].isna().loc[2]  # the wrong one is the filing before it
