"""Data checks from the 09 Oct brief (TODO 19): holdings arithmetic, implied
price against that day's range from our own price layer, disclosure dates,
holding-only disclosures. Filings are real NSE rows (conftest.py) with the
field under test changed; price rows are test values in the price layer's
own shape (insiders_clean/prices.py COLUMNS), not real prints."""
from __future__ import annotations

import io

import pandas as pd
from conftest import RUN_DATE, canonical

from insiders_clean import day_range, signals
from insiders_clean.insider import clean_insider

# Shreyasi Goenka's market buy in Zee (a real filing) is the template; each test changes one field.
ZEE_ISIN = 'INE256A01028'


def _base(real_nse_rows):
    return next(r for r in real_nse_rows if r['symbol'] == 'ZEEL' and r['acqName'] == 'Shreyasi Goenka')


def _prices(rows) -> bytes:
    """Rows (date, exchange, isin, series, low, high, volume) -> one month file of the price layer."""
    df = pd.DataFrame(rows, columns=['date', 'exchange', 'isin', 'series', 'low', 'high', 'volume'])
    df['date'] = pd.to_datetime(df['date'])
    for c in ('symbol', 'name', 'instrument_id'):
        df[c] = 'X'
    for c in ('open', 'close', 'last', 'prev_close', 'settle', 'value', 'trades'):
        df[c] = df['low']
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue()


def _ranges(rows_by_key: dict):
    ranges, info = day_range.load(rows_by_key.get, ['2026-08', '2026-09'])
    return ranges, info


ZEE_AUG = {
    'prices/daily/nse/2026-08.parquet': _prices([
        ('2026-08-20', 'NSE', ZEE_ISIN, 'EQ', 98.0, 104.0, 500000),
        ('2026-08-20', 'NSE', ZEE_ISIN, 'BE', 90.0, 99.0, 0),          # no trades that day: ignored
        ('2026-08-21', 'NSE', ZEE_ISIN, 'EQ', 101.0, 110.0, 400000),
    ]),
    'prices/daily/bse/2026-08.parquet': _prices([('2026-08-20', 'BSE', ZEE_ISIN, 'A', 97.5, 103.0, 20000)]),
}


def _one(real_nse_rows, master, calendar, report, ranges, **change):
    row = dict(_base(real_nse_rows), acqfromDt='2026-08-20', acqtoDt='2026-08-20', intimDt='2026-08-21',
               broadcastDt='24-Aug-2026 18:01:00', beforeSharesNo='6942048', afterSharesNo='7042048',
               buyQuantity='100000', buyValue='10000000')
    row.update(change)
    out = clean_insider(canonical('nse', 'insider_trading', [row]), master, calendar, report, RUN_DATE,
                        price_ranges=ranges)
    return out.iloc[0]


# --- price layer -> day ranges ---------------------------------------------------

def test_day_range_takes_both_exchanges_and_traded_series_only():
    ranges, info = _ranges(ZEE_AUG)
    d = ranges.set_index('date').loc[pd.Timestamp('2026-08-20')]
    assert (d['low'], d['high']) == (97.5, 104.0)   # BSE's low, NSE's high; the untraded BE row ignored
    assert info['months_read'] == 2 and info['last'] == '2026-08-21'
    assert 'prices/daily/nse/2026-09.parquet' in info['months_missing']


def test_unreadable_month_is_listed_not_raised():
    ranges, info = day_range.load({'prices/daily/nse/2026-08.parquet': b'not parquet'}.get, ['2026-08'])
    assert ranges is None and 'prices/daily/nse/2026-08.parquet' in info['months_unreadable']


# --- implied price -----------------------------------------------------------------

def test_price_inside_the_range_is_not_flagged(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0])   # Rs.100 a share
    assert k['price_check'] == 'inside' and (k['day_low'], k['day_high']) == (97.5, 104.0)
    assert k['flags'] == '' and k['marks'] == ''


