"""Foreign investors page: the arithmetic (streamlit_app/screens/fpi_logic.py) and the page on the real-data fixture."""
from __future__ import annotations

import shutil
import sys

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from test_ui_pages import APP_PATHS, data_dir  # noqa: F401

from conftest import ROOT

sys.path.insert(0, str(ROOT / 'streamlit_app'))
from screens import fpi_logic as fx  # noqa: E402

Q = pd.Timestamp('2026-09-30')
OLD = pd.Timestamp('2026-06-30')


def snap():
    return pd.DataFrame([
        {'isin': 'A', 'symbol': 'AAA', 'company': 'Co A', 'fpi': 12.0, 'fpi_change_pts': 1.50, 'fpi_quarter': Q, 'market_cap': 1e11, 'mcap_bucket': 'Large'},
        {'isin': 'B', 'symbol': 'BBB', 'company': 'Co B', 'fpi': 5.0, 'fpi_change_pts': -0.80, 'fpi_quarter': Q, 'market_cap': 2e10, 'mcap_bucket': 'Mid'},
        {'isin': 'C', 'symbol': 'CCC', 'company': 'Co C', 'fpi': 3.0, 'fpi_change_pts': 0.02, 'fpi_quarter': Q, 'market_cap': 5e9, 'mcap_bucket': 'Small'},
        {'isin': 'D', 'symbol': 'DDD', 'company': 'Co D', 'fpi': 7.0, 'fpi_change_pts': 0.40, 'fpi_quarter': OLD, 'market_cap': 4e9, 'mcap_bucket': 'Small'},
        {'isin': 'E', 'symbol': 'EEE', 'company': 'Co E', 'fpi': 2.0, 'fpi_change_pts': None, 'fpi_quarter': Q, 'market_cap': 9e9, 'mcap_bucket': 'Small'},
        {'isin': 'F', 'symbol': 'FFF', 'company': 'Co F', 'fpi': None, 'fpi_change_pts': None, 'fpi_quarter': None, 'market_cap': 9e9, 'mcap_bucket': 'Micro'}])


# ---- The quarter compared ------------------------------------------------------------------------------------------

def test_the_quarter_compared_is_the_latest_most_companies_have_filed():
    r = fx.reference_quarter(snap())
    assert r['quarter'] == Q and r['filed'] == 4 and r['total'] == 5      # F has no FPI figure at all; D is still on June


def test_a_barely_filed_new_quarter_is_not_the_one_compared():
    new = pd.Timestamp('2026-12-31')
    s = snap().assign(fpi_quarter=[new, Q, Q, Q, Q, None])               # one company of five has filed December
    assert fx.reference_quarter(s)['quarter'] == Q
    s = snap().assign(fpi_quarter=[new, new, new, Q, Q, None])           # three of five have
    assert fx.reference_quarter(s)['quarter'] == new and fx.reference_quarter(s)['filed'] == 3


def test_no_fpi_figure_means_no_quarter():
    assert fx.reference_quarter(None) is None and fx.reference_quarter(pd.DataFrame()) is None
    assert fx.reference_quarter(snap().assign(fpi=None)) is None


# ---- Stocks --------------------------------------------------------------------------------------------------------

def test_movers_are_the_reference_quarters_changes_with_an_estimate_in_crore():
    mv = fx.movers(snap(), Q).set_index('isin')
    assert set(mv.index) == {'A', 'B', 'C'}                               # D is June's, E has no change, F no figure
    assert mv.loc['A', 'approx_cr'] == pytest.approx(1.5 / 100 * 1e11 / 1e7)   # 150 Cr
    assert mv.loc['B', 'approx_cr'] == pytest.approx(-0.8 / 100 * 2e10 / 1e7)  # -16 Cr
    assert fx.movers(None, Q).empty and fx.movers(snap(), None).empty


def test_lists_split_adds_cuts_and_the_unmoved_by_the_bar():
    v = fx.lists(fx.movers(snap(), Q))
    assert v['added']['isin'].tolist() == ['A'] and v['trimmed']['isin'].tolist() == ['B']
    assert (v['n_added'], v['n_trimmed'], v['n_flat'], v['n_all']) == (1, 1, 1, 3)   # C moved 0.02 points: counted, not listed


