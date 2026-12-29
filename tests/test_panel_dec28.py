"""The data panel's findings of 28 Dec 2026, each on the figures of its real case (docs/DATA_CHECKLIST.md)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))
from insiders_clean import ideas, insider, market_cap, second_source, slim  # noqa: E402
from insiders_clean.securities import SecurityMaster, bse_list_frame, nse_list_frame  # noqa: E402

T = pd.Timestamp


def line():
    """H: demerged on 7 Sep (0.4), K: split 1:5 on 10 Dec and rights before it, P: nothing."""
    days = pd.to_datetime(['2026-09-04', '2026-09-07', '2026-12-09', '2026-12-10', '2026-12-28'])
    raw = pd.DataFrame({'H': [500, 200, 300, 310, 340.], 'K': [600, 550, 580, 150, 151.], 'P': [10, 11, 12, 13, 14.]}, index=days)
    close = raw.copy()
    close.loc[days[0], 'H'] = 200.
    close.loc[days[0], 'K'] = 600 * .9 * .2
    close.loc[days[1:3], 'K'] = raw.loc[days[1:3], 'K'] * .2
    f = pd.DataFrame({'isin': ['H', 'K', 'K'], 'date': [days[1], days[1], days[3]], 'factor': [.4, .9, .2], 'kind': ['demerger', 'rights', 'split_bonus'],
                      'exchange': 'NSE'})
    meta = pd.DataFrame({'isin': ['H', 'K', 'P'], 'symbol': ['H', 'K', 'P'], 'name': '', 'exchange': ['NSE', 'NSE', 'BSE']})
    return close, raw, f, meta


def test_price_paid_follows_every_step_of_the_line_and_shares_only_splits():
    close, raw, f, meta = line()
    s = slim.price_summary(close, meta, f, None, raw=raw)
    t = pd.DataFrame({'isin': ['H', 'H', 'K', 'K', 'K', 'P', 'H'], 'trade_date_to': [T('2026-09-01'), T('2026-09-07'), T('2026-09-01'), T('2026-10-01'), T('2026-12-10'),
                                                                                   T('2026-09-01'), pd.NaT]})
    assert slim.split_since(t, s).round(6).tolist()[:6] == [.4, 1, .18, .2, 1, 1] and pd.isna(slim.split_since(t, s).iloc[6])
    assert slim.split_since(t, s, of='shares').round(6).tolist()[:6] == [1, 1, .2, .2, 1, 1]


def test_a_buyer_before_a_demerger_is_shown_against_what_is_left_of_the_share():
    """HEG, demerged 7 Sep 2026: the promoters' average read -0.7% against the close, +51.9% is right."""
    close, raw, f, meta = line()
    s = slim.price_summary(close, meta, f, None, raw=raw)
    e = pd.DataFrame({'isin': 'H', 'company': 'HEG', 'nse_symbol': 'H', 'person_id': 'p', 'person_name': 'P', 'person_role': 'promoter', 'side': 'BUY',
                      'quantity': [1000, 1000], 'value': [500000., 300000.], 'pct_of_mcap': .5, 'trade_date_from': [T('2026-09-01'), T('2026-10-01')],
                      'trade_date_to': [T('2026-09-01'), T('2026-10-01')], 'seen': [T('2026-09-02'), T('2026-10-02')], 'is_token': False})
    e, _ = slim.with_split_factors(e, pd.DataFrame(), s)
    r = ideas.decisions(e, T('2026-10-05'), 'BUY', None, 60).iloc[0]
    assert r['shares'] == 2000 and r['value'] == 800000 and r['avg_price'] == pytest.approx((200 + 300) / 2) and r['split_adjusted']


def test_company_size_is_the_masters_and_a_symbol_is_only_read_for_an_nse_line():
    close, raw, f, meta = line()
    mc = pd.DataFrame({'symbol': ['H', 'K', 'P'], 'market_cap': [100., 200., 999.]})
    s = slim.price_summary(close, meta, f, mc, raw=raw, sizes=pd.DataFrame({'isin': ['H'], 'market_cap': [6163.]})).set_index('isin')['market_cap']
    assert s['H'] == 6163 and s['K'] == 200 and pd.isna(s['P'])      # P: BSE only, NSE's P is another company


