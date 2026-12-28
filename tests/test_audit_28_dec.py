"""The faults the whole-site check of 28 December 2026 found: each one's case, smallest form."""
import json

import pandas as pd

from collectors.nse_events import run_daily
from insiders_clean import day_range, issues, mf_holdings as mh, ownership, results, universe
from insiders_clean.insider import _pair_pledge_wrong_quantity

OLD, NEW = 'INE205A01025', 'INE1CDF01017'


def _sc(rows):
    d = pd.DataFrame(rows, columns=['amc', 'month', 'isin', 'shares'])
    return d.assign(scheme_key='s', scheme='s', name=d['isin'], value_lakh=d['shares'] * 2.0, passive=False,
                    shares_gross=d['shares'], hedged=0.0, hedged_arb=0.0)


def _h(sc):
    x = mh.house_from_schemes(sc)
    v = sc.groupby(['amc', 'month', 'isin'])['value_lakh'].sum().reindex(pd.MultiIndex.from_frame(x[['amc', 'month', 'isin']])).to_numpy()
    return x.assign(value_lakh=v, schemes=1, active_schemes=1, kind='mf', shares_gross=x['shares'], active_gross=x['active_shares'], hedged=0.0, hedged_arb=0.0)


def test_a_house_that_lists_the_demerged_share_late_neither_sold_nor_bought():
    rows = []
    for m in ('2026-03', '2026-04', '2026-05', '2026-06'):
        rows += [(a, m, OLD, 100.0) for a in ('early', 'late', 'never')]
        rows += [('early', m, NEW, 100.0)] if m >= '2026-04' else []
        rows += [('late', m, NEW, 130.0)] if m == '2026-06' else []
    sc = _sc(rows)
    sw = {'2026-04': pd.DataFrame([{'month': '2026-04', 'old': OLD, 'new': NEW, 'ratio': 1.0, 'kind': 'demerger', 'houses': 6, 'agree': 6}])}
    h, s, done = mh.carry_demerged(_h(sc), sc, {}, sw)
    assert [(d['amc'], d['month']) for d in done] == [('late', '2026-04'), ('late', '2026-05')]
    got = h[h['amc'].eq('late') & h['isin'].eq(NEW)].set_index('month')
    assert got['shares'].to_dict() == {'2026-04': 100, '2026-05': 100, '2026-06': 130} and got.at['2026-04', 'carried'] == 100
    assert got.at['2026-04', 'value_lakh'] == 200 and len(s) == len(sc) + 2
    for prev, cur, want in (('2026-03', '2026-04', 0), ('2026-04', '2026-05', 0), ('2026-05', '2026-06', 30)):
        c = mh.changes(h[h['month'].eq(cur)], h[h['month'].eq(prev)], swaps=sw.get(cur))
        assert c.set_index(['amc', 'isin']).at[('late', NEW), 'change'] == want


def test_only_quarter_end_filings_measure_the_funds_and_one_line_is_one_company():
    a, b, c = 'INE572A01010', 'INE572A01028', 'INE572A01036'
    h = pd.DataFrame([{'amc': 'x', 'month': '2026-06', 'isin': c, 'shares': 90.0, 'shares_gross': 90.0, 'kind': 'mf'}])
    sh = pd.DataFrame([{'isin': a, 'quarter_end': '2026-06-30', 'mf_shares': 100, 'total_shares': 1000},
                       {'isin': a, 'quarter_end': '2026-06-12', 'mf_shares': 10, 'total_shares': 1000}])
    r = mh.unread_by_stock(None, sh, holdings=h).iloc[0]
    assert r['filed'] == 100 and r['ours'] == 90 and r['flag'] == ''
    assert mh._company_key(pd.Series([a, b, None]), {}).tolist()[:2] == ['INE572A01'] * 2


def test_partly_paid_shares_are_not_a_company():
    u = universe.table(pd.DataFrame({'isin': ['INE0LXG01040', 'IN90LXG01014', 'IN9155A01020'], 'display_name': ['Ola', 'Ola PP', 'TATA DVR'],
                                     'bse_code': ['544225', '890221', '570001'], 'market_cap': [3e11, 8e10, 5e11]}))
    assert u['in_universe'].tolist() == [True, False, True] and u['why'].iloc[1] == universe.PARTLY_PAID


