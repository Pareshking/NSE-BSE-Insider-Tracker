"""Short stock futures taken off the shares a scheme holds (insiders_clean/mf_holdings.py hedges, net_hedges; owner,
12 Dec 2026: "net out hedged shares"). The sheets below copy the layouts of the November 2026 files they are named
after, cut down to a few lines each."""
from __future__ import annotations

import io

import openpyxl
import pandas as pd

from insiders_clean import mf_holdings as m

HDR = ['Company/Issuer/Instrument Name', 'ISIN', 'Coupon', 'Industry/Rating', 'Quantity',
       'Exposure/Market Value(Rs.Lakh)', '% to Nav']


def _book(sheets: dict) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _by(h):
    return h.set_index('isin')['hedged_shares'].to_dict()


def test_icici_future_lines_in_the_sheet():
    # ICICI Prudential Equity Savings Fund: futures named 'X Ltd. $$' under 'Stock / Index Futures', signed quantity
    rows = [['ICICI Prudential Mutual Fund'], ['ICICI Prudential Equity Savings Fund'], ['Portfolio as on Nov 30,2026'], HDR,
            ['Equity & Equity Related Instruments'],
            ['HDFC Bank Ltd.', 'INE040A01034', '', 'Banks', 11061165, 96700.0, 0.09],
            ['Bharti Airtel Ltd.', 'INE397D01024', '', 'Telecom - Services', 100000, 2130.0, 0.01],
            ['Reliance Industries Ltd.', 'INE002A01018', '', 'Petroleum Products', 50000, 690.0, 0.01],
            ['Reliance Industries Ltd. (Covered Call) $$', '', 'Petroleum Products', None, -900000, -167.4],
            ['Details of Stock Future / Index Future'], HDR, ['Stock / Index Futures'],
            ['HDFC Bank Ltd. $$', '', '', 'Banks', -10000000, -87420.0, -0.08],
            ['Bharti Airtel Ltd. $$', '', '', 'Telecom - Services', -150000, -3195.0, -0.003],   # more than held
            ['Jindal Steel & Power Ltd. $$', '', '', 'Ferrous Metals', -5000, -50.0, 0.0],        # not held
            ['Nifty 50 Index $$', '', '', 'Index Futures', -2585830, -675811.84, -0.08]]
    h, rep = m.hedges(_book({'ESF': rows}), 'ICICI Prudential Equity Savings Fund.xlsx')
    assert _by(h[h['isin'].notna()]) == {'INE040A01034': 10000000, 'INE397D01024': 100000}   # capped at the shares held
    assert rep['matched'] == 2 and rep['not_matched'] == 1                                     # index future left out
    assert set(h['source']) == {'portfolio sheet'}


def test_sbi_and_nippon_name_the_side_in_a_cell_of_its_own():
    # SBI: 'ICICI Bank Ltd. 29.12.2026', 'Short', quantity negative; Nippon: 'Short', name '..._29/12/2026', unsigned
    sbi = [['SBI Mutual Fund'], ['SCHEME NAME :', 'SBI Equity Savings Fund'], [],
           ['Code', 'Name of the Instrument / Issuer', 'ISIN', 'Rating / Industry^', 'Quantity', 'Market value', '% to AUM'],
           ['EQUITY & EQUITY RELATED'],
           ['C1', 'ICICI Bank Ltd.', 'INE090A01021', 'Banks', 2000000, 33200.0, 6.1],
           ['DERIVATIVES'], ['Stock Futures'],
           ['2224676', 'ICICI Bank Ltd. 29.12.2026', 'Short', 'Banks', -1593200, -26450.3, -4.89],
           ['Gross Notional Value of contracts where futures were bought Rs.', None, None, None, 1234.0]]
    nip = [['NIPPON INDIA EQUITY SAVINGS FUND (An open ended scheme investing in equity, arbitrage and debt)'], [],
           ['Code', 'ISIN', 'Name of the Instrument', 'Industry', 'Quantity', 'Market/Fair Value (Rs. in Lacs)', '% to NAV'],
           ['Equity'],
           ['ASHL02', 'INE208A01029', 'Ashok Leyland Limited', 'Vehicles', 1680000, 2557.3, 0.0343],
           ['Details of Stock Future / Index Future'],
           [None, 'Long/Short', 'Name of the Instrument', 'Industry', 'Quantity.', 'Market/Fair Value (Rs. in Lacs).', '% to NAV.'],
           [None, 'Short', 'Ashok Leyland Limited_29/12/2026', 'Vehicles', 1680000, 2558.64, 0.0343],
           ['Derivatives disclosure Table'], ['A.', 'Hedging positions through futures as at 30 Nov 2026: '],
           [None, 'Underlying', 'Long / Short', 'Futures Price when purchased', 'Current price', 'Margin', 'Maturity Date'],
           [None, 'Ashok Leyland Limited', 'Short', 164.77, 152.3, 578.26, '2026-12-29']]   # prices, not a quantity
    hs, _ = m.hedges(_book({'ESF': sbi}), 'sbi.xlsx')
    hn, _ = m.hedges(_book({'ESF': nip}), 'nippon.xls.xlsx')
    assert _by(hs) == {'INE090A01021': 1593200}
    assert _by(hn) == {'INE208A01029': 1680000} and len(hn) == 1