def test_a_trust_last_traded_at_bse_keeps_its_size():
    """Roadstar InvIT, Rs 4,555 Cr: in no company list, its last trade at BSE; its size was lost on 29 Dec 2026."""
    days = pd.bdate_range('2026-10-01', periods=5)
    close = pd.DataFrame({'INE0JEI23010': 61., 'INE100C01024': 1.5}, index=days)
    meta = pd.DataFrame({'isin': list(close), 'symbol': ['ROADSTAR', 'MAL'], 'name': ['R', 'M'], 'exchange': 'BSE'})
    s = slim.price_summary(close, meta, line()[2].iloc[:0], pd.DataFrame({'symbol': ['ROADSTAR', 'MAL'], 'market_cap': [4555., 86.]})).set_index('isin')['market_cap']
    assert s['INE0JEI23010'] == 4555 and pd.isna(s['INE100C01024'])


def test_share_of_the_company_after_a_split_the_shareholding_does_not_hold_yet():
    """Galaxy Agrico, 20 Nov 2026: 40.15% shown, 4.02% right (1 share made 10 after the September count)."""
    steps = market_cap.split_steps(pd.DataFrame({'isin': ['INE803L01016', 'INE803L01024'], 'purpose': 'split', 'ex_date': '2026-11-10', 'ratio': None,
                                                 'face_value_from': 10., 'face_value_to': 1., 'subject': 'Stock Split From Rs.10/- to Rs.1/-'}))
    assert len(steps) == 1 and steps['times'].iloc[0] == 10
    at = pd.DataFrame({'market_cap_at_trade': [1e9], 'market_cap_date': [pd.NaT], 'market_cap_basis': ['latest'], 'shares_at_trade': [float('nan')]})
    out = market_cap.from_shares(at, pd.Series(['INE803L01024']), pd.Series([T('2026-11-20')]),
                                 pd.DataFrame({'isin': ['INE803L01024'], 'quarter_end': [T('2026-09-30')], 'total_shares': [15.89e6]}),
                                 pd.DataFrame({'isin': ['INE803L01024'], 'date': [T('2026-11-20')], 'close': [2.]}), steps=steps)
    assert market_cap.share_of_company(pd.Series([6.38e6]), pd.Series([6.38e6 * 2]), out).iloc[0] == pytest.approx(4.015, abs=.01)
    # a gift has no price: its shares are confirmed by the holdings
    gift = market_cap.share_of_company(pd.Series([6.38e6]), pd.Series([0.]), out, pd.Series([True])).iloc[0]
    assert gift == pytest.approx(4.015, abs=.01) and market_cap.share_of_company(pd.Series([6.38e6]), pd.Series([0.]), out).iloc[0] == 0


def test_bse_only_size_counts_shares_not_yet_listed():
    listed = [{'symbol': '523120', 'isin': 'INE875S01019', 'company_name': 'Advance', 'market_cap': 304e7, 'source': 'bse_list_securities', 'group': 'B'}]
    m = SecurityMaster(vr_master=None, nse_list=nse_list_frame(), bse_list=bse_list_frame(listed), market_cap_rows=listed)
    assert m.record('INE875S01019')['market_cap'] == 304e7
    m.use_shares(pd.DataFrame({'isin': ['INE875S01019'], 'quarter_end': [T('2026-12-01')], 'total_shares': [1e7]}),
                 pd.DataFrame({'isin': ['INE875S01019'], 'date': [T('2026-12-28')], 'close': [1029.]}))
    assert m.record('INE875S01019')['market_cap'] == 1029e7
    m.use_shares(pd.DataFrame({'isin': ['INE875S01019'], 'quarter_end': [T('2026-12-01')], 'total_shares': [1e7]}),
                 pd.DataFrame({'isin': ['INE875S01019'], 'date': [T('2026-12-28')], 'close': [608.]}))
    assert m.record('INE875S01019')['market_cap'] == 304e7      # exactly twice: a split on one side only, not new shares


def rows(*r):
    c = ['trade_id', 'exchange', 'person_id', 'side', 'quantity', 'holding_before', 'holding_after', 'trade_date_to', 'broadcast_date', 'price']
    d = pd.DataFrame(r, columns=c)
    d['trade_date_to'], d['broadcast_date'] = pd.to_datetime(d['trade_date_to']), pd.to_datetime(d['broadcast_date'])
    return d.assign(isin='I', kind='market', is_primary=True, app_num=range(len(d)), person_role='promoter')


