"""The forensic audit of 28 Dec 2026: later filings that are another figure, a year's total typed wrong, profit without its shares, and
identical deal lines. Figures are the filed ones (rupees in crores), or the shape of the named case."""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone

import pandas as pd
import pytest
from conftest import canonical

from insiders_clean import raw_store, results
from insiders_clean.deals import clean_deals

CR = 1e7


def filing(i, end, at, q=(None, None), y=(None, None), start=None, sym='X', basis='Standalone'):
    v = lambda x: x * CR if x is not None else None  # noqa: E731
    return {'event_id': i, 'symbol': sym, 'isin': f'IN{sym}', 'consolidated': basis, 'period_end': end, 'period_start': str((pd.Timestamp(end) - pd.DateOffset(months=3) + pd.offsets.MonthEnd(0) + pd.Timedelta(days=1)).date()), 'ytd_start': start, 'broadcast_at': f'{at}T18:00:00+05:30',
            'revenue_basis': None, 'quarter_revenue': v(q[0]), 'quarter_profit': v(q[1]), 'ytd_revenue': v(y[0]), 'ytd_profit': v(y[1]), 'ytd_disagrees': False}


def choose(*rows):
    d = pd.DataFrame(rows)
    for k in results.ADDITIVE:
        for a in ('quarter', 'ytd'):
            if f'{a}_{k}' not in d:
                d[f'{a}_{k}'] = float('nan')
    return results.year_to_date_worked_out(results.derive_quarters(results.same_result_twice(results.mark_superseded(d)))).set_index('event_id')


def test_a_half_year_typed_as_the_quarter_does_not_replace_the_filing():
    d = choose(filing('jun', '2026-06-30', '2026-08-13', (546.1, 11.2)), filing('a', '2026-09-30', '2026-11-04', y=(1034.3, 25.9), start='2026-04-01'),
               filing('b', '2026-09-30', '2026-12-08', (1034.3, 25.9), (1034.3, 25.9), '2026-04-01'))     # Astra Microwave
    assert d.at['b', 'superseded'] and d.at['b', 'replacement_held'] == 'its quarter is the year to date'
    assert not d.at['a', 'superseded'] and d.at['a', 'quarter_revenue'] / CR == pytest.approx(488.2) and '08 Dec 2026' in d.at['a', 'later_not_used']


def test_a_quarter_that_is_right_beside_a_total_that_is_not_still_takes_over():
    d = choose(filing('jun', '2025-06-30', '2025-07-28', (407.0, 12.2)), filing('a', '2025-09-30', '2025-10-29', y=(418.2, 23.2), start='2025-04-01'),
               filing('b', '2025-09-30', '2025-11-28', (418.2, 23.2), (418.2, 23.2), '2025-04-01'), filing('dec', '2025-12-31', '2026-01-28', (430.0, 24.0), (1255.2, 59.4), '2025-04-01'))
    assert d.at['a', 'superseded'] and not d.at['b', 'superseded'] and d.at['b', 'quarter_revenue'] / CR == pytest.approx(418.2)      # Dhanlaxmi Bank
    assert d.at['b', 'ytd_revenue'] / CR == pytest.approx(825.2) and d.at['b', 'ytd_revenue_filed'] / CR == pytest.approx(418.2) and d.at['b', 'ytd_worked_out'] == 'revenue, profit'


def test_the_other_basis_or_another_year_does_not_replace_the_filing_and_a_firm_with_one_set_of_figures_is_left_alone():
    d = choose(filing('s', '2026-06-30', '2026-08-17', (1317.9, 12.4), sym='RAJ'), filing('c1', '2026-06-30', '2026-08-17', (240335.7, 47.2), sym='RAJ', basis='Consolidated'),
               filing('c2', '2026-06-30', '2026-08-18', (1317.9, 12.4), sym='RAJ', basis='Consolidated'),
               filing('o1', '2026-03-31', '2026-05-19', y=(106.0, 9.2), start='2025-04-01', sym='ONE'), filing('o2', '2026-03-31', '2026-05-28', (106.0, 9.2), (658.4, 53.4), '2025-04-01', sym='ONE'),
               filing('p1', '2026-03-31', '2026-05-19', y=(106.0, 9.2), start='2025-04-01', sym='ONE', basis='Consolidated'), filing('p2', '2026-03-31', '2026-05-28', (106.0, 9.2), (658.4, 53.4), '2025-04-01', sym='ONE', basis='Consolidated'))
    assert d.at['c2', 'replacement_held'] == 'it repeats the standalone figures' and not d.at['c1', 'superseded']
    assert not d.at['o2', 'superseded'] and not d.at['p2', 'superseded'] and d.at['p2', 'replacement_held'] is None


