"""Promoter-group members from the shareholding pattern (docs/TODO.md item 21):
the parser on real XBRLs (tests/fixtures/nse_events/shp_members/, fetched from
NSE's archive on 12 Oct 2026 and trimmed to the facts the parsers read, PAN
dropped), the clean table, the link to insider filings, and one decision-maker
per promoter group in clusters and breadth."""
from __future__ import annotations

import io
from datetime import date, datetime, timezone

import pandas as pd
import pytest
from conftest import FIXTURES
from test_archive_and_writer import FakeR2
from test_nse_events import FakeNSE

from collectors.nse_events import parsers
from insiders_clean import promoter_group, signals

SHP = FIXTURES / 'nse_events' / 'shp_members'


def xml(name):
    return (SHP / f'{name}.xml').read_text(encoding='utf-8')


# --- parser --------------------------------------------------------------------

def test_members_add_up_to_the_promoter_total_on_each_filing():
    # taxonomy 2025-10-31 (Jun 2026) and 2025-05-31 (MOTILALOFS, Jun 2025)
    for name, n in (('ASIANPAINT_2026Q2', 117), ('ADANIENT_2026Q2', 21), ('COALINDIA_2026Q2', 1),
                    ('MOTILALOFS_2025Q2', 28)):
        members, check = parsers.parse_shp_members(xml(name))
        assert len(members) == n and check['check'] == 'match', name
        assert check['member_shares'] == parsers.parse_shp_xbrl(xml(name))['promoter_shares']


def test_member_percentages_are_shares_over_the_base_in_both_taxonomies():
    # Taxonomy 2025-05-31 files the % as a percentage (MOTILALOFS Jun 2025: 21.22 for 21.22%), 2025-10-31 as a fraction
    # (0.2122); the parser once multiplied both by 100, so MOTILALOFS showed 2122% (TODO 12, 28 Nov 2026).
    for name in ('MOTILALOFS_2025Q2', 'ASIANPAINT_2026Q2', 'ADANIENT_2026Q2', 'COALINDIA_2026Q2'):
        members, _ = parsers.parse_shp_members(xml(name))
        cats = parsers.parse_shp_categories(xml(name))
        assert members and all(0 <= m['pct_of_company'] <= 100 for m in members), name
        assert sum(m['pct_of_company'] for m in members) == pytest.approx(cats['promoter_pct'], abs=0.01), name   # as the filing's promoter %
    first, = [m for m in parsers.parse_shp_members(xml('MOTILALOFS_2025Q2'))[0] if m['shares'] == 127207260]
    assert first['pct_of_company'] == 21.2185


def test_a_filing_with_no_total_has_no_percentages_not_a_guess():
    stripped = '\n'.join(l for l in xml('MOTILALOFS_2025Q2').splitlines() if 'ShareholdingPattern_ContextI' not in l)
    members, _ = parsers.parse_shp_members(stripped)
    assert members and all(m['pct_of_company'] is None for m in members)


def test_member_rows_carry_name_section_shares_and_never_a_pan():
    members, _ = parsers.parse_shp_members(xml('ASIANPAINT_2026Q2'))
    first = members[0]
    assert first['member_name_filed'] == 'Dipika Amar Vakil' and first['sub_category'] == 'Individual or HUF'
    assert first['shares'] == 12761340 and first['pct_of_company'] == 1.3304   # shares / SEBI's base, 4 decimals (filed: 1.33)
    names = {m['member_name_filed'] for m in members}
    assert 'SBI Mutual Fund' not in names and 'Life Insurance Corporation of India' not in names  # public holders
    assert {'Trusts', 'Bodies Corporate', 'Non-resident or foreign individual'} <= {m['sub_category'] for m in members}
    assert not any('account' in k.lower() or v == '******' for m in members for k, v in m.items())
    adani, _ = parsers.parse_shp_members(xml('ADANIENT_2026Q2'))
    assert sum(m['sub_category'] == 'Overseas Corporate Bodies' for m in adani) == 10
    coal, _ = parsers.parse_shp_members(xml('COALINDIA_2026Q2'))
    assert coal[0]['sub_category'] == 'Central or state government'


