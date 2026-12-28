"""The company page's facts on owners that no insider filing and no quarter-end filing shows (data panel, 28 Dec 2026)."""
import pandas as pd
from insiders_clean import owners_now as o
from insiders_clean import plain_words as w
from insiders_clean import week

REF = pd.Timestamp('2026-12-28')


def deal(isin, client, side, pct, value, date='2026-11-23', prom=True, **k):
    return {'isin': isin, 'client_name': client, 'client_id': client, 'side': side, 'pct_of_mcap': pct, 'value': value, 'date': date, 'client_is_promoter': prom, 'is_primary': True, 'client_is_market_maker': False, **k}


def test_an_owners_block_sale_is_said_and_a_family_transfer_is_not():
    d = pd.DataFrame([deal('A', 'Apl Infra', 'SELL', 9.99, 5.825e10), deal('A', 'A Fund', 'BUY', 9.99, 5.825e10, prom=False),
                      deal('B', 'Reliance One', 'SELL', 5.0, 1e9), deal('B', 'Reliance Two', 'BUY', 5.0, 1e9), deal('C', 'Old', 'SELL', 2.0, 1e9, date='2025-01-01')])
    s = o.sales(d, None, REF)
    assert set(s) == {'A'} and round(s['A']['pct'], 2) == 9.99
    t = w.say({'owner_sold': s['A']})
    assert t.startswith('An owner sold ₹5,825 Cr of shares, 10% of the company, in large deals') and 'No owner' not in t
    assert dict(w.bad({'owner_sold': s['A']}))['Owner sold']


def test_a_sale_the_owner_also_filed_is_not_told_twice():
    d = pd.DataFrame([deal('A', 'x', 'SELL', 2.0, 1e9)])
    t = pd.DataFrame([{'isin': 'A', 'person_id': 'x', 'side': 'SELL', 'trade_date_from': '2026-11-20', 'trade_date_to': '2026-11-24'}])
    assert o.sales(d, t, REF) == {}


def test_the_depository_speaks_only_where_the_other_two_are_silent():
    dep = pd.DataFrame([{'isin': i, 'is_promoter': True, 'side': 'SELL', 'route': r, 'trade_date': '2026-12-02', 'pct_of_company': 2.0} for i, r in (('A', 'market'), ('B', 'market'), ('C', 'off_market'))])
    assert set(o.depository_sales(dep, None, pd.DataFrame([deal('B', 'x', 'SELL', 2.0, 1e9)]), REF)) == {'A'}
    assert w.owner_said({'owner_sold': o.depository_sales(dep, None, None, REF)['A']}) == 'An owner sold 2.0% of the company on the market in 12 months, last on 2 Dec.'


def ev(isin, kind, day, n, pub='2026-12-15', what='Pledge', who='p'):
    return {'isin': isin, 'promoter_id': who, 'event_type': kind, 'event_from': day, 'shares': n, 'broadcast_date': pub, 'encumbrance_type': what, 'lender': 'L'}


HOLD = {i: {'quarter_end': '2026-09-30', 'total_shares': 1000, 'promoter_holding_pct': 50.0, 'promoter_pledge_pct': p} for i, p in (('NEW', 0.0), ('OUT', 100.0), ('SOLD', 100.0), ('OLD', 10.0), ('OTH', 0.0))}


def test_pledges_and_releases_after_the_quarter_end_are_counted():
    e = pd.DataFrame([ev('NEW', 'Creation', '2026-11-18', 500), ev('NEW', 'Creation', '2026-11-18', 500, '2026-12-20'),   # filed twice
                      ev('OUT', 'Release', '2026-12-08', 500), ev('OLD', 'Creation', '2026-09-20', 200), ev('OTH', 'Release', '2026-12-01', 100, what='Non disposal undertaking'),
                      ev('SOLD', 'Release', '2026-12-09', 300), ev('SOLD', 'Creation', '2026-12-10', 100)])
    n = o.pledges(HOLD, e, REF, {'SOLD': [(pd.Timestamp('2026-12-10'), 20.0)]})
    assert set(n) == {'NEW', 'OUT', 'SOLD'}
    assert n['NEW']['pledge'] == 100 and n['NEW']['company'] == 50 and n['OUT']['pledge'] == 0
    assert n['SOLD']['pledge'] == 100 and n['SOLD']['company'] == 30   # all of what they still hold