def test_value_filed_in_lakh_is_put_right_and_the_filed_value_kept(real_nse_rows, master, calendar, report):
    # 28 Nov 2026 (owner: "lots of data is still held instead of finding solutions"): where the corrected price lands inside the
    # day's range the unit error is put right; the filed value stays beside it and the repair is named and marked
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], buyValue='100')  # Rs.100 lakh
    assert k['price_check'] == 'power_of_ten'
    assert k['value'] == 100 * 1e5 and k['value_filed'] == 100 and k['value_repair'] == 'power_of_ten:5'
    assert 'value_off_by_power_of_ten' not in k['flags'] and 'value_repaired' in k['marks'] and k['price'] == 100
    chk = report.data['tables']['insider_trades']['data_checks']['price']
    assert chk['power_of_ten'] == {'5': 1} and chk['repaired'] == {'power_of_ten:5': 1}


def test_quantity_and_value_swapped_are_put_back(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], buyQuantity='10000000', buyValue='100000')
    assert k['price_check'] == 'swapped' and 'quantity_value_swapped' not in k['flags']
    assert (k['quantity'], k['value'], k['value_filed'], k['value_repair']) == (100000, 10000000, 100000, 'swapped')


def test_a_little_outside_is_marked_far_outside_is_held_back(real_nse_rows, master, calendar, report):
    ranges = _ranges(ZEE_AUG)[0]
    near = _one(real_nse_rows, master, calendar, report, ranges, buyValue='11000000')   # Rs.110 vs high 104
    assert near['price_check'] == 'above' and near['marks'] == 'price_outside_day_range'
    assert not near['needs_review']
    far = _one(real_nse_rows, master, calendar, report, ranges, buyValue='6000000')     # Rs.60 vs low 97.5
    assert far['price_check'] == 'far_below' and 'price_far_outside_day_range' in far['flags']
    assert report.data['tables']['insider_trades']['marked'] == {'price_outside_day_range': 1}


def test_trade_over_two_sessions_uses_both(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], acqtoDt='2026-08-21',
             intimDt='2026-08-24', buyValue='10800000')                                   # Rs.108: inside 21 Aug
    assert k['price_check'] == 'inside' and (k['day_low'], k['day_high']) == (97.5, 110.0)


def test_off_market_kinds_are_counted_never_flagged(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], modeOfAcquisition='ESOP',
             buyValue='1000000')                                                          # Rs.10 exercise price
    assert k['kind'] == 'esop' and k['price_check'] == 'face_value' and k['flags'] == ''   # Rs.10: face value, as ESOPs often are
    by_kind = report.data['tables']['insider_trades']['data_checks']['price']['by_kind']
    assert by_kind['esop'] == {'face_value': 1}


def test_unchecked_rows_say_why(real_nse_rows, master, calendar, report):
    ranges = _ranges(ZEE_AUG)[0]
    assert _one(real_nse_rows, master, calendar, report, ranges, acqfromDt='2026-09-02', acqtoDt='2026-09-02',
                intimDt='2026-09-03', broadcastDt='03-Sep-2026 18:00:00')['price_check'] == 'after_price_layer'
    assert _one(real_nse_rows, master, calendar, report, None)['price_check'] == 'no_price_layer'
    # Zee did not trade on 21 Aug in this layer (suspended, or a gap): nothing to compare with.
    gap = {'prices/daily/nse/2026-08.parquet': _prices([('2026-08-20', 'NSE', ZEE_ISIN, 'EQ', 98.0, 104.0, 1),
                                                        ('2026-08-24', 'NSE', ZEE_ISIN, 'EQ', 98.0, 104.0, 1)])}
    assert _one(real_nse_rows, master, calendar, report, _ranges(gap)[0], acqfromDt='2026-08-21',
                acqtoDt='2026-08-21', intimDt='2026-08-24')['price_check'] == 'no_print'


# --- holdings arithmetic ------------------------------------------------------------

def test_buy_that_lowers_the_holding_is_held_back(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, None, beforeSharesNo='7042048', afterSharesNo='6942048')
    assert k['holding_check'] == 'against_side'
    assert 'holding_moves_against_side' in k['flags'] and 'holding_change_differs_from_quantity' not in k['flags']


def test_holding_change_of_the_wrong_size_is_held_back(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, None, afterSharesNo='7142048')
    assert k['holding_check'] == 'differs' and 'holding_change_differs_from_quantity' in k['flags']