def test_a_results_file_that_failed_is_asked_for_again(monkeypatch):
    base = {'symbol': 'LT', 'broadcast_at': '2025-07-04', 'xbrl_url': 'http://x/a.xml', 'xbrl_json': None}
    known = pd.DataFrame([{**base, 'event_id': 'e1', 'xbrl_status': 'failed: ParseError'}, {**base, 'event_id': 'e2', 'xbrl_status': 'no_file'},
                          {**base, 'event_id': 'e3', 'xbrl_status': 'ok', 'xbrl_json': '{}'}])
    monkeypatch.setattr(results, 'parse_xbrl', lambda text: {'read': text})

    class NSE:
        def xbrl(self, url):
            return 'text'
    got = run_daily.fetch_results_xbrl(NSE(), None, known.iloc[:0], known, {'notes': []})
    assert got['event_id'].tolist() == ['e1'] and got['xbrl_status'].iloc[0] == 'ok' and json.loads(got['xbrl_json'].iloc[0])


def test_no_revenue_in_the_quarter_beside_a_year_with_some_is_a_blank():
    d = results.hold_doubtful(pd.DataFrame({'quarter_revenue': [0.0, 0.0, 5e8], 'ytd_revenue': [4e9, 0.0, 4e9], 'quarter_profit': [1.0, 1.0, 1.0]}))
    assert pd.isna(d['quarter_revenue'].iloc[0]) and d['quarter_revenue'].iloc[1:].tolist() == [0.0, 5e8] and d['quarter_revenue_filed'].iloc[0] == 0
    assert 'nil' in d['figures_doubt'].iloc[0] and d['figures_doubt'].iloc[1:].isna().all()


def test_a_lock_in_line_typed_twice_counts_once(monkeypatch):
    lines = [{'PeriodOfLockInShares': p, 'NumberOfLockInShares': n} for p, n in (('6 months', '204705'), ('6 MONTHS', '204705'), ('18 months', '0'))]
    monkeypatch.setattr(issues, 'groups_of', lambda f, k: lines)
    ls = pd.DataFrame([{'stage': 'listing', 'app_id': '1', 'isin': 'I', 'symbol': 'NIBE', 'company': 'Nibe', 'shares_allotted': 204705}])
    got = issues.lock_in_lines(ls, {})
    assert got['shares'].dropna().tolist() == [204705] and len(got) == 2
    ls['shares_allotted'] = 409410       # both add up to the allotment: two lines
    assert issues.lock_in_lines(ls, {})['shares'].dropna().tolist() == [204705, 204705]


def test_a_promoter_share_left_over_from_the_filing_before():
    d = pd.DataFrame({'symbol': ['R', 'R', 'N', 'N'], 'quarter_end': ['2026-06-30', '2026-09-30'] * 2, 'promoter_holding_pct': [58.47, 58.47, 55.0, 48.31],
                      'public_holding_pct': [41.53, 41.53, 45.0, 51.69], 'promoter_shares': [5847, 5719, 550, 530], 'total_shares': [10000, 10000, 1000, 1000]})
    assert ownership.fresh_promoter_pct(d, 'symbol') == 1
    assert d['promoter_holding_pct'].tolist() == [58.47, 57.19, 55.0, 48.31] and d['public_holding_pct'].iloc[1] == 42.81


def test_a_pledge_copied_with_another_number_of_shares_is_one_pledge():
    row = {'isin': 'INE854B01010', 'person_id': 'p', 'kind': 'pledge_create', 'value': 4.0e8, 'holding_before': 9e6, 'holding_after': 9e6,
           'trade_date_from': '2026-01-02', 'trade_date_to': '2026-01-02'}
    nse, bse = pd.DataFrame([{**row, 'quantity': 6.9e6}], index=[0]), pd.DataFrame([{**row, 'quantity': 41786820.0}], index=[1])
    assert _pair_pledge_wrong_quantity(nse, bse) == [(0, 1)]
    assert _pair_pledge_wrong_quantity(nse, bse.assign(holding_before=8e6)) == [] and _pair_pledge_wrong_quantity(nse, bse.assign(kind='market')) == []


def test_a_wild_price_over_a_ten_year_span_is_caught():
    r = pd.DataFrame({'isin': 'INE987B01026', 'date': pd.to_datetime(['2026-10-12', '2026-10-13']), 'low': [850.0, 860.0], 'high': [880.0, 890.0]})
    d = pd.DataFrame({'isin': 'INE987B01026', 'trade_date_from': '2016-10-12', 'trade_date_to': '2026-10-13', 'price': [32.0, 600.0, 875.0], 'price_check': 'span_too_long'})
    assert day_range.long_spans(d, r).tolist() == ['far_below', 'span_too_long', 'span_too_long']


# ---- what the independent audit of the same day found in the fixes themselves

