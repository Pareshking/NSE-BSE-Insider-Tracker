"""Insider-trade cleaning, mostly on real NSE filings (see conftest.py)."""
from __future__ import annotations

from datetime import date

import pandas as pd
from conftest import RUN_DATE, canonical

from insiders_clean.insider import classify_mode, classify_role, clean_insider, side_of


def run(rows, master, calendar, report, exchange='nse'):
    return clean_insider(canonical(exchange, 'insider_trading', rows), master, calendar, report, RUN_DATE)


def only(df, **eq):
    m = pd.Series(True, index=df.index)
    for k, v in eq.items():
        m &= df[k] == v
    return df[m]


# --- 1. Kesoram: the +157,313% "stake change" on the live site ---------------

def test_kesoram_is_off_market_and_never_a_market_buy(real_nse_rows, master, calendar, report):
    rows = [r for r in real_nse_rows if r['symbol'] == 'KESORAMIND']
    out = run(rows, master, calendar, report)
    k = out.iloc[0]
    assert k['mode_raw'] == 'Off Market'
    assert k['kind'] == 'off_market' and not k['is_market']
    assert k['person_role'] == 'promoter'
    assert k['company'] == 'Kesoram Industries'
    assert k['holding_before'] == 84525 and k['holding_after'] == 133053804


def test_same_jump_filed_as_market_purchase_is_held_back(real_nse_rows, master, calendar, report):
    row = dict(next(r for r in real_nse_rows if r['symbol'] == 'KESORAMIND'), modeOfAcquisition='Market Purchase')
    k = run([row], master, calendar, report).iloc[0]
    assert k['is_market']
    assert 'holding_jump_on_market_trade' in k['flags'] and k['needs_review']


# --- 2. Prakash Steelage: the same gift filed twice ---------------------------

def test_prakash_steelage_repeat_filings_removed(real_nse_rows, master, calendar, report):
    rows = [r for r in real_nse_rows if r['symbol'] == 'PRAKASHSTL']
    assert len(rows) == 4  # appIds 3135, 3136, 3138, 3139
    out = run(rows, master, calendar, report)
    assert len(out) == 2
    assert report.data['tables']['insider_trades']['removed']['repeat_filing']['count'] == 2
    seth = only(out, person_name='Dheliben Mafatlal Seth').iloc[0]
    assert seth['app_id'] == '3138'  # the later broadcast is kept
    assert seth['kind'] == 'gift' and not seth['is_market']
    # A gift is legitimately filed at zero value: not flagged.
    assert 'missing_or_zero_value' not in seth['flags']


# --- Zee: the live site's top "open-market promoter buy" ----------------------

def test_zee_promoter_allotment_is_preferential_not_market(real_nse_rows, master, calendar, report):
    out = run([r for r in real_nse_rows if r['symbol'] == 'ZEEL'], master, calendar, report)
    sunbright = out[out['person_name'].str.startswith('Sunbright')]
    assert len(sunbright) == 2
    assert set(sunbright['kind']) == {'preferential'} and not sunbright['is_market'].any()
    # Together exactly the Rs.735.55 Cr the live site ranked as open-market buying.
    assert round(sunbright['value'].sum() / 1e7, 2) == 735.55
    goenka = only(out, person_name='Shreyasi Goenka').iloc[0]
    assert goenka['is_market'] and goenka['side'] == 'BUY' and goenka['person_role'] == 'immediate_relative'


# --- Corrected re-filing without prevAppId (HCL Tech 3082 -> 3119) ------------

def test_corrected_refiling_replaces_original(real_nse_rows, master, calendar, report):
    rows = [r for r in real_nse_rows if r['appId'] in ('3082', '3119')]
    out = run(rows, master, calendar, report)
    assert set(out['app_id']) == {'3119'}
    removed = report.data['tables']['insider_trades']['removed']
    assert removed['corrected_refiling']['count'] == 2   # the two 'Market Purchase' sales
    assert removed['repeat_filing']['count'] == 1        # the identical ESOS line
    sales = only(out, kind='market')
    assert set(sales['mode_raw']) == {'Market Sale'} and set(sales['side']) == {'SELL'}


def test_mode_contradicting_type_keeps_type_and_is_flagged(real_nse_rows, master, calendar, report):
    row = next(r for r in real_nse_rows if r['appId'] == '2894' and r['modeOfAcquisition'] == 'Market Purchase')
    k = run([row], master, calendar, report).iloc[0]
    assert k['side'] == 'SELL'  # holding 37,894 -> 37,104
    assert 'mode_contradicts_side' not in k['flags']   # the holdings confirm the sale: one wrong word does not hide it (Rs 275 Cr of trades were, 1 Jan 2027)
    row = {**row, 'afterSharesNo': ''}   # nothing says which word is right
    assert 'mode_contradicts_side' in run([row], master, calendar, report).iloc[0]['flags']