def test_size_roll_up_counts_and_sums_only_what_moved_by_the_bar():
    sz = fx.by_size(fx.movers(snap(), Q)).set_index('bucket')
    assert sz.loc['Large', 'net_cr'] == pytest.approx(150.0) and sz.loc['Large', 'added'] == 1
    assert sz.loc['Mid', 'net_cr'] == pytest.approx(-16.0) and sz.loc['Mid', 'trimmed'] == 1
    assert sz.loc['Small', 'companies'] == 1 and sz.loc['Small', 'net_cr'] == 0 and 'Micro' not in sz.index


def test_sector_input_feeds_the_funds_roll_up():
    from screens import funds_logic as fl
    ind = pd.DataFrame({'isin': ['A', 'B', 'C'], 'sector': ['Banks', 'IT', 'IT']})
    ru = fl.rollup(fx.sector_input(fx.movers(snap(), Q)), ind, 'sector').set_index('label')
    assert ru.loc['Banks', 'net_cr'] == pytest.approx(150.0) and ru.loc['IT', 'net_cr'] == pytest.approx(-16.0)


# ---- Named foreign investors -----------------------------------------------------------------------------------------

def holders():
    def row(isin, q, key, pct, typ='fpi', shares=None):
        return {'isin': isin, 'symbol': isin[:3], 'quarter_end': q, 'type': typ, 'holder_name': key.title(), 'holder_key': key,
                'shares': shares if shares is not None else int(pct * 1_000_000), 'pct_of_company': pct}
    prev, now = OLD, Q
    return pd.DataFrame([
        row('AAA1', prev, 'gic', 1.5), row('AAA1', now, 'gic', 2.7),              # added 1.2
        row('AAA1', prev, 'norges', 3.0), row('AAA1', now, 'norges', 2.0),         # cut 1.0
        row('AAA1', now, 'newco', 1.4),                                            # crossed 1%
        row('AAA1', prev, 'gone', 1.6),                                            # fell off the list
        row('AAA1', prev, 'sbi mf', 5.0, 'mf'), row('AAA1', now, 'sbi mf', 7.0, 'mf'),   # a mutual fund: never in this list
        # company BBB: no FPI over 1% in June, one in September: the company still has a June quarter (a mutual fund)
        row('BBB1', prev, 'hdfc mf', 4.0, 'mf'), row('BBB1', now, 'hdfc mf', 4.0, 'mf'), row('BBB1', now, 'gic', 1.1),
        # company CCC filed June only: not the compared quarter
        row('CCC1', prev, 'gic', 2.0)])


def test_named_changes_compare_each_companys_two_quarters_and_keep_fpis_only():
    ch = fx.named_changes(holders(), Q).set_index(['symbol', 'holder_key'])
    assert ch.loc[('AAA', 'gic'), 'change'] == 'added' and ch.loc[('AAA', 'gic'), 'pct_change'] == pytest.approx(1.2)
    assert ch.loc[('AAA', 'norges'), 'change'] == 'cut' and ch.loc[('AAA', 'norges'), 'pct_change'] == pytest.approx(-1.0)
    assert ch.loc[('AAA', 'newco'), 'change'] == 'new' and ch.loc[('AAA', 'gone'), 'change'] == 'exited'
    assert ('AAA', 'sbi mf') not in ch.index                                      # a mutual fund
    assert ch.loc[('BBB', 'gic'), 'change'] == 'new'                              # no FPI before, but the company has a June quarter
    assert 'CCC' not in set(ch.reset_index()['symbol'])                           # June is its latest: not the quarter compared


def test_a_split_does_not_read_as_an_add_or_a_cut():
    h = holders()
    aaa = h['symbol'].eq('AAA') & h['quarter_end'].eq(Q)
    h.loc[aaa & h['holder_key'].eq('gic'), 'pct_of_company'] = 1.5                # holding unchanged...
    h.loc[aaa, 'shares'] = (h.loc[aaa, 'pct_of_company'] * 5_000_000).astype(int)   # ...and 5-for-1: everyone's shares up
    assert ('AAA', 'gic') not in set(map(tuple, fx.named_changes(h, Q)[['symbol', 'holder_key']].values))
    prices = pd.DataFrame({'isin': ['AAA1'], 'share_steps': [f'{Q:%Y-%m-%d}=0.2']})   # norges: 3,000,000 became 15,000,000, and 10,000,000 are left
    assert fx.named_changes(h, Q, prices=prices).set_index(['symbol', 'holder_key']).loc[('AAA', 'norges'), 'change'] == 'cut'