def test_a_filing_nobody_could_read_does_not_replace_one_that_was_read():
    base = {'symbol': 'LT', 'period_end': '2025-03-31', 'consolidated': 'Consolidated'}
    d = results.mark_superseded(pd.DataFrame([
        base | {'event_id': 'a', 'broadcast_at': '2025-05-09T18:00:00+05:30', 'quarter_revenue': 7.4e11},
        base | {'event_id': 'b', 'broadcast_at': '2025-07-03T18:00:00+05:30', 'quarter_revenue': None},
        base | {'symbol': 'X', 'event_id': 'c', 'broadcast_at': '2025-05-09T18:00:00+05:30', 'quarter_revenue': None},
        base | {'symbol': 'X', 'event_id': 'd', 'broadcast_at': '2025-07-03T18:00:00+05:30', 'quarter_revenue': None},
        base | {'symbol': 'Y', 'event_id': 'e', 'broadcast_at': '2025-05-09T18:00:00+05:30', 'quarter_revenue': 1.0},
        base | {'symbol': 'Y', 'event_id': 'f', 'broadcast_at': '2025-07-03T18:00:00+05:30', 'quarter_revenue': 2.0}]))
    assert d['superseded'].tolist() == [False, True, True, False, True, False]
    assert d['revision_unread'].tolist() == [True, False, False, False, False, False]


def test_a_quarter_without_sales_but_with_expenses_is_a_real_nil():
    d = results.hold_doubtful(pd.DataFrame({'quarter_revenue': [0.0, 0.0], 'ytd_revenue': 5e9, 'quarter_total_income': [2e7, 0.0], 'quarter_total_expenses': [3e8, 0.0]}))
    assert d['quarter_revenue'].isna().tolist() == [False, True]


def test_a_house_that_sold_the_demerged_share_is_not_given_it_back():
    rows = [('x', '2026-03', OLD, 100.0), ('y', '2026-03', OLD, 100.0), ('y', '2026-04', NEW, 100.0), ('x', '2026-06', NEW, 10.0), ('y', '2026-05', NEW, 100.0), ('y', '2026-06', NEW, 100.0)]
    sw = {'2026-04': pd.DataFrame([{'month': '2026-04', 'old': OLD, 'new': NEW, 'ratio': 1.0, 'kind': 'demerger', 'houses': 6, 'agree': 6}])}
    sc = _sc(rows)
    assert mh.carry_demerged(_h(sc), sc, {}, sw)[2] == []


def test_a_long_purchase_is_judged_by_its_whole_span():
    r = pd.DataFrame({'isin': 'I', 'date': pd.to_datetime(['2026-01-12', '2026-10-12']), 'low': [28.0, 105.0], 'high': [32.0, 130.0]})
    d = pd.DataFrame({'isin': 'I', 'trade_date_from': '2026-01-10', 'trade_date_to': '2026-10-13', 'price': [30.0, 5.0], 'price_check': 'span_too_long'})
    assert day_range.long_spans(d, r).tolist() == ['span_too_long', 'far_below']


def test_one_filing_under_an_old_and_a_new_symbol_counts_once():
    # nse_symbol is the company's symbol today on both rows; only `symbol`, the filing's own, differs (live table, 28 Dec 2026)
    from insiders_clean.insider import renamed_twice
    base = {'exchange': 'nse', 'isin': 'I', 'person_id': 'p', 'side': 'SELL', 'kind': 'off_market', 'value': 5.0, 'trade_date_from': '2026-06-29', 'trade_date_to': '2026-06-29', 'holding_after': 0.0, 'nse_symbol': 'NEW'}
    d = pd.DataFrame([base | {'app_id': '1513', 'symbol': 'OLD', 'quantity': 10.0}, base | {'app_id': '1513', 'symbol': 'NEW', 'quantity': 10.0},
                      base | {'app_id': '1513', 'symbol': 'NEW', 'quantity': 10.0}, base | {'app_id': '1200', 'symbol': 'NEW', 'quantity': 7.0},
                      base | {'app_id': '9', 'symbol': 'Z', 'quantity': 7.0, 'isin': 'J'}])
    assert renamed_twice(d) == {0: 1}


def test_nothing_is_carried_into_a_month_the_house_has_no_file_for():
    """28 Dec 2026: four demerged shares carried into Edelweiss' missing May read as Rs 66,902 Cr sold, and bought back in June."""
    rows = [(a, m, OLD, 100.0) for a in ('x', 'y') for m in ('2026-03', '2026-04', '2026-05', '2026-06') if (a, m) != ('x', '2026-05')]
    rows += [('y', m, NEW, 100.0) for m in ('2026-04', '2026-05', '2026-06')] + [('x', '2026-06', NEW, 100.0)]
    sw = {'2026-04': pd.DataFrame([{'month': '2026-04', 'old': OLD, 'new': NEW, 'ratio': 1.0, 'kind': 'demerger', 'houses': 6, 'agree': 6}])}
    sc = _sc(rows)
    h, s, done = mh.carry_demerged(_h(sc), sc, {}, sw)
    assert [(d['amc'], d['month']) for d in done] == [('x', '2026-04')] and not (h['amc'].eq('x') & h['month'].eq('2026-05')).any()