def test_company_with_no_promoter_group_is_zero_as_filed_not_a_failure():
    facts = parsers.parse_shp_xbrl(xml('ITC_2026Q2'))
    assert facts['no_promoter_group'] and facts['promoter_shares'] == 0 and facts['promoter_holding_pct_xbrl'] == 0
    assert facts['promoter_pledge_pct'] is None          # nothing to pledge, not 0%
    members, check = parsers.parse_shp_members(xml('ITC_2026Q2'))
    assert members == [] and check['check'] == 'match'


def test_other_missing_promoter_figures_fail_with_their_reason():
    itc = xml('ITC_2026Q2')
    broken = itc.replace('contextRef="PublicShareholding_ContextI"', 'contextRef="Elsewhere"')
    with pytest.raises(ValueError, match='public shares do not make up the total'):
        parsers.parse_shp_xbrl(broken)
    empty = '<xbrli:context id="ShareholdingOfPromoterAndPromoterGroup_ContextI"/>'
    with pytest.raises(ValueError, match='promoter context filed without a share count'):
        parsers.parse_shp_xbrl(broken + empty)
    whole = parsers.parse_shp_xbrl(itc + empty)      # the public holds every share: an empty promoter table is none
    assert whole['no_promoter_group'] and whole['promoter_shares'] == 0
    with pytest.raises(ValueError, match='total shares not found'):
        parsers.parse_shp_xbrl('<xbrl></xbrl>')


# --- clean table and link ---------------------------------------------------------

FILING = {'event_id': 'e1', 'record_id': '1', 'symbol': 'ASIANPAINT', 'isin': 'INE021A01026', 'company': 'Asian Paints',
          'quarter_end': '2026-06-30', 'submission_date': '2026-07-18', 'xbrl_url': 'u'}


def group():
    m, c = parsers.parse_shp_members(xml('ASIANPAINT_2026Q2'))
    return promoter_group.member_rows(m, FILING, c['check'], 'sha', '2026-10-12')


def test_clean_members_keeps_the_revised_filing_and_the_latest_parse():
    g = group()
    revised = g.head(3).assign(event_id='e2', submission_date='2026-07-25')
    reparsed = g.head(2).assign(parsed_on='2026-10-13')
    table, rep = promoter_group.clean_members([g, revised])
    assert set(table['event_id']) == {'e2'} and len(table) == 3 and rep['companies'] == 1
    table, _ = promoter_group.clean_members([g, reparsed])
    assert len(table) == 2                                  # the later parse of the same filing wins


def trade(name, role, isin='INE021A01026', side='BUY', day='2026-10-01', value=1e7):
    from insiders_clean.entities import entity_display, entity_key
    return {'isin': isin, 'nse_symbol': 'ASIANPAINT', 'company': 'Asian Paints', 'person_id': entity_key(name),
            'person_name': entity_display(name), 'person_role': role, 'side': side, 'is_token': False,
            'seen': pd.Timestamp(day), 'value': value, 'pct_of_mcap': 0.01}


def test_link_by_identity_only():
    t = pd.DataFrame([trade('DIPIKA AMAR VAKIL', 'promoter_group'),          # same key as filed
                      trade('Amar Arvind Vakil HUF', 'promoter_group'),        # pattern: '... HUF (VARUN AMAR VAKIL)'
                      trade('Dipika A Vakil', 'promoter_group'),               # a different spelling: not linked
                      trade('Amit Syngle', 'kmp'),
                      trade('Dipika Amar Vakil', 'promoter', isin='INE000X01010')])  # another company
    out, rep = promoter_group.link(t, group())
    assert out['promoter_group_id'].tolist() == ['group:INE021A01026', 'group:INE021A01026', None, None, None]
    assert out['promoter_group_key'].tolist()[:2] == ['name', 'name_before_bracket']
    assert out['promoter_group_quarter'].iloc[0] == '2026-06-30'
    p = rep['promoter_filings']
    assert (p['all'], p['company_has_list'], p['linked'], p['linked_by_name_before_bracket']) == (4, 3, 2, 1)
    assert p['unlinked_filers'] == 1 and p['unlinked_examples'] == ['ASIANPAINT: Dipika A Vakil']


def test_no_lists_links_nothing():
    out, rep = promoter_group.link(pd.DataFrame([trade('Dipika Amar Vakil', 'promoter')]), None)
    assert out['promoter_group_id'].isna().all() and rep['lists'] == 0


# --- one decision-maker per promoter group ------------------------------------------

def linked(rows):
    return promoter_group.link(pd.DataFrame(rows), group())[0]