# --- Truncated names: one promoter, two spellings -----------------------------

def test_truncated_promoter_names_merge(real_nse_rows, master, calendar, report):
    rows = [r for r in real_nse_rows if r['acqName'].replace('\n', ' ').startswith('Vama Sundari')]
    assert len({r['acqName'] for r in rows}) >= 2
    out = run(rows, master, calendar, report)
    assert out['person_id'].nunique() == 1
    assert out['person_name'].iloc[0].startswith('Vama Sundari Investments (Del')


# --- Disclosure deadlines in trading sessions ---------------------------------

def test_friday_trade_told_on_monday_is_on_time(real_nse_rows, master, calendar, report):
    row = next(r for r in real_nse_rows if r['appId'] == '2793')  # traded Fri 28 Aug, told Mon 31 Aug
    k = run([row], master, calendar, report).iloc[0]
    assert k['insider_to_company_sessions'] == 1 and not k['insider_filed_late']
    assert k['company_to_exchange_sessions'] == 1 and not k['company_filed_late']


def test_six_week_old_trade_is_late(real_nse_rows, master, calendar, report):
    row = next(r for r in real_nse_rows if r['appId'] == '2894' and r['acqtoDt'] == '2026-07-20')
    k = run([row], master, calendar, report).iloc[0]
    assert k['insider_filed_late'] and k['insider_to_company_sessions'] > 20


def test_lateness_unknown_past_calendar(real_nse_rows, master, calendar, report):
    row = dict(real_nse_rows[0], acqtoDt='2026-10-05', intimDt='2026-10-07')
    k = run([row], master, calendar, report).iloc[0]
    assert pd.isna(k['insider_filed_late'])


# --- small units ---------------------------------------------------------------

def test_mode_vocabulary():
    assert classify_mode('Market Purchase') == 'market'
    assert classify_mode('Market Sale') == 'market'
    assert classify_mode('Off Market') == 'off_market'
    assert classify_mode('ESOS') == 'esop'
    assert classify_mode('Preferential Offer') == 'preferential'
    assert classify_mode('Revokation of Pledge') == 'pledge_revoke'
    assert classify_mode('Invocation of pledge') == 'pledge_invoke'
    assert classify_mode('Inter-se-Transfer') == 'inter_se'
    assert classify_mode('Scheme of Amalgamation') == 'scheme'
    assert classify_mode('Something new') == 'unrecognised'
    assert classify_mode(None) == 'missing'
    assert classify_mode('-') == 'missing'
    assert classify_role('-') == 'missing'


def test_roles_and_sides():
    assert classify_role('Promoter Group') == 'promoter_group'
    assert classify_role('Promoter and Director') == 'promoter'
    assert classify_role('Key Managerial Personnel') == 'kmp'
    assert side_of('Disposal', 'Market Purchase') == 'SELL'
    assert side_of('', 'Market Purchase') == 'BUY'
    assert side_of('Pledge Creation', 'Pledge Creation') is None


def test_dates_parse_both_exchanges():
    from insiders_clean.dates import parse_dates
    got = parse_dates(pd.Series(['2026-08-27', '31-Aug-2026 17:40:12', '03/04/2026',
                                 '2026-08-30T18:30:00.000Z', '', None]))
    assert list(got) == [date(2026, 8, 27), date(2026, 8, 31), date(2026, 4, 3), date(2026, 8, 31), None, None]


# --- calibrated on a year of real filings (May 2025 - Apr 2026) ----------------

def test_pledge_unchanged_holding_is_not_a_mismatch(real_nse_rows, master, calendar, report):
    row = dict(real_nse_rows[0], modeOfAcquisition='Pledge Creation', transactionType='Pledge Creation',
               buyQuantity='4500', sellquantity='', beforeSharesNo='13365', afterSharesNo='13365')
    k = run([row], master, calendar, report).iloc[0]
    assert k['kind'] == 'pledge_create' and k['side'] is None
    assert 'holding_change_differs_from_quantity' not in k['flags']


def test_missing_role_borrowed_from_same_persons_other_filing(real_nse_rows, master, calendar, report):
    base = next(r for r in real_nse_rows if r['symbol'] == 'ZEEL' and r['acqName'] == 'Shreyasi Goenka')
    later = dict(base, personCategory='-', acqfromDt='2026-08-20', acqtoDt='2026-08-20',
                 beforeSharesNo='6942048', afterSharesNo='7042048', buyQuantity='100000', buyValue='10000000')
    out = run([base, later], master, calendar, report)
    filled = out[out['holding_before'] == 6942048].iloc[0]
    assert filled['person_role'] == 'immediate_relative'
    assert filled['person_role_source'] == 'same_person_other_filing'
    assert report.data['tables']['insider_trades']['roles_filled_from_other_filings'] == 1