def test_hdfc_futures_only_in_the_derivative_sheet():
    main = [['HDFC Multi Asset Allocation Fund (An open ended scheme investing in Equity, Debt and Gold)'],
            ['Portfolio as on 30-Nov-2026'], [],
            ['ISIN', 'Coupon (%)', 'Name Of the Instrument', 'Industry+ /Rating', 'Quantity', 'Market/ Fair Value (Rs. in Lacs.)'],
            ['EQUITY & EQUITY RELATED'],
            ['INE002A01018', None, 'Reliance Industries Ltd.', 'Petroleum Products', 16191703, 225500.0],
            ['INE474Q01031', None, 'Hyundai Motor India Ltd.', 'Automobiles', 10000, 200.0]]
    der = [[], ['DERIVATIVE DISCLOSURE - HDFC Multi-Asset Allocation Fund'],
           ['A.  Hedging Positions through Futures as on November 30, 2026'],
           ['Underlying', 'Industry', 'Long / (Short) ', 'Futures Price when purchased (Rs.) Per Unit',
            'Current price of the contract (Rs.) Per Unit', 'Margin maintained in (Rs. In Lacs)'],
           ['Reliance Industries Ltd.', 'Petroleum Products', -592000, 1374.16, 1393.2, 1992.98],
           ['Hyundai Motor India Ltd.', 'Automobiles', 53625, 2088.8, 1995.4, 205.7],   # long: nothing taken off
           [], [-538375, None, None, None, None]]
    h, rep = m.hedges(_book({'MY2005': main, 'DerivativeMY2005': der}), 'hdfc.xlsx')
    assert _by(h) == {'INE002A01018': 592000, 'INE474Q01031': 0}
    assert rep['from_disclosure'] == 2 and set(h['source']) == {'derivative disclosure'}


def test_net_hedges_takes_shorts_off_and_schemes_still_add_up():
    a, b = 'INEAAAA01011', 'INEBBBB01011'
    sc = pd.DataFrame({'amc': 'x', 'month': '2026-11', 'scheme_key': ['savings', 'savings', 'flexi', 'arbitrage'],
                       'scheme': ['Equity Savings', 'Equity Savings', 'Flexi Cap', 'Arbitrage Fund'],
                       'isin': [a, b, a, a], 'name': 'n', 'shares': [1000.0, 50.0, 300.0, 900.0], 'value_lakh': 1.0,
                       'passive': [False, False, False, True]})
    h = m.house_from_schemes(sc).assign(value_lakh=1.0)
    hg = pd.DataFrame({'amc': 'x', 'month': '2026-11', 'scheme_key': ['savings', 'arbitrage', 'savings'],
                       'isin': [a, a, None], 'hedged_shares': [800.0, 900.0, 0.0], 'passive': [False, True, False]})
    h2, sc2 = m.net_hedges(h, sc, hg)
    ra = h2.set_index('isin').loc[a]
    assert (ra['shares_gross'], ra['shares'], ra['active_gross'], ra['active_shares']) == (2200, 500, 1300, 500)
    assert h2.set_index('isin').loc[b, 'shares'] == 50 and h2.set_index('isin').loc[b, 'hedged'] == 0
    back = m.house_from_schemes(sc2).set_index('isin')
    assert back.loc[a, 'shares'] == 500 and back.loc[a, 'active_shares'] == 500   # the schemes add up to the house
    # a month with no hedges read is left as filed, but for the arbitrage scheme's 900: hedged whether its futures were read or not
    h3, _ = m.net_hedges(h, sc, hg.iloc[:0])
    assert h3.set_index('isin')['shares'].to_dict() == {a: 1300, b: 50}
    h4, _ = m.net_hedges(h, sc[sc['scheme_key'] != 'arbitrage'], hg.iloc[:0])
    assert h4['shares'].tolist() == h['shares'].tolist()