def test_promoter_group_buying_together_is_one_decision_maker_not_a_cluster():
    # Vakil, Choksi and Dani are three surnames: two families or more by the old rule, one group by the pattern.
    rows = [trade('Dipika Amar Vakil', 'promoter_group'), trade('Prafullika Shailesh Choksi', 'promoter_group'),
            trade('Malav A Dani', 'promoter_group')]
    ref = pd.Timestamp('2026-10-05')
    assert signals.clusters(pd.DataFrame(rows), ref).empty               # filed as promoter group: one decision-maker even without the pattern (audit D1)
    assert signals.clusters(linked(rows), ref).empty                     # with it: one decision-maker
    assert signals.insider_details(linked(rows), ref).iloc[0] == '3 promoter-group members · 1 decision-maker · 3 trades'


def test_group_and_a_director_are_two_decision_makers():
    rows = [trade('Dipika Amar Vakil', 'promoter_group'), trade('Malav A Dani', 'promoter_group'),
            trade('Amit Syngle', 'director')]
    c = signals.clusters(linked(rows), pd.Timestamp('2026-10-05')).iloc[0]
    assert (c['buyers'], c['decision_makers'], c['group_buyers']) == (3, 2, 2)
    assert c['who'] == '3 buyers, 2 decision-makers: promoter group (2), director'


def test_a_link_never_makes_a_cluster_easier():
    # An unlinked spelling with the same surname as a linked member stays in that family.
    rows = [trade('Dipika Amar Vakil', 'promoter_group'), trade('Dipika A Vakil', 'promoter_group')]
    ref = pd.Timestamp('2026-10-05')
    assert signals.clusters(pd.DataFrame(rows), ref).empty and signals.clusters(linked(rows), ref).empty


def test_breadth_counts_the_group_once():
    rows = [trade('Dipika Amar Vakil', 'promoter_group'), trade('Malav A Dani', 'promoter_group'),
            trade('Amit Syngle', 'kmp')]
    t = linked(rows).assign(signed_value=1e7, market_cap=1e12, trade_date_to=pd.Timestamp('2026-09-30'))
    b = signals.company_board(t, None, None, pd.Timestamp('2026-10-05')).iloc[0]
    assert (b['insiders'], b['decision_makers']) == (3, 2)


# --- nightly collection --------------------------------------------------------------

def test_nightly_writes_a_write_once_batch_and_the_clean_member_table(monkeypatch):
    import clean_writer

    from collectors.nse_events import run_daily

    class Resp:
        status_code = 200

        def __init__(self, path):
            self.content = path.read_bytes()

    monkeypatch.setattr(clean_writer.requests, 'get', lambda url, **kw: Resp(
        FIXTURES / ('nse_sme_sample.csv' if 'SME' in url else 'nse_equity_sample.csv')))
    r2 = FakeR2()
    now = datetime(2026, 10, 7, 16, 0, tzinfo=timezone.utc)
    rep = run_daily.run(r2, FakeNSE(), date(2026, 10, 7), 10, streams=('shareholding',), now=now)
    batches = [k for k in r2.objects if k.startswith('archive/nse_events/promoter_group/')]
    assert batches == ['archive/nse_events/promoter_group/batch=2026-10-07T160000.parquet']
    g = pd.read_parquet(io.BytesIO(r2.objects['clean/current/promoter_group.parquet']))
    assert g['event_id'].nunique() == 5 and (g['members_check'] == 'match').all()   # ZEEL's XBRL for each
    assert 'Subhash Chandra' in set(g['member_name_filed'])
    cov = rep['streams']['shareholding']['coverage']
    assert cov['members_status_latest'] == {'ok': 5} and cov['pending_members'] == 0
    # the next night: nothing re-fetched, no new batch
    rep2 = run_daily.run(r2, FakeNSE(), date(2026, 10, 8), 10, streams=('shareholding',),
                         now=datetime(2026, 10, 8, 16, 0, tzinfo=timezone.utc))
    assert rep2['xbrl_fetched'] == 0 and 'batch_written' not in rep2['promoter_group']