def test_one_move_filed_under_two_dates_is_one_trade():
    """Jindal Stainless, 8,15,607 shares: 20 Feb at NSE, 23 Feb at BSE, both made public on 24 Feb 2026."""
    d = rows(('n', 'nse', 'a', 'BUY', 815607, 134792921, 135608528, '2026-02-20', '2026-02-24', 784.6),
             ('b', 'bse', 'a', 'BUY', 815607, 134792921, 135608528, '2026-02-23', '2026-02-24', 784.6),
             ('x', 'nse', 'z', 'BUY', 100, 1000, 1100, '2026-02-01', '2026-02-02', 10),        # sold back in between: two real buys
             ('y', 'nse', 'z', 'SELL', 100, 1100, 1000, '2026-02-10', '2026-02-11', 10),
             ('w', 'nse', 'z', 'BUY', 100, 1000, 1100, '2026-02-20', '2026-02-21', 10),
             ('q', 'nse', 'k', 'BUY', 100, 0, 100, '2026-01-01', '2026-01-02', 10),            # months apart
             ('r', 'nse', 'k', 'BUY', 100, 0, 100, '2026-06-01', '2026-06-02', 10))
    assert insider.same_move_again(d) == {1: 0}


def test_equal_lots_and_restored_holdings_stay_separate_trades():
    d = rows(('m1', 'nse', 'm', 'SELL', 1000, 9000, 8000, '2025-12-17', '2025-12-19', 500), ('m2', 'nse', 'm', 'SELL', 1000, 9000, 8000, '2025-12-17', '2025-12-19', 476),
             ('l1', 'nse', 'l', 'SELL', 1250, 5000, 3750, '2026-08-04', '2026-08-06', 1908.14), ('l2', 'nse', 'l', 'SELL', 1250, 5000, 3750, '2026-08-06', '2026-08-07', 1905.04))
    assert insider.same_move_again(d) == {}
    # the same trade date filed again later, at another value: a correction; a value we worked out gives way to a filed one
    d = rows(('a', 'bse', 'a', 'BUY', 500, 0, 500, '2026-06-05', '2026-06-06', 65.63), ('b', 'bse', 'a', 'BUY', 500, 0, 500, '2026-06-05', '2026-06-20', 81.79),
             ('c', 'nse', 'c', 'SELL', 700, 900, 200, '2025-11-21', '2025-11-22', 95), ('d', 'bse', 'c', 'SELL', 700, 900, 200, '2025-11-21', '2025-11-22', 90))
    d['value_repair'] = [None, None, 'day_price', None]
    assert insider.same_move_again(d) == {0: 1, 2: 3}


def test_warrants_given_up_are_no_sale_and_a_held_row_measures_nothing():
    """VINCOFE, 19 Dec 2026: filed at Rs 124, corrected to Rs 93 the next day, the warrants' own row a 'SELL'. BSE 532180, 24 Feb 2026: NSE's copy has no real price."""
    d = rows(('a', 'nse', 'v', 'BUY', 700, 2400, 3100, '2026-12-19', '2026-12-21', 124), ('b', 'nse', 'v', 'BUY', 700, 2400, 3100, '2026-12-19', '2026-12-22', 93),
             ('w', 'nse', 'v', 'SELL', 700, 1100, 400, '2026-12-19', '2026-12-22', 0),
             ('n', 'nse', 'e', 'BUY', 10, 90, 100, '2026-02-25', '2026-02-25', .0023), ('p', 'bse', 'e', 'BUY', 10, 90, 100, '2026-02-24', '2026-02-25', 24),
             ('q', 'bse', 'e', 'BUY', 10, 90, 100, '2026-02-24', '2026-03-16', 23.7))
    assert insider.same_move_again(d.assign(flags=['', '', 'not_equity_shares', 'price_far_outside_day_range', '', ''])) == {0: 1, 4: 5}


def test_a_big_family_transfer_is_kept_and_an_allotment_is_not_measured_on_the_old_count():
    d = pd.DataFrame({'kind': ['gift', 'preferential', 'market'], 'holding_before': 0., 'holding_after': 100., 'quantity': 100.})
    assert insider._passed(d).tolist() == [True, False, True]


def test_bonus_preference_shares_are_no_share_bonus_and_a_late_count_is_moved():
    a = lambda t: pd.DataFrame({'isin': ['INE105A01035'], 'purpose': ['bonus'], 'ex_date': ['2026-09-08'], 'ratio': ['46:1'], 'subject': [t]})  # noqa: E731
    assert market_cap.split_steps(a('Bonus Ncrps 46:1')).empty and market_cap.split_steps(a('Bonus 46:1'))['times'].round(3).iloc[0] == 47
    st = pd.DataFrame({'line': ['INE1'], 'ex_date': [T('2026-06-20')], 'times': [10.]})
    sh = lambda *n: pd.DataFrame({'isin': 'INE1', 'quarter_end': [T('2026-03-31'), T('2026-06-30'), T('2026-09-30')], 'total_shares': n})  # noqa: E731
    assert market_cap.counted_after(sh(100, 100, 1000), st)['total_shares'].tolist() == [100, 1000, 1000]
    assert market_cap.counted_after(sh(100, 100, 100), st)['total_shares'].tolist() == [100, 100, 100]