def test_named_changes_largest_move_first_and_empty_inputs():
    ch = fx.named_changes(holders(), Q)
    assert ch['pct_change'].abs().tolist() == sorted(ch['pct_change'].abs().tolist(), reverse=True)
    assert fx.named_changes(None, Q).empty and fx.named_changes(holders(), None).empty


def test_by_holder_counts_companies_up_and_down():
    bh = fx.by_holder(fx.named_changes(holders(), Q)).set_index('holder_key')
    assert (bh.loc['gic', 'up'], bh.loc['gic', 'down']) == (2, 0)                  # added in AAA, crossed 1% in BBB
    assert bh.loc['gic', 'largest_pts'] == pytest.approx(1.2) and bh.loc['gic', 'largest_symbol'] == 'AAA'
    assert (bh.loc['norges', 'up'], bh.loc['norges', 'down']) == (0, 1)
    assert bh.index[0] == 'gic'                                                    # most companies moved first


# ---- Deals day by day ----------------------------------------------------------------------------------------------

def deal_legs():
    base = {'company': 'Co', 'isin': 'X', 'client_type': 'fpi'}
    return pd.DataFrame([
        dict(base, date='2026-11-24', _v=5e8), dict(base, date='2026-11-24', _v=-2e8),
        dict(base, date='2026-11-26', _v=-1e8), dict(base, date='2026-11-20', _v=3e8)])


def test_daily_net_is_one_row_per_day_with_a_deal_and_no_zero_days():
    n = fx.daily_net(deal_legs())
    assert n['date'].tolist() == [pd.Timestamp('2026-11-20'), pd.Timestamp('2026-11-24'), pd.Timestamp('2026-11-26')]
    r = n.set_index('date')
    assert r.loc[pd.Timestamp('2026-11-24'), 'net_cr'] == pytest.approx(30.0) and r.loc[pd.Timestamp('2026-11-24'), 'deals'] == 2
    assert r.loc[pd.Timestamp('2026-11-24'), 'bought_cr'] == pytest.approx(50.0) and r.loc[pd.Timestamp('2026-11-24'), 'sold_cr'] == pytest.approx(20.0)
    assert fx.daily_net(deal_legs(), days=2)['date'].iloc[0] == pd.Timestamp('2026-11-24')   # the last two days with a deal
    assert fx.daily_net(None).empty and fx.daily_net(deal_legs().iloc[:0]).empty


def test_day_rows_are_that_days_legs_largest_first():
    r = fx.day_rows(deal_legs(), '2026-11-24')
    assert r['_v'].tolist() == [5e8, -2e8] and fx.day_rows(deal_legs(), '2026-11-25').empty


def test_read_as_names_the_rule_and_how_sure_it_is():
    assert fx.read_as({'client_type': 'fpi', 'client_type_rule': 'foreign vehicle form', 'client_type_confidence': 'medium'}) \
        == 'foreign vehicle form (medium)'
    assert 'does not place' in fx.read_as({'client_type': 'fund_other', 'client_type_confidence': 'low'})
    assert fx.read_as({'client_type': 'fpi', 'client_type_rule': float('nan')}) == ''


# ---- What a reader gets in a CSV -------------------------------------------------------------------------------------

def test_the_csv_of_the_stock_lists_is_plain_values_with_the_column_names_as_shown():
    mv = fx.movers(snap(), Q)
    out = fx.export_movers(fx.lists(mv)['added'])
    assert out.columns.tolist() == ['Company', 'Symbol', 'ISIN', 'FPI holding, %', 'Change, points',
                                    'Estimate, Rs crore (points x market cap today)', 'Size', 'Quarter end']
    r = out.iloc[0]
    assert (r['Company'], r['Symbol'], r['ISIN'], r['Size'], r['Quarter end']) == ('Co A', 'AAA', 'A', 'Large', '2026-09-30')
    assert r['FPI holding, %'] == 12.0 and r['Change, points'] == 1.5 and r['Estimate, Rs crore (points x market cap today)'] == 150.0
    assert fx.export_movers(None).empty and fx.export_movers(pd.DataFrame()).columns.tolist() == out.columns.tolist()