def test_xbrl_is_kept_gzip_compressed_and_write_once():
    import gzip

    from test_raw_store import OnceR2

    from collectors.nse_events.run_daily import fetch_xbrl
    from insiders_clean.raw_store import RawStore
    r2 = OnceR2()
    ticks = iter(datetime(2026, 10, 7, 16, i, tzinfo=timezone.utc) for i in range(10))
    raw = RawStore(r2, bucket='b', collector='test', clock=lambda: next(ticks))
    listing = pd.DataFrame({'event_id': ['a', 'b'], 'symbol': ['ZEEL', 'X'], 'record_id': ['1', '2'],
                            'xbrl_url': ['u1', 'u2'], 'quarter_end': pd.to_datetime(['2026-06-30'] * 2)})
    fetch_xbrl(FakeNSE(), listing, None, {'notes': []}, raw=raw)        # the same XBRL bytes for both rows
    blobs = [k for k in r2.objects if '/blobs/' in k]
    assert len(blobs) == 1 and blobs[0].startswith('raw_v2/nse/shareholding_xbrl/blobs/') and blobs[0].endswith('.gz')
    assert gzip.decompress(r2.objects[blobs[0]]).decode('utf-8') == FakeNSE().xml
    assert sum('/fetches/' in k for k in r2.objects) == 2


def test_filings_parsed_before_member_lists_are_fetched_again_only_when_latest():
    from collectors.nse_events.run_daily import fetch_xbrl
    listing = pd.DataFrame({'event_id': ['old', 'new'], 'symbol': ['ZEEL', 'ZEEL'], 'xbrl_url': ['u1', 'u2'],
                            'quarter_end': pd.to_datetime(['2026-03-31', '2026-06-30']),
                            'submission_date': pd.to_datetime(['2026-04-20', '2026-07-20'])})
    # parsed, investor types in, no members yet
    known = listing.assign(xbrl_status='ok', promoter_shares=1.0, total_shares=2.0, categories_status='ok')
    members, nse = [], FakeNSE()
    out = fetch_xbrl(nse, listing, known, {'notes': []}, members=members).set_index('event_id')
    assert nse.calls == 1 and len(members) == 1 and set(members[0]['event_id']) == {'new'}
    assert out.loc['new', 'members_status'] == 'ok' and out.loc['new', 'promoter_shares'] == 1.0  # totals kept
    assert pd.isna(out.loc['old', 'members_status'])


def test_coverage_counts_no_promoter_group_and_failure_reasons():
    from collectors.nse_events.run_daily import shareholding_coverage
    df = pd.DataFrame({
        'symbol': ['A', 'B', 'C'], 'quarter_end': pd.to_datetime(['2026-06-30'] * 3),
        'xbrl_status': ['ok', 'ok', 'failed: ValueError'], 'promoter_pledge_pct': [None, 1.0, None],
        'no_promoter_group': [True, False, None], 'xbrl_error': [None, None, 'total shares not found'],
        'members_status': ['ok', 'pending', None]})
    c = shareholding_coverage(df)
    assert c['no_promoter_group'] == 1 and c['xbrl_failure_reasons'] == {'total shares not found': 1}
    assert c['pending_members'] == 2 and c['members_status_latest'] == {'ok': 1, 'pending': 1, 'not fetched': 1}


def test_pipeline_links_real_filings_to_the_real_member_list(real_nse_rows):
    # ZEEL, 07 Oct 2026: 'Sunbright Mauritius\nInvestments Limited' (promoter group) is named in ZEEL's Jun 2026 pattern.
    from conftest import BSE_ROWS, ROOT, RUN_DATE, canonical

    from insiders_clean.calendar import seed_state
    from insiders_clean.pipeline import run
    m, c = parsers.parse_shp_members((FIXTURES / 'nse_events' / 'shp_ZEEL_2026Q2.xml').read_text(encoding='utf-8'))
    zeel = promoter_group.member_rows(m, {**FILING, 'symbol': 'ZEEL', 'isin': 'INE256A01028'}, c['check'], None, RUN_DATE)
    vr = pd.read_csv(ROOT / 'reference_data' / 'security_master_20260901.csv', dtype=str, keep_default_na=False)
    tables, rep = run({('nse', 'insider_trading'): canonical('nse', 'insider_trading', real_nse_rows)}, RUN_DATE,
                      seed_state(), vr_master=vr, nse_lists=[pd.read_csv(FIXTURES / 'nse_equity_sample.csv', dtype=str)],
                      market_cap_rows=BSE_ROWS, promoter_group=zeel, drop_held=False)   # the real Zee rows are warrants: kept for this check
    t = tables['insider_trades']
    z = t[(t['nse_symbol'] == 'ZEEL') & t['person_role'].isin(['promoter', 'promoter_group'])]
    assert len(z) and (z['promoter_group_id'] == 'group:INE256A01028').all()
    assert t.loc[t['nse_symbol'] != 'ZEEL', 'promoter_group_id'].isna().all()
    link = rep['promoter_group_link']
    assert link['lists'] == 1 and link['promoter_filings']['linked'] == len(z)


