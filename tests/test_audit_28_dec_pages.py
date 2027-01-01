"""The second round of 28 December 2026: what the page readers found on the live site, each in its smallest form."""
import sys
from pathlib import Path

import pandas as pd

from insiders_clean import industry, plain_words as w, public_holders as ph, results, sast

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))


def test_an_old_form_result_has_its_profit():
    """L&T, March 2025: the whole profit is before the minority's share plus the associates'; the owners' is what is left."""
    row = {'ProfitLossForThePeriod': 54972.6e6, 'ProfitLossForPeriodBeforeMinorityInterest': 61334.4e6, 'ShareOfProfitLossOfAssociates': 223.8e6}
    out = {'quarter_profit': None, 'quarter_profit_owners': None}
    results.old_names(row, out, 'quarter')
    assert round(out['quarter_profit'] / 1e6, 1) == 61558.2 and out['quarter_profit_owners'] == 54972.6e6
    out = {'quarter_profit': None, 'quarter_profit_owners': None}
    results.old_names({'ProfitLossForThePeriod': -5e7}, out, 'quarter')
    assert out == {'quarter_profit': -5e7, 'quarter_profit_owners': None}
    out = {'quarter_profit': None, 'quarter_profit_owners': None}
    results.old_names({'ProfitLossForPeriod': 7e7}, out, 'quarter')
    assert out['quarter_profit'] == 7e7
    out = {'quarter_profit': 1.0, 'quarter_profit_owners': None}
    results.old_names(row, out, 'quarter')
    assert out['quarter_profit'] == 1.0


def _r(**x):
    return {'symbol': 'A', 'period_end': '2025-06-30', 'quarter_total_income': 5.05e10, 'quarter_total_expenses': 6.24e10, 'quarter_exceptional_items': 0.0,
            'quarter_profit_before_tax': -1.197e10, 'quarter_tax': 0.0, 'quarter_profit': -1.197e10, 'quarter_profit_owners': None, 'quarter_eps_basic': -5.04} | x


def test_a_profit_its_own_filing_proves_is_kept():
    swiggy = _r(quarter_eps_basic=5.04, quarter_total_expenses=6.247e10)
    unproved = _r(quarter_eps_basic=5.04, quarter_total_expenses=4.0e10)
    dalmia = _r(quarter_profit=2.39e9, quarter_profit_owners=-2.88e9, quarter_eps_basic=12.6, quarter_profit_before_tax=3.3e9)
    d = results.hold_doubtful(pd.DataFrame([swiggy, unproved, dalmia]))
    assert d['quarter_profit'].notna().tolist() == [True, False, True]
    assert pd.isna(d.at[2, 'quarter_profit_owners']) and 'profit stands' in d.at[0, 'figures_doubt'] and 'profit stands' in d.at[2, 'figures_doubt']


def test_a_gain_above_the_income_stands_when_the_share_count_is_the_usual_one():
    gain = _r(quarter_total_income=1e9, quarter_profit=9e9, quarter_profit_before_tax=1e8, quarter_eps_basic=90.0)
    usual = [_r(period_end=e, quarter_total_income=1e9, quarter_profit=8e7, quarter_profit_before_tax=1e8, quarter_eps_basic=.8) for e in ('2025-09-30', '2025-12-31')]
    assert results.hold_doubtful(pd.DataFrame([gain, *usual]))['quarter_profit'].notna().all()
    assert results.hold_doubtful(pd.DataFrame([gain | {'quarter_eps_basic': .9}, *usual]))['quarter_profit'].isna().tolist() == [True, False, False]


def test_a_fund_house_or_lic_under_another_name_is_not_new():
    def q(end, held):
        return [{'isin': 'I', 'symbol': 'X', 'quarter_end': end, 'holder_key': ph.holder_key(n), 'holder_name': n, 'type': t, 'shares': s, 'pct_of_company': 2.0} for n, t, s in held]
    before = [('LICI New Endowment Plus Balanced Fund', 'insurance', 1000), ('SBI Nifty 50 ETF', 'mf', 1000), ('NPS Trust A/C SBI Pension', 'mf', 300)]
    after = [('Life Insurance Corporation Of India', 'insurance', 900), ('SBI Arbitrage Opportunities Fund', 'mf', 1100), ('NPS Trust A/C UTI Retirement', 'mf', 310)]
    c = ph.changes(pd.DataFrame(q('2026-06-30', before) + q('2026-09-30', after)))
    assert c['change'].value_counts().to_dict() == {'added': 2, 'cut': 1}