def test_a_half_year_filed_later_does_not_blank_the_quarter():
    d = choose(filing('a', '2025-03-31', '2025-04-30', (324.0, 8.5), (1060.7, 29.5), '2024-04-01'), filing('b', '2025-03-31', '2025-07-09', y=(593.8, 16.6), start='2024-10-01'))    # MWL
    assert not d.at['a', 'superseded'] and d.at['b', 'superseded'] and d.at['a', 'later_not_used'] == 'filed again on 09 Jul 2025, not used: it gives no figures for the quarter'
    d = choose(filing('jun', '2026-06-30', '2026-08-10', (100.0, 10.0)), filing('a', '2026-09-30', '2026-11-05', (110.0, 11.0), (210.0, 21.0), '2026-04-01'),
               filing('b', '2026-09-30', '2026-12-05', y=(215.0, 22.0), start='2026-04-01'))      # the later total gives the quarter: it takes over
    assert d.at['a', 'superseded'] and d.at['b', 'quarter_revenue'] / CR == pytest.approx(115.0)
    d = choose(filing('a', '2025-09-30', '2025-11-15', (0.0, 0.0), (22.3, 1.9), '2025-04-01'), filing('b', '2025-09-30', '2026-02-16', y=(22.3, 1.9), start='2025-04-01'))
    assert d.at['a', 'superseded']      # noughts typed for the quarter are no quarter


def test_a_sum_alone_never_puts_an_earlier_filing_back_and_sales_are_never_below_nil():
    d = choose(filing('jun', '2025-06-30', '2025-08-10', (3816.7, -99.0)), filing('a', '2025-09-30', '2025-11-15', y=(1028.0, -14.0), start='2025-04-01'),
               filing('b', '2025-09-30', '2026-02-11', (537.0, -2.0), (1028.0, -14.0), '2025-04-01'))    # Allcargo, after its demerger
    assert d.at['a', 'superseded'] and d.at['b', 'quarter_revenue'] / CR == 537
    alone = choose(filing('jun', '2025-06-30', '2025-08-10', (3816.7, -99.0)), filing('a', '2025-09-30', '2025-11-15', y=(1028.0, -14.0), start='2025-04-01'))
    assert pd.isna(alone.at['a', 'quarter_revenue'])
    d = choose(filing('a', '2026-06-30', '2026-08-07', (6.2, 1.2)), filing('b', '2026-06-30', '2026-10-22', (8.0, 3.0)), filing('sep', '2026-09-30', '2026-11-05', (7.0, 1.5), (13.2, 2.7), '2026-04-01'))
    assert not d.at['b', 'superseded'] and 'filed before it agreed' in d.at['b', 'replacement_doubt']


def test_a_filing_with_last_years_date_goes_to_its_own_quarter_when_the_next_one_proves_it():
    rows = [filing('old', '2025-06-30', '2025-08-04', (106.4, 36.2)), filing('new', '2025-06-30', '2026-07-31', (109.2, 18.7)),
            filing('sep', '2026-09-30', '2026-11-12', (112.9, 38.5), (222.1, 57.2), '2026-04-01')]        # TAJ GVK
    d = choose(*rows)
    assert d.at['new', 'period_end'] == '2026-06-30' and d.at['new', 'period_end_filed'] == '2025-06-30' and not d['superseded'].any()
    d = choose(*rows[:2])      # nothing to prove it by: the latest stands, as filed
    assert d.at['new', 'period_end'] == '2025-06-30' and d.at['old', 'superseded']


def test_a_years_total_both_neighbours_contradict_is_worked_out():
    d = choose(filing('sep', '2025-09-30', '2025-10-14', (13994.9, 1194.5), (27346.1, 2330.5), '2025-04-01'), filing('dec', '2025-12-31', '2026-01-16', (14393.2, 1118.6), (14393.2, 1118.6), '2025-04-01'),
               filing('mar', '2026-03-31', '2026-04-24', (14500.0, 1200.0), (56239.3, 4649.1), '2025-04-01'))    # Tech Mahindra
    assert d.at['dec', 'ytd_revenue'] / CR == pytest.approx(41739.3) and d.at['dec', 'ytd_revenue_filed'] / CR == pytest.approx(14393.2)
    assert d.at['sep', 'ytd_worked_out'] is None and d.at['mar', 'ytd_worked_out'] is None


def test_no_price_in_years_of_profit_when_the_profit_is_spread_over_shares_not_counted():
    r = pd.DataFrame([{'isin': 'NDL', 'consolidated': 'Consolidated', 'period_end': '2026-09-30', 'quarter_profit': 200.4 * CR, 'quarter_eps_basic': 1.43, 'superseded': False}])
    n = results.shares_by_eps(r)[('NDL', True)]
    assert n == pytest.approx(200.4 * CR / 1.43) and results.shares_apart(n, 371 * CR, 110.0) == pytest.approx(41.5, rel=.01)
    assert results.shares_apart(33.7e6, 371 * CR, 110.0) is None and results.shares_apart(None, 1, 1) is None
    from insiders_clean import plain_words as w
    assert '42 times' in dict(w.bad({'shares_apart': 41.5, 'profit_year': None, 'mcap': 1.0}))['Price']