def test_a_promoter_trade_in_a_promoter_to_promoter_deal_pair_is_a_group_transfer():
    """13 Nov 2026: Gallantt Ispat, Dinesh R Agarwal sold 40,00,000 shares to Santosh Kumar Agrawal (both promoters) in
    the block window; Insiders showed a promoter sale. A promoter trade matching such a deal pair (company, shares, the
    deal day within its trade dates) is inter-se, not market; others are left alone."""
    import pandas as pd
    from insiders_clean.promoter_group import mark_insider_group_transfers
    deals = pd.DataFrame({'matched_pair': ['p1', 'p1', 'p2', 'p2'], 'client_is_promoter': [True, True, True, False],
                          'client_name': ['Dinesh R Agarwal', 'Santosh Kumar Agrawal', 'A Promoter', 'Suryalaxmi Infracon'],
                          'side': ['SELL', 'BUY', 'SELL', 'BUY'], 'isin': ['INE297H01019'] * 2 + ['INE000X01011'] * 2,
                          'date': pd.to_datetime(['2026-11-12'] * 4), 'quantity': [4000000.0] * 2 + [500.0] * 2})
    trades = pd.DataFrame({'kind': ['market', 'market', 'market', 'market'], 'is_market': [True] * 4,
                           'person_role': ['promoter', 'promoter_group', 'promoter', 'promoter'],
                           'side': ['SELL', 'BUY', 'SELL', 'SELL'],
                           'isin': ['INE297H01019', 'INE297H01019', 'INE297H01019', 'INE000X01011'],
                           'quantity': [4000000.0, 4000000.0, 100000.0, 500.0],
                           'trade_date_from': ['2026-11-12', '2026-11-11', '2026-11-12', '2026-11-12'],
                           'trade_date_to': ['2026-11-12', '2026-11-12', '2026-11-12', '2026-11-12']})
    out, rep = mark_insider_group_transfers(trades, deals)
    assert out['group_transfer_by_deal'].tolist() == [True, True, False, False]   # p2 has a non-promoter side
    assert out.loc[0, 'kind'] == 'inter_se' and not out.loc[0, 'is_market'] and out.loc[2, 'is_market']
    assert rep == {'pairs': 1, 'trades_marked': 2, 'crosses_named': 3, 'placements': 0}
    assert out['cross_with'].tolist() == ['Santosh Kumar Agrawal', 'Dinesh R Agarwal', None, 'Suryalaxmi Infracon']


def test_a_promoter_sale_placed_with_several_buyers_names_them():
    """14 Nov 2026: V2 Retail, 06 Nov: Ricon Commodities (promoter) sold 98,65,000 shares at Rs 160; several investors bought
    at Rs 160 the same day. The insider sale lists those buyers; a buyer at another price is not one of them."""
    import pandas as pd
    from insiders_clean.promoter_group import mark_insider_group_transfers
    day = pd.Timestamp('2026-11-06')
    deals = pd.DataFrame({
        'matched_pair': [None] * 4, 'isin': ['INE1'] * 4, 'date': [day] * 4,
        'side': ['SELL', 'BUY', 'BUY', 'BUY'], 'client_is_promoter': [True, False, False, False],
        'client_name': ['Ricon Commodities', 'Aditya Kumar Halwasiya', 'Rajiv Goenka', 'Someone Else'],
        'quantity': [9865000.0, 8300000.0, 1565000.0, 100000.0], 'price': [160.0, 160.0, 160.0, 171.0]})
    trades = pd.DataFrame({'kind': ['market'], 'is_market': [True], 'person_role': ['promoter_group'], 'side': ['SELL'],
                           'isin': ['INE1'], 'quantity': [9865000.0], 'trade_date_from': ['2026-11-06'],
                           'trade_date_to': ['2026-11-06']})
    out, rep = mark_insider_group_transfers(trades, deals)
    assert out.loc[0, 'placement_buyers'] == ['Aditya Kumar Halwasiya', 'Rajiv Goenka'] and rep['placements'] == 1
    assert out.loc[0, 'is_market']   # still a sale: the promoter's stake went down