def test_several_sellers_and_one_buyer_of_the_promoter_group_are_a_transfer():
    """Genus Power, 24 Sep 2026: 24,82,501 bought = 14,15,000 + 10,67,501 sold, all at 318."""
    d = rows(('a', 'nse', 'a', 'BUY', 2482501, 0, 2482501, '2026-09-24', '2026-09-25', 318), ('b', 'nse', 'b', 'SELL', 1415000, 2e6, 585000, '2026-09-24', '2026-09-25', 318),
             ('c', 'nse', 'c', 'SELL', 1067501, 2e6, 932499, '2026-09-24', '2026-09-25', 318)).assign(trade_date_from=T('2026-09-24'))
    d['value'] = d['quantity'] * d['price']
    assert insider._promoter_group_transfers(d).all()
    d.loc[2, 'quantity'] = 500000
    d['value'] = d['quantity'] * d['price']
    assert not insider._promoter_group_transfers(d).any()


def test_the_depositories_and_the_tender_table_name_the_real_route():
    d = rows(('p', 'nse', 'a', 'SELL', 900000, 2223308, 1323308, '2026-06-29', '2026-06-30', 1251), ('s', 'nse', 'b', 'BUY', 466116, 0, 466116, '2026-05-06', '2026-05-08', 2250),
             ('m', 'nse', 'c', 'SELL', 5000, 9000, 4000, '2026-06-29', '2026-06-30', 1251)).assign(is_market=True, marks='')
    d['trade_date_from'] = [T('2026-06-29'), T('2026-04-22'), T('2026-06-29')]
    dep = pd.DataFrame({'isin': 'I', 'holder_id': ['a', 'c', 'c'], 'side': 'SELL', 'shares': [900000, 5000, 5000], 'trade_date': '2026-06-30', 'route': ['off_market', 'market', 'off_market']})
    ten = pd.DataFrame({'isin': ['I'], 'offer_type': ['takeover'], 'offer_open': ['2026-04-22'], 'offer_close': ['2026-05-06'], 'offer_price': [2250.]})
    out, rep = second_source.correct_routes(d, dep, ten)
    assert out['kind'].tolist() == ['off_market', 'open_offer', 'market'] and out['is_market'].tolist() == [False, False, True]
    deal = pd.DataFrame({'isin': ['I'], 'side': ['SELL'], 'quantity': [900000]})      # the exchange's own bulk deal says market (POCL)
    assert second_source.correct_routes(d, dep, ten, deal)[0]['kind'].iloc[0] == 'market'
    assert rep == {'depository_off_market': 1, 'depository_pledge_invoked': 0, 'open_offer': 1} and 'route_from_depository' in out['marks'].iloc[0]


def test_a_second_dividend_typed_short_is_added():
    from collectors.nse_events.parsers import dividend_amount as d
    assert d('Dividend - Rs 4 Per Share/Special Dividend - 8 Per Share') == 12
    assert d('Dividend - Rs 20 Per Share/Special Dividend - Rs 7.50') == 27.5
    assert d('Interim Dividend - Re 0.75 Per Share & Special Dividend Rs 1.25 Per Share') == 2
    assert round(d('Dividend - Rs 1.20 Per Share/Special Dividend - Re 0.20 Per Share'), 2) == 1.4
    assert d('Interim Dividend Rs 11 Per Share/ Special Dividend Rs 46 Per Share') == 57
    assert d('Special Dividend - Rs 22.50 Per Share') == 22.5
    assert d('Distribution - Rs 5.20 Per Unit Consisting Of Interest Rs 3 Per Unit/ Dividend Rs 1 Per Unit') == 5.2