def test_real_filings_all_match(real_nse_rows, master, calendar, report):
    out = clean_insider(canonical('nse', 'insider_trading', real_nse_rows), master, calendar, report, RUN_DATE)
    moved = out[out['holding_check'] != 'not_applicable']
    assert len(moved) and set(moved['holding_check']) == {'match'}
    assert not out['flags'].str.contains('against_side|disclosed_before|power_of_ten').any()


# --- disclosure dates ---------------------------------------------------------------

def test_disclosed_before_the_trade(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, None, intimDt='2026-08-19')
    assert 'disclosed_before_trade' in k['flags'] and 'dates_out_of_order' not in k['flags']


def test_disclosure_dated_in_the_future(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, None, intimDt='2036-02-03')   # as Premier Polyfilm filed
    assert 'disclosure_dated_in_future' in k['flags'] and k['needs_review']


# --- holding-only disclosures -------------------------------------------------------

def test_holding_only_disclosure_is_not_a_trade(real_nse_rows, master, calendar, report):
    # On appointment: no shares, no value, holding unchanged; NSE's parser
    # files the empty transaction type as 'Acquisition'.
    k = _one(real_nse_rows, master, calendar, report, None, buyQuantity='', buyValue='', afterSharesNo='6942048',
             transactionType='Acquisition', modeOfAcquisition='Market Purchase')
    assert k['kind'] == 'holding_only' and not k['is_market'] and k['side'] is None
    assert k['flags'] == ''
    assert signals.eligible(pd.DataFrame([k])).empty
    ho = report.data['tables']['insider_trades']['data_checks']['holding_only']
    assert ho['count'] == 1 and ho['filed_as'] == {'market': 1}


def test_market_trade_with_no_quantity_but_a_moved_holding_is_held_back(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], buyQuantity='', buyValue='')
    assert k['kind'] == 'market' and 'missing_quantity' in k['flags']
    assert k['price_check'] == 'no_price'


def test_pledge_with_no_quantity_keeps_its_kind(real_nse_rows, master, calendar, report):
    k = _one(real_nse_rows, master, calendar, report, None, buyQuantity='', buyValue='', afterSharesNo='6942048',
             modeOfAcquisition='Pledge Creation', transactionType='Pledge Creation')
    assert k['kind'] == 'pledge_create'


# --- pipeline -------------------------------------------------------------------------

def test_pipeline_notes_a_missing_price_layer(real_nse_rows):
    from insiders_clean.calendar import seed_state
    from insiders_clean.pipeline import run
    _, rep = run({('nse', 'insider_trading'): canonical('nse', 'insider_trading', real_nse_rows[:3])},
                 RUN_DATE, seed_state())
    assert any('price check not run' in n for n in rep['notes'])
    assert rep['tables']['insider_trades']['data_checks']['price']['price_layer'] is False


# --- Data page ------------------------------------------------------------------------

def test_data_page_shows_the_checks(real_nse_rows, master, calendar, report, tmp_path, monkeypatch, request):
    import json

    from streamlit.testing.v1 import AppTest
    from test_ui_pages import APP_PATHS
    _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], buyValue='100')
    rep = dict(report.data, price_layer={'first': '2026-08-20', 'last': '2026-08-21'})
    (tmp_path / 'clean').mkdir()
    (tmp_path / 'clean' / 'report_local.json').write_text(json.dumps(rep, default=str))
    (tmp_path / 'clean' / 'latest.json').write_text(json.dumps({'date': RUN_DATE, 'report': 'local'}))
    (tmp_path / 'clean' / 'reports').mkdir()
    zero = {'moves': 0, 'companies': 0}
    (tmp_path / 'clean' / 'reports' / 'price_jumps.json').write_text(json.dumps({
        'start': '2025-10-08', 'by_status': {'unexplained': {'moves': 3, 'companies': 2}},
        'in_universe': {'made_by_adjustment': zero, 'unexplained': {'moves': 2, 'companies': 1},
                        'adjusted': {'moves': 5, 'companies': 5}},
        'rows': [{'symbol': 'ZZJUMP', 'isin': 'INE000Z01011', 'date': '2026-03-02', 'adj_move': -0.55,
                  'status': 'unexplained', 'in_universe': True}]}))
    monkeypatch.setenv('INSIDERS_LOCAL_DATA', str(tmp_path))
    import streamlit as st
    st.cache_data.clear()   # the site's readers cache by table name; never leak this folder to other tests
    st.cache_resource.clear()   # nor the page context built from them (screens/ctx.py)
    request.addfinalizer(st.cache_data.clear)
    request.addfinalizer(st.cache_resource.clear)
    at = AppTest.from_string(APP_PATHS + """
from ui import theme
theme.inject()
from screens import data_status
data_status.render()
""", default_timeout=60)
    at.run()
    assert not at.exception, at.exception[0].value
    html = ' '.join(str(getattr(e, 'body', '')) for e in at.get('html'))
    assert 'Implied price inside the day' in html and '1 off by a power of ten' in html
    assert 'Holding-only disclosures' in html
    assert 'one-day moves of 40% or more' in html and 'ZZJUMP' in html and '-55%' in html
    assert 'split, bonus or demerger, adjusted' in html and 'made by our adjustment' not in html