def test_price_and_coverage_read_the_filed_shares():
    a = 'INEAAAA01011'
    h = pd.DataFrame({'amc': 'x', 'month': ['2026-10', '2026-11'], 'isin': a, 'name': 'A', 'shares': [1000.0, 1000.0],
                      'active_shares': [1000.0, 1000.0], 'value_lakh': [10.0, 10.0], 'kind': 'mf'})
    hg = pd.DataFrame({'amc': 'x', 'month': '2026-11', 'scheme_key': 's', 'isin': [a], 'hedged_shares': [600.0],
                       'passive': [False]})
    h2, _ = m.net_hedges(h, None, hg)
    ch = m.changes(h2[h2['month'] == '2026-11'], h2[h2['month'] == '2026-10'])
    st = m.by_stock(ch).iloc[0]
    assert st['active_net'] == -600 and st['price'] == 1000.0      # Rs 10 lakh over 1,000 filed shares, not 400
    assert m.coverage(h2[h2['month'] == '2026-11'], pd.DataFrame({'isin': [a], 'mf_shares': [1000]}))['weighted_ratio'] == 1.0


def test_a_misspelt_future_matches_the_one_close_equity_line_in_its_scheme():
    from insiders_clean.mf_holdings import _close_key
    assert _close_key('divislabarotories', 'divislaboratories')
    assert _close_key('eichermotor', 'eichermotors')
    assert not _close_key('bajajfinance', 'bajajfinserv')
    assert not _close_key('upl', 'uplxyz')


def test_a_house_with_a_month_not_read_for_futures_is_not_netted_in_any_month():
    import pandas as pd
    from insiders_clean.mf_holdings import hedge_houses
    h = pd.DataFrame({'amc': ['a', 'a', 'b', 'b'], 'month': ['2026-10', '2026-11'] * 2, 'isin': ['X'] * 4})
    netted, missing = hedge_houses(h, {('a', '2026-10'), ('a', '2026-11'), ('b', '2026-11')})
    assert netted == {'a'} and missing == {'b': ['2026-10']}


def test_mirae_list_reads_each_page_once_per_run(monkeypatch):
    from collectors.mf_portfolios import apis
    calls = []

    class R:
        def __init__(self, pg):
            self.pg = pg

        def raise_for_status(self):
            pass

        def json(self):
            month = {1: 'November 2026', 2: 'October 2026', 3: 'September 2026'}[self.pg]
            return {'Data': [{'Title': f'Portfolio Details as on 30th {month} for X', 'URL': f'/f{self.pg}'}] * 2}

    class S:
        def post(self, url, timeout, json):
            calls.append(json['request']['pgno'])
            return R(json['request']['pgno'])

    monkeypatch.setattr(apis, '_MIRAE_PAGES', {})
    monkeypatch.setattr(apis, '_session', lambda u: S())
    assert len(apis.mirae('2026-10', page_size=2)) == 6
    assert len(apis.mirae('2026-11', page_size=2)) == 4
    assert calls == [1, 2, 3]


def test_by_stock_counts_every_scheme_and_the_site_reads_it_by_default():
    import pandas as pd
    import sys
    from pathlib import Path
    from insiders_clean.mf_holdings import by_stock
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))
    from screens.funds_logic import every_scheme
    ch = pd.DataFrame({'amc': ['a', 'b'], 'isin': ['X', 'X'], 'name': ['Co', 'Co'], 'kind': ['passive', 'cut'],
                       'shares': [300.0, 50.0], 'shares_before': [100.0, 100.0], 'change': [200.0, -50.0],
                       'active_shares': [0.0, 50.0], 'active_before': [0.0, 100.0], 'active_change': [0.0, -50.0],
                       'value_lakh': [3.0, 0.5]})
    s = by_stock(ch)
    assert s['houses_adding'].iat[0] == 0 and s['houses_cutting'].iat[0] == 1            # active: an index fund is apart
    assert s['all_houses_adding'].iat[0] == 1 and s['all_houses_cutting'].iat[0] == 1
    assert round(s['all_net_cr'].iat[0] * 1e7) == 150 * 1000 and round(s['active_net_cr'].iat[0] * 1e7) == -50 * 1000
    e = every_scheme(s)
    assert e['active_net_cr'].iat[0] == s['all_net_cr'].iat[0] and e['houses_adding'].iat[0] == 1
    assert every_scheme(s.drop(columns=['all_net_cr'])) is not None   # a table built before: read as it is