def test_the_csv_of_named_holders_says_what_each_change_means():
    out = fx.export_named(fx.named_changes(holders(), Q), {'AAA': 'Co A'}).set_index(['Symbol', 'Foreign investor'])
    assert out.loc[('AAA', 'Gic'), 'Status'] == 'Added' and out.loc[('AAA', 'Gic'), 'Change, points'] == pytest.approx(1.2)
    assert out.loc[('AAA', 'Gone'), 'Status'] == 'Under 1% or sold out' and out.loc[('AAA', 'Gic'), 'Company'] == 'Co A'
    assert out.loc[('AAA', 'Gic'), 'Quarter end'] == '2026-09-30' and out.loc[('AAA', 'Gic'), 'Previous quarter end'] == '2026-06-30'
    assert fx.export_named(None).empty


def test_the_csv_of_deals_has_the_side_the_value_and_why_the_client_reads_as_foreign():
    rows = pd.DataFrame([{'date': '2026-11-24', '_v': 5e8, '_who': 'Big Buyer Fund', 'company': 'Co', 'nse_symbol': 'CO', 'feeds': 'bulk',
                          'quantity': 100000, 'price': 500.0, 'pct_of_mcap': 0.1111, 'client_type': 'fpi',
                          'client_type_rule': 'foreign vehicle form', 'client_type_confidence': 'medium'},
                         {'date': '2026-11-24', '_v': -2e8, '_who': 'Other PTE', 'company': 'Co', 'nse_symbol': 'CO', 'feeds': 'block',
                          'quantity': 40000, 'price': 500.0, 'pct_of_mcap': 0.04, 'client_type': 'fpi',
                          'client_type_rule': 'global bank', 'client_type_confidence': 'medium'}])
    out = fx.export_deals(rows)
    assert out['Side'].tolist() == ['Bought', 'Sold'] and out['Deal'].tolist() == ['Bulk', 'Block'] and out['Value, Rs'].tolist() == [5e8, 2e8]
    assert out['Read as foreign because'].tolist() == ['foreign vehicle form (medium)', 'global bank (medium)']
    assert out['Date'].tolist() == ['2026-11-24'] * 2 and fx.export_deals(None).empty


# ---- Coverage: the deals against NSDL's gross purchases ---------------------------------------------------------------

def nsdl_rows():
    rows = []
    for d, b, sl in (('2026-11-03', 1000.0, 800.0), ('2026-11-04', 2000.0, 1500.0), ('2026-11-05', 3000.0, 2000.0)):
        rows.append({'date': d, 'source': 'nsdl', 'segment': 'equity_exchange', 'category': 'fpi', 'buy_cr': b, 'sell_cr': sl, 'net_cr': b - sl})
        rows.append({'date': d, 'source': 'nsdl', 'segment': 'equity', 'category': 'fpi', 'buy_cr': b * 2, 'sell_cr': sl * 2, 'net_cr': (b - sl) * 2})
    return pd.DataFrame(rows).assign(date=lambda f: pd.to_datetime(f['date']))


def legs(*pairs):
    return pd.DataFrame([{'date': d, '_v': v} for d, v in pairs])


def test_coverage_is_deal_buying_over_nsdl_gross_purchases_on_matching_days():
    strict = legs(('2026-11-03', 5e9), ('2026-11-04', -1e9), ('2026-11-05', 9e9))   # the 5th is reported on the 6th: not yet in
    wide = pd.concat([strict, legs(('2026-11-03', 2.5e9))], ignore_index=True)
    c = fx.coverage(nsdl_rows(), strict, wide, '2026-11-02', '2026-11-10')
    assert c['segment'] == 'equity_exchange' and c['end'] == pd.Timestamp('2026-11-04') and c['days'] == 3
    assert c['gross_buy_cr'] == pytest.approx(6000.0) and c['net_cr'] == pytest.approx(1700.0)   # the exchange route, not the equity total
    assert c['strict']['bought_cr'] == pytest.approx(500.0) and c['strict']['sold_cr'] == pytest.approx(100.0)
    assert c['strict']['net_cr'] == pytest.approx(400.0) and c['strict']['pct_buy'] == pytest.approx(500 / 6000 * 100)
    assert c['wide']['bought_cr'] == pytest.approx(750.0) and c['wide']['pct_buy'] == pytest.approx(12.5)