def test_value_filed_as_price_is_put_right_and_face_value_is_still_held(real_nse_rows, master, calendar, report):
    # From the 12 Oct diagnostic: the price of one share typed into the value field (put right: shares x that price), and shares
    # valued at face value (no price to put in: still held)
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], buyValue='101', buyQuantity='1200')  # one share's price
    assert k['price_check'] == 'value_is_price' and 'value_filed_as_price_per_share' not in k['flags']
    assert (k['value'], k['value_filed'], k['value_repair'], k['price']) == (121200, 101, 'value_is_price', 101)
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], buyValue='1000000')  # Rs.10 a share, market trade
    assert k['price_check'] == 'face_value' and 'valued_at_face_value' in k['flags'] and k['value_repair'] is None or pd.isna(k['value_repair'])


def test_repair_only_touches_market_trades_the_check_named():
    from insiders_clean import day_range
    chk = pd.Series(['power_of_ten', 'power_of_ten', 'value_is_price', 'swapped', 'inside', 'face_value'])
    unit = pd.Series([5, -2, pd.NA, pd.NA, pd.NA, pd.NA], dtype='Int64')
    out = day_range.repair(pd.Series([100, 12345, 50, 100000, 7, 9]), pd.Series([1000, 10, 20, 10000000, 3, 4]), chk, unit,
                           [True, True, True, True, True, True])
    assert list(out['how'].fillna('-')) == ['power_of_ten:5', 'power_of_ten:-2', 'value_is_price', 'swapped', '-', '-']
    assert list(out['value'][:4]) == [100 * 1e5, 12345 * 1e-2, 1000.0, 10000000.0] and out['quantity'][3] == 100000
    # a trade that is not a market trade is never touched, whatever the check says
    out = day_range.repair(pd.Series([100]), pd.Series([1000]), pd.Series(['power_of_ten']), pd.Series([5], dtype='Int64'), [False])
    assert out['how'].isna().all() and out['value'][0] == 100


def test_a_company_the_symbol_cannot_find_is_found_by_its_unique_name():
    # 28 Nov 2026 (owner: held data is to be solved): the last resort is an exact name, once "Limited" and punctuation are set aside,
    # and only when it belongs to one listed company
    from insiders_clean.securities import SecurityMaster, norm_name
    nse = pd.DataFrame({'isin': ['INE000A01011', 'INE000B01011', 'INE000C01011'], 'nse_symbol': ['ALPHA', 'BETATWO', 'BETAONE'],
                        'name': ['Alpha Industries Limited', 'Beta Corp Limited', 'Beta Corp. Ltd']})
    m = SecurityMaster(nse_list=nse)
    assert norm_name('Alpha Industries Ltd.') == norm_name('ALPHA INDUSTRIES LIMITED') == 'alpha industries'
    assert m.resolve('nse', 'OLDSYM', name='ALPHA INDUSTRIES LTD') == ('INE000A01011', 'name')
    assert m.resolve('nse', 'BETAXX', name='Beta Corp Limited') == (None, 'unmatched')      # two companies share that name: never a guess
    assert m.resolve('nse', 'NOSUCH', name='Short') == (None, 'unmatched')                    # too short to identify anything
    assert m.resolve('nse', 'ALPHA', name='Beta Corp Limited') == ('INE000A01011', 'symbol')  # the symbol still wins