def _arb_house(months, futures_in):
    """One house: an arbitrage scheme with 1,000 shares and a flexi-cap one with 500, futures read only in `futures_in`."""
    sc, hg = [], []
    for m in months:
        for key, name, n in (('arbitrage', 'X Arbitrage Fund', 1000.0), ('flexi', 'X Flexi Cap Fund', 500.0)):
            sc.append({'amc': 'x', 'month': m, 'scheme_key': key, 'scheme': name, 'isin': 'INE000A01010', 'name': 'A', 'shares': n,
                       'value_lakh': n, 'passive': False})
        if m in futures_in:
            hg.append({'amc': 'x', 'month': m, 'scheme_key': 'arbitrage', 'scheme': 'X Arbitrage Fund', 'isin': 'INE000A01010', 'name': 'A',
                       'futures_qty': -900.0, 'scheme_shares': 1000.0, 'hedged_shares': 900.0, 'passive': False, 'source': 'portfolio sheet'})
    h = pd.DataFrame([{'amc': 'x', 'month': m, 'isin': 'INE000A01010', 'name': 'A', 'shares': 1500.0, 'active_shares': 1500.0,
                       'value_lakh': 1500.0, 'schemes': 2, 'active_schemes': 2} for m in months])
    return h, pd.DataFrame(sc), pd.DataFrame(hg)


def test_an_arbitrage_scheme_is_hedged_in_a_month_its_futures_have_no_quantity():
    from insiders_clean import mf_holdings as M
    months = ['2026-03', '2026-04']
    h, sc, hg = _arb_house(months, ['2026-03'])     # April: prices and margin only (Aditya Birla)
    nh, ns = M.net_hedges(h, sc, hg)
    assert nh['shares'].tolist() == [500.0, 500.0] and nh['hedged_arb'].tolist() == [1000.0, 1000.0]
    assert ns.groupby('month')['shares'].sum().tolist() == [500.0, 500.0]
    ch = M.changes(nh[nh['month'] == months[1]], nh[nh['month'] == months[0]])
    assert ch['change'].tolist() == [0.0]           # not 900 shares bought
    # compared as filed for its other hedges, the arbitrage part stays off on both sides
    assert M.as_filed(nh, {'x'})['shares'].tolist() == [500.0, 500.0]


def test_a_house_with_a_month_not_archived_by_scheme_keeps_its_arbitrage_shares():
    from insiders_clean import mf_holdings as M
    h, sc, hg = _arb_house(['2026-03', '2026-04'], [])
    nh, _ = M.net_hedges(h, sc[sc['month'] == '2026-03'], hg)
    assert nh['shares'].tolist() == [1500.0, 1500.0]


def test_the_rule_a_file_is_made_under_is_not_the_scheme():
    from insiders_clean import mf_holdings as M
    rows = [('( Pursuant to Regulation 59A of Securities and Exchange Board of India (Mutual Funds) Regulations, 1996 )',),
            ('Motilal Oswal Midcap Fund',), ('Name of Instrument', 'ISIN', 'Quantity')]
    assert M._scheme(rows) == 'Motilal Oswal Midcap Fund'


def _read(rows, name='x.xlsx'):
    return m.parse_workbook_lines(_book({'S': rows}), name)


def _top(scheme):
    return [['Some Mutual Fund'], [scheme], ['Portfolio as on Sep 30,2026'], HDR]