def test_shares_passed_to_an_owner():
    row = {'isin': 'I', 'trade_date_to': '2026-11-20', 'is_market': False, 'shares_sold': None, 'shares_acquired': None, 'is_promoter': False}
    d = pd.DataFrame([row | {'shares_sold': 128e5}, row | {'shares_acquired': 128e5, 'is_promoter': True}, row | {'shares_sold': 5e5},
                      row | {'shares_sold': 128e5, 'trade_date_to': '2026-12-20'}, row | {'shares_sold': 128e5, 'is_market': True}])
    assert sast.passed_to_owner(d) == 1 and d['passed_to_owner'].tolist() == [True, False, False, False, False]
    lone = pd.DataFrame([row | {'shares_sold': 128e5}])
    assert sast.passed_to_owner(lone, d) == 1


def test_one_name_for_one_class():
    t = pd.DataFrame({'macro': ['Energy'] * 3, 'sector': ['Oil Gas & Consumable Fuels', 'Oil, Gas & Consumable Fuels', 'Oil, Gas & Consumable Fuels'], 'industry': [None, 'Oil', 'Gas'], 'basic_industry': None})
    assert industry.one_spelling(t) == 1 and t['sector'].nunique() == 1 and t['sector'][0] == 'Oil, Gas & Consumable Fuels'


def test_a_block_sale_is_not_a_purchase(monkeypatch):
    from types import SimpleNamespace
    from screens.plain import company as pc
    base = {'date': pd.Timestamp('2026-10-08'), 'sub': '', 'value': 1e9, 'price': 100.0, 'pct': None, 'qty': None, '_facts': [], '_links': []}
    tl = pd.DataFrame([base | {'what': 'Block deal', 'who': 'GQG Partners to 40 buyers', 'text': 'sold 5 shares at ₹100 · bought by A ₹1'},
                       base | {'what': 'Bulk deal', 'who': 'Some Fund', 'text': 'bought'}, base | {'what': 'Bulk deal', 'who': 'Other Fund', 'text': 'sold'},
                       base | {'what': 'SAST', 'who': 'Axis Trustee', 'sub': "lender's trustee or agent: shares held as security", 'text': 'buy', 'pct': 52.0}])
    monkeypatch.setattr(pc.old, '_timeline', lambda *a: tl)
    names = pc._filings(SimpleNamespace(ref=pd.Timestamp('2026-12-28')), 'X', None, None, None).query('tag != "all"')['name'].tolist()
    assert names[0].endswith('sold to 40 buyers') and 'bought' not in names[0] and names[1].endswith('Buy</i>Some Fund') and names[2].endswith('Sell</i>Other Fund')
    assert 'loan security' in names[3]


def test_a_demerged_company_is_not_compared_with_the_larger_one():
    from screens import facts
    a = pd.DataFrame({'isin': ['V', 'H'], 'purpose': 'demerger', 'ex_date': ['2026-04-30', '2025-12-05']})
    assert facts.split_off(a, 'V', '2026-09-30', -40.0) == pd.Timestamp('2026-04-30')
    assert facts.split_off(a, 'H', '2026-09-30', 4.0) is None and facts.split_off(a, 'V', '2027-06-30', -40.0) is None and facts.split_off(a, 'Z', '2026-09-30', -40.0) is None


def test_four_quarters_or_none():
    from screens import facts
    r = pd.DataFrame({'isin': 'I', 'consolidated': 'Consolidated', 'period_end': ['2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30'], 'quarter_profit': [1., 2., 3., 4.], 'broadcast_at': '2026-10-30T10:00:00+05:30'})
    assert facts.year_profits(r)[0] == {('I', True): 10.0} and facts.year_profits(r.iloc[1:])[0] == {}


def test_words_for_a_loss():
    assert w.business({'sales_yoy': 34.0, 'loss': True}) == 'Sales up 34% on a year ago, and it makes a loss.'


def test_a_house_read_this_month_is_not_called_unread():
    from screens import funds_logic as fl
    cov = pd.DataFrame({'amc': ['navi', 'hdfc'], 'month': ['2026-11', '2026-10']})
    assert 'Navi' not in fl.unread_now(cov) and 'Navi' in fl.unread_now(cov, '2026-10') and 'Navi' in fl.unread_now(None)


def test_the_price_is_set_against_the_owners_share_of_profit():
    p = results.owners_profit(pd.Series([100., 100., 100., -50., 100.]), pd.Series([65., None, -5., -40., 0.]))
    assert p.tolist() == [65., 100., 100., -40., 100.]