def test_plain_shares_are_the_companys_shares_and_other_instruments_are_not():
    from insiders_clean.insider import _is_equity_type
    st = pd.Series(['equity shares', 'shares', 'ordinary shares', 'stock', 'preference shares', 'convertible warrants',
                    'any other instrument', 'adr', 'convertible debentures', 'units of mutual fund', 'fccb', 'futures'])
    assert list(_is_equity_type(st)) == [True, True, True, True, False, False, False, False, False, False, False, False]


def test_two_readable_modes_are_mapped_and_a_blank_mode_has_its_own_flag(real_nse_rows, master, calendar, report):
    # 28 Nov 2026, from the live filings: 148 of the 155 "mode not stated" had no mode at all; the other 7 were two readable modes
    from insiders_clean.insider import classify_mode
    assert classify_mode('Non Disposal Undertaking') == 'pledge_create' and classify_mode('Beneficiary from Trusts') == 'transmission'
    assert classify_mode('Market Purchase') == 'market' and classify_mode('Trust deed amendment') == 'unrecognised'
    assert classify_mode('') == 'missing' and classify_mode('NA') == 'missing'
    k = _one(real_nse_rows, master, calendar, report, _ranges(ZEE_AUG)[0], modeOfAcquisition='')
    assert 'mode_not_filed' in k['flags'] and 'unrecognised_mode' not in k['flags']
    from screens import data_status
    assert data_status.REASONS['mode_not_filed'] == 'Mode not filed' and 'not_equity_shares' in data_status.BY_DESIGN


def test_which_instruments_are_dropped_and_which_kept():
    import pandas as pd
    from insiders_clean.insider import _USELESS_INSTRUMENT, _is_equity_type
    st = pd.Series(['adr/gdr/fccb', 'debentures', 'convertible debenture', 'units', 'derivative', 'government security', 'warrants', 'warrant',
                    'any other instrument', 'preference shares', 'equity shares', 'shares'])
    drop = st.str.contains(_USELESS_INSTRUMENT, regex=True) & ~_is_equity_type(st)
    assert list(drop) == [True, True, True, True, True, True, False, False, False, False, False, False]


def test_the_pipeline_drops_held_and_esop_rows_and_counts_them(real_nse_rows, master, calendar, report):
    # Owner, 29 Nov 2026: "drop the 1,358 remaining items" and the ESOP exercises. A held row (any flag) or an ESOP exercise is not in the clean
    # table; counted by reason; with drop_held off (the page tests) they stay.
    from insiders_clean.insider import clean_insider
    from insiders_clean.report import Report
    rows = [dict(_base(real_nse_rows), acqfromDt='2026-08-20', acqtoDt='2026-08-20', intimDt='2026-08-21', broadcastDt='24-Aug-2026 18:01:00',
                 beforeSharesNo='6942048', afterSharesNo=str(6942048 + q), buyQuantity=str(q), buyValue=str(q * 100), appId=a, acqName=n, **ch)
            for a, q, n, ch in (('1', 100000, 'Person One', {}), ('2', 110000, 'Person Two', {'modeOfAcquisition': ''}),
                                ('3', 120000, 'Person Three', {'modeOfAcquisition': 'ESOS'}))]
    raw = canonical('nse', 'insider_trading', rows)
    kept = clean_insider(raw, master, calendar, Report(RUN_DATE), RUN_DATE, price_ranges=_ranges(ZEE_AUG)[0], drop_held=False)
    rep = Report(RUN_DATE)
    dropped = clean_insider(raw, master, calendar, rep, RUN_DATE, price_ranges=_ranges(ZEE_AUG)[0], drop_held=True)
    assert len(kept) == 3 and len(dropped) == 1 and dropped['flags'].iloc[0] == '' and dropped['kind'].iloc[0] != 'esop'
    removed = rep.data['tables']['insider_trades']['removed']
    assert removed['held_mode_not_filed']['count'] == 1 and removed['esop_exercise']['count'] == 1
    assert 'flagged' not in rep.data['tables']['insider_trades'] or not rep.data['tables']['insider_trades']['flagged']