def test_coverage_falls_back_to_the_equity_total_and_says_when_it_cannot_be_measured():
    nsdl = nsdl_rows()
    c = fx.coverage(nsdl[nsdl['segment'].eq('equity')], legs(('2026-11-03', 5e9)), None, '2026-11-02', '2026-11-10')
    assert c['segment'] == 'equity' and c['gross_buy_cr'] == pytest.approx(12000.0) and c['wide']['bought_cr'] == 0
    assert fx.coverage(None, None, None, '2026-11-02', '2026-11-10') is None
    assert fx.coverage(nsdl.drop(columns='buy_cr'), None, None, '2026-11-02', '2026-11-10') is None
    assert fx.coverage(nsdl, None, None, '2026-12-01', '2026-12-10') is None             # a period NSDL has not reported yet
    assert fx.coverage(nsdl, legs(('2026-11-03', 5e9)), None, '2026-11-02', '2026-11-10')['strict']['pct_buy'] == pytest.approx(500 / 6000 * 100)


def test_no_gross_purchases_gives_no_share_not_a_division_by_zero():
    z = nsdl_rows().assign(buy_cr=0.0)
    assert fx.coverage(z, legs(('2026-11-03', 5e9)), None, '2026-11-02', '2026-11-10')['strict']['pct_buy'] is None


# ---- The page --------------------------------------------------------------------------------------------------------

@pytest.fixture(scope='module')
def site(data_dir, tmp_path_factory):  # noqa: F811
    root = tmp_path_factory.mktemp('fpi') / 'site'
    shutil.copytree(data_dir, root)
    cur = root / 'clean' / 'current'
    (root / 'artifacts').mkdir(exist_ok=True)
    sec = pd.read_parquet(cur / 'securities.parquet').dropna(subset=['isin', 'nse_symbol']).head(3)
    a, b, c = sec['isin'].tolist()
    sa, sb, sc = sec['nse_symbol'].tolist()
    rows = [(a, sa, 12.0, 1.5, 'Large'), (b, sb, 5.0, -0.8, 'Mid'), (c, sc, 3.0, 0.02, 'Small')]
    pd.DataFrame([{'isin': i, 'symbol': s, 'company': f'Co {s}', 'fpi': f, 'fpi_change_pts': d, 'fpi_quarter': Q,
                   'market_cap': 1e11, 'mcap_bucket': k} for i, s, f, d, k in rows]).to_parquet(root / 'artifacts' / 'company_snapshot.parquet')
    flows = [{'date': d, 'source': 'nsdl', 'segment': 'equity', 'category': 'fpi', 'net_cr': v, 'buy_cr': 1000.0, 'sell_cr': 1000.0 - v}
             for d, v in (('2026-10-02', 600.0), ('2026-10-03', 100.0), ('2026-11-04', -10.0), ('2026-11-18', -25.0))]
    flows += [{'date': '2026-11-19', 'source': 'nse', 'segment': 'cash_nse_bse_msei', 'category': 'fpi', 'net_cr': 200.0}]
    pd.DataFrame(flows).assign(date=lambda f: pd.to_datetime(f['date'])).to_parquet(cur / 'market_flows.parquet')
    pd.DataFrame([{'fortnight_end': '2026-10-31', 'period_start': '2026-10-16', 'sector': s, 'net_equity_cr': v}
                  for s, v in (('Banks', -300.0), ('IT', 120.0), ('Grand Total', -180.0))]).to_parquet(cur / 'fpi_sector_flows.parquet')
    h = holders()
    h = h[h['symbol'].eq('AAA')].assign(isin=a, symbol=sa)
    h.to_parquet(cur / 'public_holders.parquet')
    d = pd.read_parquet(cur / 'deals.parquet')            # the fixture's one buyer reads as a foreign investor
    d.loc[d['side'].eq('BUY'), ['client_type', 'client_name', 'client_type_rule', 'client_type_confidence']] = [
        'fpi', 'Big Buyer Fund PTE', 'foreign vehicle form', 'medium']
    d.to_parquet(cur / 'deals.parquet')
    return root