def test_the_companys_own_count_is_used_where_nses_is_behind():
    from insiders_clean import market_cap as mc
    at = pd.DataFrame({'market_cap_at_trade': [5e10, 5e10, 5e10], 'market_cap_date': pd.Timestamp('2026-08-19'), 'market_cap_basis': 'trade_date', 'shares_at_trade': [5e8, 5e8, 5e8]})
    sh = pd.DataFrame({'isin': ['ASTER', 'SPLIT', 'LAG'], 'quarter_end': pd.Timestamp('2026-06-30'), 'total_shares': [8.35e8, 1e9, 5.3e8]})
    out = mc.filed_ahead(at, pd.Series(['ASTER', 'SPLIT', 'LAG']), pd.Series([pd.Timestamp('2026-08-19')] * 3), sh, None)
    assert out['market_cap_basis'].tolist() == ['filed_shares', 'trade_date', 'trade_date']
    big = pd.DataFrame({'isin': 'IB', 'quarter_end': [pd.Timestamp('2026-06-30'), pd.Timestamp('2026-09-30')], 'total_shares': [1.15e10, 1.15e10]})
    one = lambda s: mc.filed_ahead(at.head(1), pd.Series(['IB']), pd.Series([pd.Timestamp('2026-08-19')]), s, None)['shares_at_trade'].iloc[0]  # noqa: E731
    assert one(big) == 1.15e10 and one(big.head(1)) == 5e8      # 23 times: believed when two filings say so
    assert out['shares_at_trade'].tolist() == [8.35e8, 5e8, 5e8] and round(out['market_cap_at_trade'].iloc[0]) == round(8.35e10)


def test_the_ten_year_file_takes_splits_only_the_nightly_tables_hold():
    from scripts.research_test import with_live_actions as f
    a = lambda isin, day, what='split': {'isin': isin, 'purpose': what, 'ex_date': pd.Timestamp(day), 'ratio': '1:10'}  # noqa: E731
    old = pd.DataFrame([a('INE000A01011', '2026-07-31')])
    new = pd.DataFrame([a('INE000A01029', '2026-08-01'), a('INE111B01012', '2026-11-02'), a('INE111B01012', '2026-11-02', 'buyback')])
    out = f(old, new, None)
    assert out['isin'].tolist() == ['INE000A01011', 'INE111B01012']      # the same split under the company's new ISIN is one


def test_a_trial_of_the_clean_step_writes_nothing():
    from scripts.clean_trial import ReadOnly
    c = ReadOnly(type('R', (), {'put_object': None, 'get_object': lambda self, **k: 'stored', 'delete_object': None})())
    c.put_object(Bucket='b', Key='k', Body=b'x')
    assert c.get_object(Bucket='b', Key='k')['Body'].read() == b'x' and c.get_object(Bucket='b', Key='other') == 'stored'
    with pytest.raises(PermissionError):
        c.delete_object(Bucket='b', Key='k')


def test_a_filed_share_count_the_results_deny_is_not_the_company_size():
    """HMT (owner, 29 Dec 2026): 120.4 crore shares filed every quarter, a loss of Rs 57.62 Cr at Rs 1.62 a share: 35.6 crore, about Rs 1,797 Cr."""
    ends = ['2026-03-31', '2026-06-30', '2026-09-30']
    sh = pd.DataFrame({'isin': 'INE262A01018', 'quarter_end': pd.to_datetime(ends), 'total_shares': 1.204092e9})
    res = pd.DataFrame({'isin': 'INE262A01018', 'period_end': ends, 'quarter_profit': [-374500000., -292108000., -576200000.], 'quarter_eps_basic': [-1.05, -.82, -1.62]})
    px = pd.DataFrame({'isin': ['INE262A01018'], 'date': [T('2026-12-28')], 'close': [50.54]})
    caps = lambda n, b: pd.DataFrame({'isin': ['INE262A01018'], 'nse_market_cap': [n], 'bse_market_cap': [b]})  # noqa: E731
    out = market_cap.counted_by_results(sh, res, None, caps(2.37877e10, 7.61674e10), px)
    assert out['by_results'].all() and (out['total_shares'] * 50.54 / 1e7).between(1790, 1805).all()
    assert not market_cap.counted_by_results(sh, res, None, caps(6.1e10, 7.6e10), px)['by_results'].any()      # NSE agrees with the filing: left
    assert not market_cap.counted_by_results(sh, res.iloc[:2], None, caps(2.4e10, 7.6e10), px)['by_results'].any()      # two quarters are not enough
    new = pd.concat([sh, sh.iloc[-1:].assign(quarter_end=T('2026-12-17'), total_shares=5e9)])
    assert market_cap.counted_by_results(new, res, None, caps(2.4e10, 7.6e10), px)['total_shares'].iloc[-1] == 5e9      # an issue after the results