def test_one_pledge_filed_for_two_lenders_or_by_three_owners_is_one():
    e = pd.DataFrame([{**ev('NEW', 'Creation', '2026-11-03', 140), 'lender': x, 'encumbered_shares': 0} for x in 'ab']
                     + [{**ev('OLD', 'Creation', '2026-12-11', 60, who=x), 'encumbered_shares': 50, 'listed_on': 'bse'} for x in 'abc'])
    n = o.pledges(HOLD, e, REF)
    assert round(n['NEW']['company'], 6) == 14 and round(n['OLD']['company'], 6) == 11


def test_more_than_they_hold_means_a_release_we_lack():
    h = {'T': {**HOLD['NEW'], 'promoter_pledge_pct': 80.0}}
    e = pd.DataFrame([{**ev('T', 'Creation', '2026-11-12', 120), 'encumbered_shares': 280, 'post_event_holding_pct': 40.0}])
    assert o.pledges(h, e, REF)['T']['pledge'] == 80      # Indo Tech Transformers: freed and pledged again, 57.93% before and after


def test_what_only_bse_calls_a_pledge_is_not_proven_one():
    e = pd.DataFrame([{**ev(i, 'Creation', '2026-10-21', 400), 'listed_on': 'bse'} for i in ('NEW', 'OTH')])
    h = {**HOLD, 'OTH': {**HOLD['OTH'], 'promoter_encumbered_pct': 99.0}}
    n = o.pledges(h, e, REF)
    assert set(n) == {'NEW'} and not n['NEW']['sure']
    dep = pd.DataFrame([{'isin': 'NEW', 'route': 'pledge', 'trade_date': '2026-10-22'}])
    assert o.pledges(h, e, REF, depository=dep)['NEW']['sure']


def test_the_page_says_a_changed_pledge_and_a_tied_up_holding():
    b = dict(w.bad({'pledge': 100.0, 'pledged_company': 74.6, 'pledge_was': 0.0, 'pledge_day': pd.Timestamp('2026-12-15')}))
    assert 'It was 0% at the last quarter end; the change was filed on 15 Dec.' in b['Pledged']
    f = {'pledge': 0.0, 'tied': 99.0}
    assert 'Warnings' not in dict(w.good(f)) and dict(w.bad(f))['Tied up'].startswith('99% of the owners’ shares')
    assert 'Warnings' in dict(w.good({'pledge': 0.0}))


def test_shares_bought_and_pledged_at_once():
    e = pd.DataFrame([ev('V', 'Creation', '2026-12-14', 400000), ev('V', 'Creation', '2026-12-15', 200000)])
    b = pd.DataFrame({'isin': 'V', 'quantity': [400000, 200000, 500000], 'trade_date_to': ['2026-12-14', '2026-12-15', '2026-12-21']})
    assert o.pledged_buys(e, b) == {'V': 600000}
    assert 'pledged to a lender' in dict(w.bad({'pledged_buy': 600000.0}))['Bought, then pledged']


def test_a_smaller_loss_is_not_a_fall_in_profit():
    said = lambda **k: week.judge({'sales_yoy': -9.0, 'mcap': 1e10, **k})['weak']  # noqa: E731
    assert 'sales fell and it makes a loss' in said(loss=True, profit_yoy=None)
    assert 'sales and profit both fell on a year ago' in said(profit_yoy=-20.0)


def test_the_site_loads_the_columns_the_pages_ask_for():
    """The owners' share of profit was asked for with .get() and never loaded, so the correction of 28 Dec changed nothing on the site."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))
    from data import store
    assert 'quarter_profit_owners' in store.ONLY['results'] and 'event_from' in store.ONLY['encumbrances']
    assert {'isin', 'is_promoter', 'side', 'route', 'trade_date', 'pct_of_company'} <= set(store.ONLY['depository_trades'])