def _run(monkeypatch, root, extra=''):
    import streamlit as st
    st.cache_data.clear()
    st.cache_resource.clear()
    monkeypatch.setenv('INSIDERS_LOCAL_DATA', str(root))
    at = AppTest.from_string(APP_PATHS + """
from ui import theme
theme.inject()
from screens import foreign_investors
foreign_investors.render()
""" + extra, default_timeout=90)
    at.run()
    assert not at.exception, at.exception[0].value
    return ' '.join(str(getattr(e, 'body', '')) for e in at.get('html')) + ' '.join(m.value for m in at.markdown)


def test_page_answers_each_question_from_the_data_it_has(site, monkeypatch):
    h = _run(monkeypatch, site)
    for text in ('Is foreign money coming in?', 'Which sectors are foreign investors buying?',
                 'In which stocks did foreign investors add the most, quarter to 30 Sep 2026?',
                 'Which named foreign investors moved?', 'What did foreign investors trade in large deals, over the period?',
                 'What does this page not show?', 'FPI net, Nov to date'):
        assert text in h, text
    assert 'FPIs sold' in h and 'FPIs bought' not in h                       # November so far: -10 and -25 Cr
    assert '−₹35.00 Cr' in h and '+₹200.00 Cr' in h                          # NSDL month to date; NSE's one provisional day
    assert '>1 · 1</div>' in h and '3 of 3' in h                             # Co A up, Co B down; C moved under the bar
    assert 'Context, not a stock signal' in h and 'Not measured: a quarter-end change, not a trade' in h
    assert '+1.50' in h and '-0.80' in h                                      # the changes, in points
    assert 'Bought most: <b>Clean Max Enviro Energy Solutions</b>' in h and 'Big Buyer Fund' in h   # the deals part
    assert 'How much of foreign buying do these large deals show?' in h
    assert 'Named deals are <b>1.0%</b> of FPI gross purchases' in h        # 10 Cr bought in deals / 1,000 Cr NSDL gross, 2 Oct
    assert 'At ₹1,00,000 Cr of FPI buying' in h and 'about <b>₹1,000 Cr</b>' in h   # 1.0% of a lakh crore is a thousand crore
    assert '1 NSDL reporting day.' in h and '1 deal leg,' in h
    assert 'What did foreign investors trade on 01 Oct 2026?' in h         # the day by day part, latest day with a deal
    assert 'foreign vehicle form (medium)' in h and 'Bought' in h
    assert 'could not be drawn' not in h


def test_the_lists_carry_download_buttons_now_that_downloads_are_on(site, monkeypatch):
    import streamlit as st
    st.cache_data.clear()
    st.cache_resource.clear()
    monkeypatch.setenv('INSIDERS_LOCAL_DATA', str(site))
    at = AppTest.from_string(APP_PATHS + """
from ui import theme
theme.inject()
from screens import foreign_investors
foreign_investors.render()
""", default_timeout=90)
    at.run()
    assert not at.exception, at.exception[0].value
    labels = [getattr(b.proto, 'label', '') for b in at.get('download_button')]
    assert labels.count('Download CSV') >= 3                                           # added, trimmed, and the day's deals at least


def test_the_wider_list_adds_unplaced_funds_and_says_why(site, monkeypatch):
    import streamlit as st
    st.cache_data.clear()
    st.cache_resource.clear()
    monkeypatch.setenv('INSIDERS_LOCAL_DATA', str(site))
    at = AppTest.from_string(APP_PATHS + """
from ui import theme
theme.inject()
from screens import foreign_investors
foreign_investors.render()
""", default_timeout=90)
    at.run()
    wide = next(w for w in at.get('segmented_control') if w.proto.label == 'Which clients')
    assert [o.content for o in wide.proto.options] == ['Foreign by name', 'Also funds the name does not place']
    wide.set_value('Also funds the name does not place')
    at.run()
    assert not at.exception, at.exception[0].value
    assert 'What did foreign investors trade on 01 Oct 2026?' in ' '.join(str(getattr(e, 'body', '')) for e in at.get('html'))


def test_page_says_what_is_missing(data_dir, monkeypatch):  # noqa: F811
    h = _run(monkeypatch, data_dir)
    assert 'Not collected yet' in h
    assert 'No foreign holding read yet' in h
    assert 'FPI buying by stock between quarter ends' in h                   # the page still says where it stops