def test_removal_breakdown_explains_copies(real_nse_rows, master, calendar, report):
    """The cleaning report says, for removed copies, whether the copy was the
    same exchange filing captured twice or a re-filing, and which filed
    fields differ, so a high removal count can be checked from the report."""
    rows = [r for r in real_nse_rows if r['appId'] in ('3135', '3136', '3138', '3139', '3082', '3119')]
    run(rows, master, calendar, report)
    b = report.data['tables']['insider_trades']['removal_breakdown']
    assert b['removed'] == 5 and b['by_exchange'] == {'nse': 5}
    assert b['different_filing_id'] == 5 and b['same_filing_id'] == 0
    assert b['differing_fields']['appId'] == 5
    assert 'broadcastDt' in b['differing_fields']          # re-filed later
    assert 'modeOfAcquisition' in b['differing_fields']    # HCL's correction
    assert len(b['examples']) == 5 and all(e['kept'] != e['removed'] for e in b['examples'])


# --- Phase 1: NSE's revision markers ---------------------------------------------

def test_revision_fields_do_not_change_the_row_id():
    import r2_writer
    row = {'symbol': 'X', 'appId': '1', 'acqName': 'A', 'buyQuantity': '5'}
    with_fields = dict(row, prevAppId='', typeOfSubmission='Original', revisionRemark='')
    assert r2_writer.canonical_event_id('nse', 'insider_trading', row) == \
        r2_writer.canonical_event_id('nse', 'insider_trading', with_fields)
    assert r2_writer.canonical_event_id('nse', 'insider_trading', dict(row, appId='2')) != \
        r2_writer.canonical_event_id('nse', 'insider_trading', row)


def test_collector_row_carries_nse_revision_markers():
    import nse_insider
    filing = {'appId': '9', 'symbol': 'X', 'broadcastDateTime': '01-Oct-2026 16:42:04',
              'prevAppId': '3', 'typeOfSubmission': 'Revision', 'revisionRemark': 'rectify mode'}
    row = nse_insider.to_row({'NameOfThePerson': 'A'}, filing)
    assert (row['prevAppId'], row['typeOfSubmission'], row['revisionRemark']) == ('3', 'Revision', 'rectify mode')
    plain = nse_insider.to_row({'NameOfThePerson': 'A'}, {'appId': '9', 'prevAppId': None})
    assert plain['prevAppId'] == '' and plain['typeOfSubmission'] == ''


def test_revision_with_prev_app_id_replaces_the_original_and_blank_markers_do_nothing(
        real_nse_rows, master, calendar, report):
    base = next(r for r in real_nse_rows if r['symbol'] == 'HCLTECH')
    orig = dict(base, appId='3857', prevAppId='', typeOfSubmission='Original', revisionRemark='')
    rev = dict(base, appId='3999', modeOfAcquisition='Market Sale', prevAppId='3857',
               typeOfSubmission='Revision', revisionRemark='revised solely to rectify the mode')
    out = run([orig, rev], master, calendar, report)
    assert out['app_id'].tolist() == ['3999']
    k = out.iloc[0]
    assert k['prev_app_id'] == '3857' and k['nse_submission_type'] == 'Revision' and 'rectify' in k['nse_revision_remark']
    assert report.data['tables']['insider_trades']['removed']['superseded_by_revision']['count'] == 1
    # rows with a blank appId and blank prevAppId (backfilled history) never supersede each other
    a = dict(base, appId='', prevAppId='', acqName='Person One')
    b = dict(base, appId='', prevAppId='', acqName='Person Two', buyQuantity='1', sellquantity='5')
    rep2 = type(report)('2026-10-07')
    out2 = run([a, b], master, calendar, rep2)
    assert 'superseded_by_revision' not in rep2.data['tables']['insider_trades']['removed']


def test_pledge_released_and_pledged_again_the_same_day_is_a_rollover(real_nse_rows, master, calendar, report):
    """13 Nov 2026: Embassy's promoter group released 9.79 cr pledged shares and pledged 6.79 cr + 3.00 cr again on one
    filing. The day's net change in pledged shares is 0 and the rows are a rollover, not pledge activity."""
    base = dict(real_nse_rows[0], beforeSharesNo='226311492', afterSharesNo='226311492', sellquantity='')
    rows = [dict(base, modeOfAcquisition='Pledge Revoke', transactionType='Pledge Revoke', buyQuantity='97905440'),
            dict(base, modeOfAcquisition='Pledge Creation', transactionType='Pledge Creation', buyQuantity='67905440'),
            dict(base, modeOfAcquisition='Pledge Creation', transactionType='Pledge Creation', buyQuantity='30000000',
                 acqName='OMR Investments LLP')]
    out = run(rows, master, calendar, report)
    p = out[out['kind'].astype(str).str.startswith('pledge')]
    assert len(p) == 3 and (p['pledge_day_net'] == 0).all() and p['pledge_rollover'].all()