def test_a_government_sale_valued_at_face_value_stays_without_its_rupees(real_nse_rows, master, calendar, report):
    # 24 Dec 2026: read as an offer for sale before the checks ran, five rows (Bank of Maharashtra: shares x Rs 10) skipped them
    # and reached the site with a wrong value. The checks run on it as on any market trade; the sale stays, its value does not.
    gov = dict(modeOfAcquisition='Market Sale', acqName='President of India', personCategory='Promoters', transactionType='Disposal',
               beforeSharesNo='7042048', afterSharesNo='6942048', buyQuantity='', buyValue='', sellquantity='100000')
    ranges = _ranges(ZEE_AUG)[0]
    ok = _one(real_nse_rows, master, calendar, report, ranges, **gov, sellValue='10000000')
    face = _one(real_nse_rows, master, calendar, report, ranges, **gov, sellValue='1000000')
    for k in (ok, face):
        assert k['kind'] == 'offer_for_sale' and not k['is_market'] and k['flags'] == '', k.to_dict()
    assert ok['marks'] == 'government_offer_for_sale' and ok['value'] == 10000000
    assert face['marks'] == 'government_offer_for_sale,value_at_face_value_left_out' and face['quantity'] == 100000
    assert pd.isna(face['value']) and pd.isna(face['price']) and pd.isna(face['pct_of_mcap']) and pd.isna(face['signed_value'])
    assert face['value_filed'] == 1000000
    assert report.data['tables']['insider_trades']['government_offers_for_sale']['examples'][0]['value_cr'] is None
    assert signals.government_sales(pd.DataFrame([face])).empty   # no rupees, so no Ideas card
    own = _one(real_nse_rows, master, calendar, report, ranges, **{**gov, 'acqName': 'A Promoter'}, sellValue='1000000')
    assert own['flags'] == 'valued_at_face_value'                 # anyone else's is held back as before


def test_a_filing_whose_value_was_corrected_later_is_one_trade(real_nse_rows, master, calendar, report):
    """NPST, 25 Jun 2026: the price typed as the value on 1 July, the right value on 16 September; two buys were counted."""
    row = dict(_base(real_nse_rows), acqfromDt='2026-08-20', acqtoDt='2026-08-20', intimDt='2026-08-21', beforeSharesNo='6942048', afterSharesNo='6943248',
               buyQuantity='1200')
    a = dict(row, buyValue='101', broadcastDt='24-Aug-2026 18:01:00', appId='1644')
    b = dict(row, buyValue='121200', broadcastDt='01-Sep-2026 18:01:00', appId='3342')
    out = clean_insider(canonical('nse', 'insider_trading', [a, b]), master, calendar, report, RUN_DATE, price_ranges=_ranges(ZEE_AUG)[0])
    assert out['app_id'].tolist() == ['3342'] and out['value'].tolist() == [121200]
    c = dict(b, buyValue='121200', beforeSharesNo='6943248', afterSharesNo='6944448')      # the next lot of the same size: its own trade
    out = clean_insider(canonical('nse', 'insider_trading', [a, c]), master, calendar, report, RUN_DATE, price_ranges=_ranges(ZEE_AUG)[0])
    assert len(out) == 2


def test_a_trade_before_a_new_isin_is_checked_against_the_old_ones_prints():
    r = pd.DataFrame({'isin': ['INE0B9K01025', 'INE0B9K01033', 'INE0B9K07014'], 'date': pd.to_datetime(['2026-06-25', '2026-10-16', '2026-06-25']),
                      'low': [309.0, 60.0, 990.0], 'high': [325.0, 65.0, 999.0]})
    d = pd.DataFrame({'isin': ['INE0B9K01033', 'INE0B9K01033', None], 'f': pd.to_datetime(['2026-06-25', '2026-10-16', '2026-06-25'])})
    out = day_range.attach(d, r, 'isin', 'f', 'f')
    assert out['range_status'].tolist() == ['ok', 'ok', 'no_isin']
    assert out['day_low'].tolist()[:2] == [309.0, 60.0] and out['day_high'].tolist()[:2] == [325.0, 65.0]
    two = pd.DataFrame({'isin': ['INE0B9K01033', 'INE0B9K01041'], 'f': pd.to_datetime(['2026-06-25'] * 2)})   # which one is it: left alone
    assert day_range.attach(two, r, 'isin', 'f', 'f')['range_status'].tolist() == ['no_print', 'no_print']