# ---- identical deal lines ----

def nse_deal(client, side, qty, price, source='nse_nightly_deals_csv'):
    return {'BD_DT_DATE': '11-NOV-2026', 'BD_SYMBOL': 'ZEEL', 'BD_SCRIP_NAME': 'Zee Entertainment', 'BD_CLIENT_NAME': client, 'BD_BUY_SELL': side, 'BD_QTY_TRD': str(qty), 'BD_TP_WATP': str(price), 'source': source}


def test_identical_lines_of_one_file_keep_their_number_and_the_first_keeps_its_id():
    import r2_writer
    a, b = nse_deal('ONE FUND', 'SELL', 702481, 4140), nse_deal('OTHER', 'BUY', 1404962, 4140)
    ids = r2_writer.canonical_event_ids('nse', 'block_deals', [a, a, b])
    assert len(set(ids)) == 3 and ids[0] == r2_writer.canonical_event_id('nse', 'block_deals', a) and ids[2] == r2_writer.canonical_event_id('nse', 'block_deals', b)
    assert r2_writer.canonical_event_ids('nse', 'block_deals', [a, b, a])[2] == ids[1]            # the same day captured again
    assert len(set(r2_writer.canonical_event_ids('nse', 'insider_trading', [a, a]))) == 1


def test_equal_lines_count_as_many_times_as_one_file_gives_them(master, report):
    two = [nse_deal('HOUSE FUND - A', 'SELL', 760000, 206.3), nse_deal('HOUSE FUND A', 'SELL', 760000, 206.3)]     # Meesho: two spellings, one client id
    night = pd.concat([canonical('nse', 'block_deals', two), canonical('nse', 'bulk_deals', two)]).assign(last_seen='2026-12-01')
    past = canonical('nse', 'block_deals', [r | {'source': 'nse_historical_deals_csv'} for r in two]).assign(last_seen='2026-10-09')
    d = clean_deals(pd.concat([night, past], ignore_index=True), master, report, '2026-12-28')
    assert d['quantity'].sum() == 1_520_000                       # the most any one file gives, not the sum of the files
    respelt = pd.concat([canonical('nse', 'block_deals', two[:1]).assign(last_seen='2026-11-11'), canonical('nse', 'block_deals', two[1:]).assign(last_seen='2026-12-01')], ignore_index=True)
    assert clean_deals(respelt, master, report, '2026-12-28')['quantity'].sum() == 760_000       # sent again under another spelling: one line


def test_the_second_of_two_identical_lines_is_added_from_the_saved_file():
    import r2_writer
    import raw_reparse
    from test_archive_and_writer import FakeR2
    r2 = FakeR2()
    body = ('Date,Symbol,Security Name,Client Name,Buy / Sell,Quantity Traded,Trade Price / Wght. Avg. Price,Remarks\n'
            + '11-NOV-2026,CPPLUS,CP Plus,A SELLER LTD,SELL,"7,02,481","4,140.00",-\n' * 2 + '11-NOV-2026,CPPLUS,CP Plus,A BUYER FUND,BUY,"14,04,962","4,140.00",-\n').encode()
    raw_store.RawStore(r2, bucket='b', collector='nse_deals_csv', clock=lambda: datetime(2026, 11, 11, tzinfo=timezone.utc)).put(
        'nse', 'block_deals', body, url='https://example.invalid/api', content_type='text/csv')
    from insiders_clean import history
    rows = [r | {'source': 'nse_nightly_deals_csv'} for r in history.deal_rows(body)]
    frame = pd.read_parquet(io.BytesIO(r2_writer.rows_to_parquet_bytes('nse', 'block_deals', rows)[0])).drop_duplicates('canonical_event_id').iloc[[0, 2]]
    out = io.BytesIO()
    frame.assign(first_seen='2026-11-11', last_seen='2026-12-01').to_parquet(out, index=False)
    key = 'archive/canonical/nse/block_deals/year=2026/quarter=4.parquet'
    r2.put_object(Bucket='b', Key=key, Body=out.getvalue())
    assert raw_reparse.run(r2, ['nse_block_deals'], dry=True, run_date='2026-12-28')['targets']['nse_block_deals']['added'] == 1
    assert len(pd.read_parquet(io.BytesIO(r2.objects[key]))) == 2
    stats = raw_reparse.run(r2, ['nse_block_deals'], run_date='2026-12-28')['targets']['nse_block_deals']
    got = pd.read_parquet(io.BytesIO(r2.objects[key]))
    assert stats['added'] == 1 and len(got) == 3 and got['canonical_event_id'].is_unique and set(got['last_seen']) == {'2026-12-01'}
    again = raw_reparse.run(r2, ['nse_block_deals'], run_date='2026-12-29')['targets']['nse_block_deals']
    assert again.get('added', 0) == 0 and again['repeats_archived_before'] == 1, json.dumps(again)
