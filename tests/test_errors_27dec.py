"""The faults found in the live site on 27 Dec 2026 (docs/TODO.md), each on a case shaped like the filing that showed it."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from collectors.nse_events import parsers
from insiders_clean import bse_events, cards, ideas, market_cap, mf_holdings, public_holders, results, sast
from tests.test_cards import SUMMARY, prices, tr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))
REF = pd.Timestamp('2026-12-26')


def test_a_deals_share_of_the_company_is_shares_over_shares_not_rupees_over_market_cap():
    # Raghav Productivity: 3.23% of the shares sold at 1,720 against a close of 2,000
    at = pd.DataFrame({'market_cap_at_trade': [2000 * 1e6, 2000 * 1e6, 2000 * 1e6], 'shares_at_trade': [1e6, None, 1e6]})
    q = pd.Series([32300.0, 32300.0, 323000.0])
    v = pd.Series([32300 * 1720.0] * 3)
    out = market_cap.share_of_company(q, v, at)
    assert round(out[0], 2) == 3.23
    assert round(out[1], 2) == 2.78          # no share count: rupees over market cap, as before
    assert round(out[2], 2) == 2.78          # a quantity whose price is a tenth of the close is not trusted


def _book(amc, month, key, rows):
    return pd.DataFrame([{'amc': amc, 'month': month, 'scheme_key': key, 'scheme': key.title(), 'isin': i, 'name': i,
                          'shares': s, 'value_lakh': s * p / 1e5, 'passive': False} for i, s, p in rows])


A = [(f'INE{i:03d}A01010', 1000 + 10 * i, 100.0 + i) for i in range(12)]
B = [(f'INE{i:03d}A01010', 9000 - 300 * i, 100.0 + i) for i in range(12)]


def test_a_renamed_scheme_is_one_scheme_and_a_new_one_is_not():
    nov = [(i, s + (40 if n == 0 else 0), p) for n, (i, s, p) in enumerate(A)]
    sc = pd.concat([_book('hsbc', '2026-10', 'hemidf', A), _book('hsbc', '2026-10', 'heqf', B),
                    _book('hsbc', '2026-11', 'midcap', nov), _book('hsbc', '2026-11', 'flexicap', B),
                    _book('hsbc', '2026-11', 'brand new', [(i, 5, p) for i, _, p in A[:8]])], ignore_index=True)
    out, names = mf_holdings.join_renamed(sc)
    assert names == {('hsbc', 'hemidf'): 'midcap', ('hsbc', 'heqf'): 'flexicap'}
    ch = mf_holdings.scheme_changes(out[out['month'] == '2026-11'], out[out['month'] == '2026-10'])
    mid = ch[ch['scheme_key'] == 'midcap']
    assert set(mid['scheme_seen']) == {'both'} and mid['change'].sum() == 40
    assert set(ch.loc[ch['scheme_key'] == 'brand new', 'scheme_seen']) == {'end_only'}
    assert set(out.loc[out['scheme_key'] == 'midcap', 'scheme']) == {'Midcap'}     # the latest name on every month


def test_names_present_in_the_same_month_or_in_another_house_are_never_joined():
    sc = pd.concat([_book('x', '2026-09', 'a', A), _book('x', '2026-10', 'b', A), _book('x', '2026-10', 'c', B),
                    _book('x', '2026-11', 'a', A), _book('y', '2026-10', 'd', A)], ignore_index=True)
    _, names = mf_holdings.join_renamed(sc)
    assert not any(k[0] == 'y' for k in names)
    joined = [names.get(('x', k), k) for k in ('a', 'b')]
    assert joined[0] == joined[1]            # a -> b -> a: one scheme whose name changed and changed back
    both = pd.concat([_book('x', '2026-10', 'a', A), _book('x', '2026-11', 'a', A), _book('x', '2026-11', 'b', A)])
    assert mf_holdings.join_renamed(both)[1] == {}


def test_a_split_between_the_two_files_does_not_hide_a_rename():
    f = pd.DataFrame({'isin': [i for i, _, _ in A], 'factor': 10.0})
    sc = pd.concat([_book('x', '2026-10', 'old', A), _book('x', '2026-11', 'new', [(i, s * 10, p / 10) for i, s, p in A])], ignore_index=True)
    assert mf_holdings.join_renamed(sc, {'2026-11': f})[1] == {('x', 'old'): 'new'}


def test_one_holder_spelled_scheme_and_schemes_is_one_holder():
    assert public_holders.holder_key('SBI Focused Equity Fund Various Scheme') == public_holders.holder_key('SBI Focused Equity Fund Various Schemes')


def _sast(**k):
    row = {'symbol': 'VEDPOWER', 'acquirer_name': 'X', 'mode': 'Others', 'is_promoter': False, 'shares_acquired': None, 'shares_sold': None,
           'shares_traded': None, 'pct_acquired': None, 'pct_after': None, 'pct_sold': None}
    return {**row, **k}


def test_a_lender_that_files_the_trustees_block_is_not_a_buyer_and_a_fund_is_not_a_promoter():
    df = pd.DataFrame([
        _sast(acquirer_name='GLAS Trust Company Security Trustee', shares_acquired=2204724753, pct_acquired=56.4, pct_after=56.4),
        _sast(acquirer_name='Power Finance Corporation Limited', shares_acquired=2204724753, pct_acquired=56.4, pct_after=56.4),
        _sast(symbol='MARUTI', acquirer_name='ICICI Prudential Mutual Fund', is_promoter=True, mode='Open Market', shares_sold=6320000, pct_sold=2.01, pct_after=3.01),
        _sast(symbol='OK', acquirer_name='Some Investor LLP', mode='Open Market', shares_acquired=1000000, pct_acquired=5.5, pct_after=5.5),
        # a real buyer who pledged the very shares it bought (Bliss GVS, Oct 2026)
        _sast(symbol='BLISSGVS', acquirer_name='Anupam Rasayan India Ltd', shares_acquired=50984595, pct_acquired=47.95, pct_after=47.95),
        _sast(symbol='BLISSGVS', acquirer_name='Catalyst Trusteeship Ltd', shares_acquired=50984595, pct_acquired=47.95, pct_after=47.95)])
    out, _ = sast.hold_back(df)
    assert list(out['held_back_reason'].notna()) == [True, True, False, False, False, True]
    assert not out['is_promoter'].astype(bool)[2] and out['promoter_as_filed'][2]


def test_one_stake_change_filed_under_two_spellings_is_one_row():
    base = {c: None for c in parsers.SAST_SAME} | {'symbol': 'NIRAJ', 'action': 'BUY', 'shares_traded': 12780000.0}
    df = pd.DataFrame([{**base, 'acquirer_id': 'chopra-gulshan-v', 'broadcast_ts': '2026-12-08'},
                       {**base, 'acquirer_id': 'chopra-gulshan', 'broadcast_ts': '2026-12-09'},
                       {**base, 'acquirer_id': 'bylan-niraj', 'broadcast_ts': '2026-12-09'}])
    out, dropped = parsers.drop_sast_refilings(df)
    assert dropped == 1 and set(out['acquirer_id']) == {'chopra-gulshan', 'bylan-niraj'}


def _onix():
    t = [tr('INE_ONX', 'ONIXSOLAR', 'Onix Renewable', 'promoter', 'SELL', 746000, 375.1, '2026-10-13'),
         tr('INE_ONX', 'ONIXSOLAR', 'Onix Renewable', 'promoter', 'SELL', 459171, 298.0, '2026-11-15'),
         tr('INE_ONX', 'ONIXSOLAR', 'Onix Renewable', 'promoter', 'BUY', 915000, 315.4, '2026-12-21')]
    d = [('2026-10-13', 'Abhishek Kamdar HUF', 'BUY', 871264), ('2026-12-21', 'Abhishek Kamdar HUF', 'SELL', 601948),
         ('2026-12-21', 'Abhishek Kamdar', 'SELL', 315516), ('2026-12-21', 'A Desk LLP', 'SELL', 900000)]
    deals = pd.DataFrame([{'isin': 'INE_ONX', 'company': 'Onix', 'nse_symbol': 'ONIXSOLAR', 'client_name': n, 'client_id': n, 'client_type': 'individual',
                           'side': s, 'quantity': q, 'value': q * 315.0, 'date': pd.Timestamp(day), 'pct_of_mcap': 0.5, 'market_cap': 1200e7,
                           'is_primary': True, 'client_is_market_maker': n == 'A Desk LLP', 'client_is_promoter': False} for day, n, s, q in d])
    return pd.DataFrame(t), deals


def test_an_owner_who_sold_more_before_is_said_to_and_back_and_forth_with_one_client_is_avoided():
    t, deals = _onix()
    r = ideas.decisions(t, REF, 'BUY', days=30).iloc[0]
    assert r['before_other_shares'] == 746000 + 459171 and r['before_same_shares'] == 0
    px = prices([('INE_ONX', 'ONIXSOLAR', 319.0, 1110.0, 1200e7, 5e7)])
    c = cards.build(t, REF, prices=px, summary=SUMMARY).iloc[0]
    assert c['verdict'] == 'research' and 'net seller over a longer look' in c['open']
    c = cards.build(t, REF, prices=px, summary=SUMMARY, deals=deals).iloc[0]
    assert c['verdict'] == 'avoid' and 'back and forth' in c['open'] and 'Kamdar' in c['open']
    assert cards.back_and_forth(t, deals[deals['side'] == 'SELL'], REF, ['INE_ONX']) == {}     # one way only is not a round trip


def _hist(isin, closes, end='2026-12-24'):
    d = pd.bdate_range(end=end, periods=len(closes))
    return pd.DataFrame({'isin': isin, 'date': d, 'close': closes})


def test_a_sharp_fall_sends_a_buy_to_research_and_a_recovered_one_does_not():
    assert round(cards.sharp_fall(_hist('A', [100.0] * 20 + [99, 88, 73]))['A'][0]) == -27
    assert cards.sharp_fall(_hist('A', [100.0] * 20 + [80, 95, 99])) == {}
    assert cards.sharp_fall(_hist('A', [100.0 - i for i in range(23)])) == {}        # a slow slide is not a sharp fall
    t = pd.DataFrame([tr('INE_AR', 'ARCAP', 'Owner', 'promoter', 'BUY', 800000, 100.0, '2026-12-20')])
    px = prices([('INE_AR', 'ARCAP', 73.0, 120.0, 1200e7, 5e7)])
    c = cards.build(t, REF, prices=px, summary=SUMMARY, history=_hist('INE_AR', [100.0] * 300 + [99, 88, 73])).iloc[0]
    assert c['verdict'] == 'research' and 'fell 27% within 5 sessions' in c['open'] and ('fell 27%', 'dn') in c['chips']
    assert 'first in 12 months' in c['label']
    new = cards.build(t, REF, prices=px, summary=SUMMARY, history=_hist('INE_AR', [100.0] * 60)).iloc[0]
    assert 'first in the 3 months of prices on file' in new['label']


def test_a_pledge_filing_we_list_and_have_not_read_is_said():
    listed = pd.DataFrame([{'isin': 'V', 'nse_symbol': 'VARMORA', 'broadcast_date': '2026-12-22'}, {'isin': 'V', 'nse_symbol': 'VARMORA', 'broadcast_date': '2026-12-26'},
                           {'isin': 'H', 'nse_symbol': 'HCG', 'broadcast_date': '2026-12-24'}, {'isin': 'Q', 'nse_symbol': 'Q', 'broadcast_date': '2026-12-01'}])
    trades = pd.DataFrame([{'isin': 'H', 'kind': 'pledge_create', 'broadcast_date': '2026-12-23'}])
    nse = pd.DataFrame([{'symbol': 'Q', 'broadcast_date': '2026-12-03'}])
    out = bse_events.unread_pledges(listed, nse, trades, REF)
    assert out == {'V': pd.Timestamp('2026-12-26')}          # HCG's is read from the insider filing, Q's from NSE's feed
    from screens import company_glance as cg
    f = cg.red_flags(0.0, [], [], pledge_unread='26 Dec')[0]
    assert f.level == 'warn' and '26 Dec on BSE is listed, not read' in f.text


def test_a_founder_filed_as_director_counts_with_the_owners():
    from screens import company_glance as cg
    e = pd.DataFrame([{'seen': REF, 'side': 'BUY', 'value': 5e7, 'person_role': 'director', 'person_id': 'rgc', 'promoter_group_id': 'pg1'},
                      {'seen': REF, 'side': 'BUY', 'value': 1e7, 'person_role': 'director', 'person_id': 'x', 'promoter_group_id': None}])
    assert cg.insider_flow(e, REF)['promoter_net'] == 5e7


def test_an_old_quarter_filed_again_is_told_from_a_new_one():
    df = pd.DataFrame({'period_end': ['2025-09-30'] * 2 + ['2026-09-30'], 'consolidated': ['Consolidated'] * 3,
                       'broadcast_at': ['2025-10-27T10:00:00Z', '2026-11-18T10:00:00Z', '2026-10-28T10:00:00Z']})
    first = results.first_filings(df)
    assert results.refiled(first[('2025-09-30', 'consolidated')], df['broadcast_at'][1])
    assert not results.refiled(first[('2026-09-30', 'consolidated')], df['broadcast_at'][2])


def test_the_headline_word_is_as_strong_as_the_number():
    from screens import proto
    assert [proto.share_word(x) for x in (0.97, 0.75, 0.55, 0.88)] == ['nearly all', 'about three quarters', 'more than half', 'about nine tenths']