def test_a_future_filed_with_the_companys_isin_is_not_a_share():
    # Quant put a futures code beside its futures until August 2026 and the company's own ISIN from September: Reliance read as 19,197,252 shares
    # for 9,744,252. The heading tells them, and never the word: Himachal Futuristic and Quadrant Future Tek are companies.
    rows = [*_top('quant Small Cap Fund'), ['EQUITY & EQUITY RELATED'], ['(a) Listed / awaiting listing on Stock Exchanges'],
            ['Reliance Industries Limited', 'INE002A01018', '', 'Petroleum', 9744252, 134000.0, 0.09],
            ['Himachal Futuristic Communications Limited', 'INE548A01028', '', 'Telecom', 1000, 1.5, 0.0],
            ['Quadrant Future Tek Limited', 'INE0LRY01011', '', 'Rail', 2000, 9.0, 0.0],
            ['DERIVATIVES'], ['(a) Index / Stock Futures'],
            ['Reliance Industries Limited', 'INE002A01018', '', '', 9453000, 130000.0, 0.08],
            ['Himachal Futuristic Communications Limited', 'INE548A01028', '', '', -400, -.6, 0.0]]
    df, rep, ln, _ = _read(rows)
    h = m.holdings(df, 'quant', '2026-09').set_index('isin')
    assert h['shares'].to_dict() == {'INE002A01018': 9744252, 'INE548A01028': 1000, 'INE0LRY01011': 2000} and h.at['INE002A01018', 'value_lakh'] == 134000
    assert m.scheme_holdings(df, 'quant', '2026-09')['shares'].sum() == h['shares'].sum() and int(ln['in_equity_tables'].sum()) == 3
    assert rep['futures_filed_with_isin'] == {'long': 1, 'short': 1, 'long_lakh': 130000.0}      # counted, not lost
    hg, r = m.hedges(_book({'S': rows}), 'x.xlsx')
    assert r['futures_in_equity_rows'] == 2 and _by(hg) == {'INE002A01018': 0, 'INE548A01028': 400}      # only a short one is a hedge


def _marked(mark_shorts):
    short = [[f'Company {k} Ltd.^' if mark_shorts else f'Company {k} Ltd.', f'INE{100 + k}A01010', '', 'Banks', -100, -1.0, 0.0] for k in range(5)]
    return [*_top('Arbitrage Fund'), ['EQUITY & EQUITY RELATED'], ['Shriram Finance Ltd.', 'INE721A01047', '', 'Finance', 557500, 4000.0, 0.1],
            ['Shriram Finance Ltd.^', 'INE721A01047', '', 'Finance', 1072500, 7700.0, 0.1], *short]


def test_a_mark_is_a_future_only_in_a_file_whose_short_ones_all_carry_it():
    # Tata lists its futures among the shares, marked '^' (Shriram Finance, November 2025). Invesco, Franklin and DSP put '^' on ordinary shares.
    held = lambda rows: m.holdings(_read(rows)[0], 'tata', '2025-11').set_index('isin')['shares'].to_dict()  # noqa: E731
    assert held(_marked(True)) == {'INE721A01047': 557500}
    assert held(_marked(False)) == {'INE721A01047': 1630000}                    # the mark says nothing there
    assert held(_marked(True)[:-5]) == {'INE721A01047': 1630000}


def test_an_archive_that_counted_futures_is_read_again(monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    import mf_portfolios as mp
    from clean_writer import put_parquet, read_parquet
    from test_archive_and_writer import FakeR2

    from collectors.mf_portfolios.find import House
    df = _read(_marked(True))[0]
    r2, key = FakeR2(), f'{mp.ARCHIVE}month=2025-11/x.parquet'
    put_parquet(r2, key, m.holdings(df.drop(columns='future'), 'x', '2025-11').assign(kind='mf'))
    assert len(read_parquet(r2, key)) == 6
    monkeypatch.setattr(mp, 'raw_rows', lambda r2_, h, months: {'2025-11': df})
    rep = {'from_raw': [], 'fetched': [], 'not_written': {}}
    mp._backfill_months(r2, House('x', 'X Mutual Fund', 'https://x.example/'), ['2025-11'], None, False, rep)
    assert rep['futures_taken_out'] == ['2025-11'] and read_parquet(r2, key)['shares'].tolist() == [557500]
    put_parquet(r2, key, m.holdings(df, 'x', '2025-11').assign(kind='mf', shares=99.0))          # a file that is not the one archived is still refused
    mp._backfill_months(r2, House('x', 'X Mutual Fund', 'https://x.example/'), ['2025-11'], None, False, rep)
    assert '2025-11' in rep['not_written']


def test_months_archived_net_are_compared_net():
    # UTI until October 2026: archived with its short futures inside the count, its files not stored; November read again counts shares alone
    i = 'INE001A01010'
    sc = pd.DataFrame([{'amc': 'uti', 'month': mm, 'scheme_key': k, 'scheme': k, 'isin': i, 'name': i, 'shares': float(q), 'value_lakh': 1.0, 'passive': False}
                       for mm, k, q in (('2026-10', 'arb', -5), ('2026-10', 'big', 100), ('2026-11', 'big', 100))])
    assert m.net_only_houses(sc, {'uti': ['2026-10']}) == {'uti'} and m.net_only_houses(sc[sc['shares'].gt(0)], {'uti': ['2026-10']}) == set()