def test_member_rows_of_mixed_feeds_write_as_one_parquet():
    """18 Nov 2026: a batch mixing BSE filings (quarter_end a date, code a number) with text ones failed to write every
    night ("cannot be converted ... column quarter_end"); the identity columns now have one form."""
    import io
    import pandas as pd
    from insiders_clean import promoter_group as pg
    m = [{'member_name_filed': 'ABC Holdings Pvt Ltd', 'member_no': 1}]
    rows = [pg.member_rows(m, {'event_id': 'e1', 'symbol': 500325, 'quarter_end': pd.Timestamp('2026-09-30'),
                               'submission_date': pd.Timestamp('2026-10-20 18:01')}, 'ok', None, 'x'),
            pg.member_rows(m, {'event_id': 'e2', 'symbol': '500326', 'quarter_end': '30-SEP-2026'}, 'ok', None, 'x'),
            pg.member_rows(m, {'event_id': 'e3', 'symbol': 'ACME', 'quarter_end': '2026-06-30'}, 'ok', None, 'x')]
    batch = pd.concat(rows, ignore_index=True)
    batch.to_parquet(io.BytesIO())
    assert list(batch['quarter_end']) == ['2026-09-30', '2026-09-30', '2026-06-30']
    assert list(batch['symbol']) == ['500325', '500326', 'ACME']
    table, _ = pg.clean_members([batch])
    assert len(table) == 3


def test_peek_summary_finds_a_member_over_100_and_a_filing_that_adds_up_to_too_much():
    # scripts/clean_peek.py PROMOTER_PCT (28 Nov 2026): what to look at after the re-read of TODO 12
    import sys

    from conftest import ROOT
    sys.path.insert(0, str(ROOT / 'scripts'))
    import clean_peek
    t = pd.DataFrame({'event_id': ['a', 'a', 'b', 'b', 'c'], 'symbol': ['MOTILALOFS'] * 2 + ['ITC'] * 2 + ['X'],
                      'quarter_end': ['2025-06-30'] * 2 + ['2026-09-30'] * 2 + ['2026-09-30'],
                      'member_name': ['m1', 'm2', 'n1', 'n2', 'o1'], 'pct_of_company': [2122.0, 225.0, 40.0, 27.8, 55.0],
                      'parsed_on': ['2026-10-14', '2026-10-14', '2026-11-28', '2026-11-28', '2026-11-28']})
    r = clean_peek.promoter_pct_summary(t)
    assert r['rows'] == 5 and r['filings'] == 3 and r['companies'] == 3 and r['max_pct'] == 2122.0
    assert r['over_100']['member_name'].tolist() == ['m1', 'm2']
    assert r['sums_over']['symbol'].tolist() == ['MOTILALOFS']                       # ITC adds to 67.8, X to 55
    assert r['by_parsed_on'] == {'2026-10-14': 1, '2026-11-28': 2}
    fixed = t.assign(pct_of_company=[21.22, 2.25, 40.0, 27.8, 55.0])
    r = clean_peek.promoter_pct_summary(fixed)
    assert r['over_100'].empty and r['sums_over'].empty and r['max_pct'] == 55.0
    assert clean_peek.promoter_pct_summary(None)['rows'] == 0 and clean_peek.promoter_pct_summary(t.iloc[:0])['max_pct'] is None


def test_the_same_words_in_another_order_are_the_same_member():
    """26 Dec 2026: Hatsun's founder files as 'R G Chandramogan', Director; the exchange writes 'Chandramogan R G'."""
    out, rep = promoter_group.link(pd.DataFrame([trade('Vakil Dipika Amar', 'director'), trade('Vakil Dipika', 'director'),
                                                 trade('Vakil Dipika Amar', 'director', isin='INE000X01010')]), group())
    assert out['promoter_group_id'].tolist() == ['group:INE021A01026', None, None]
    assert out['promoter_group_key'].iloc[0] == 'name_word_order' and rep['director_kmp_filings']['linked_by_word_order'] == 1
    assert signals.is_owner(out).tolist() == [True, False, False]
    assert promoter_group.order_key('dipika') is None and promoter_group.order_key(None) is None
