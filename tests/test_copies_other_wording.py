"""One filing worded two ways on the two exchanges is one trade (audit of 28 Dec 2026)."""
import pandas as pd

from collectors.nse_events import parsers
from tests.test_audit_data_layer import bse, hcl, nse, run  # noqa: F401 -- fixtures


def test_another_spelling_of_the_name_is_one_trade_and_one_person(master, calendar, report, hcl):
    code = hcl['bse_code']
    out = run(master, calendar, report, [nse('Shiv K Nadar', 50_000, 75_000_000, '2026-09-02', '2026-09-02')],
              [bse(code, 'Shivkumar Nadar', 50_000, 75_000_000, '02/09/2026'), bse(code, 'Shivkumar Nadar', 7_000, 10_500_000, '09/09/2026', b=1_050_000)])
    p = out[out['is_primary']]
    assert len(p) == 2 and p['person_id'].nunique() == 1        # the second buy is a trade of its own, by the same person
    assert set(out.loc[~out['is_primary'], 'primary_id']) == set(p.loc[p['exchange'].eq('nse'), 'trade_id'])
    assert report.data['tables']['insider_trades']['nse_bse_other_wording']['another_spelling'] == 1


def test_two_people_with_one_size_stay_two(master, calendar, report, hcl):
    code = hcl['bse_code']
    out = run(master, calendar, report, [nse('Shiv Nadar', 50_000, 75_000_000, '2026-09-02', '2026-09-02', app='1'),
                                         nse('Roshni Nadar', 50_000, 75_000_000, '2026-09-02', '2026-09-02', app='2')],
              [bse(code, 'Kiran Nadar', 50_000, 75_000_000, '02/09/2026')])
    assert out['is_primary'].all()   # which of the two NSE rows it copies is a guess, so none is joined


def test_two_new_holders_of_equal_grants_stay_two(master, calendar, report, hcl):
    out = run(master, calendar, report, [nse('Asha Rao', 500, 750_000, '2026-09-02', '2026-09-02', b=0)],
              [bse(hcl['bse_code'], 'Vikram Shah', 500, 750_000, '02/09/2026', b=0)])
    assert out['is_primary'].all()


def test_pledge_filed_again_counts_once_but_two_equal_pledges_stay():
    row = {'symbol': 'ABC', 'promoter_id': 'p', 'lender': 'Bank', 'event_type': 'Release', 'event_from': '2026-05-27', 'event_to': '2026-05-27', 'shares': 485000.0}
    df = pd.DataFrame([
        {**row, 'post_event_holding': 3378000.0, 'reporting_date': '2026-05-29', 'broadcast_ts': '02-Jun-2026 20:01:30'},
        {**row, 'post_event_holding': 3938000.0, 'reporting_date': '2026-06-09', 'broadcast_ts': '11-Jun-2026 14:46:54'},   # corrected
        {**row, 'symbol': 'XYZ', 'post_event_holding': 100.0, 'reporting_date': '2026-06-09', 'broadcast_ts': '11-Jun-2026 14:46:54'},
        {**row, 'symbol': 'XYZ', 'post_event_holding': 485100.0, 'reporting_date': '2026-06-09', 'broadcast_ts': '11-Jun-2026 14:46:55'}])
    out, n = parsers.drop_encumbrance_refilings(df)
    assert n == 1 and out['post_event_holding'].tolist() == [3938000.0, 100.0, 485100.0]


def test_stake_filed_again_with_the_percentage_rounded_another_way():
    row = {'symbol': 'KRONOX', 'acquirer_id': 'a-b', 'action_type': 'Sale', 'trade_date_from': '2026-09-29', 'trade_date_to': '2026-09-29',
           'shares_traded': -8566400.0, 'post_stake_pct': 3.32}
    df = pd.DataFrame([{**row, 'percent_equity_traded': -23.08, 'broadcast_ts': '06-Oct-2026 14:46'},
                       {**row, 'percent_equity_traded': -23.09, 'broadcast_ts': '12-Oct-2026 12:36'},
                       {**row, 'shares_traded': -5.0, 'percent_equity_traded': 0.0, 'broadcast_ts': '12-Oct-2026 12:36'}])
    out, n = parsers.drop_sast_refilings(df)
    assert n == 1 and sorted(out['percent_equity_traded']) == [-23.09, 0.0]


def test_another_name_and_another_kind_with_every_figure_the_same_is_one_trade(master, calendar, report, hcl):
    """IndoStar, 20 Dec 2025: 'Preferential Offer' at NSE, 'Allotment' and a longer name at BSE: Rs 257 Cr counted twice."""
    out = run(master, calendar, report, [nse('BCP Multiple Holdings', 50_000, 9_200_000, '2026-09-02', '2026-09-02', mode='Preferential Offer')],
              [bse(hcl['bse_code'], 'BCP V Multiple Holdings Pte', 50_000, 9_200_000, '02/09/2026', mode='Allotment')])
    p = out[out['is_primary']]
    assert p['exchange'].tolist() == ['nse'] and out['person_id'].nunique() == 1


def test_a_second_bse_copy_under_another_spelling_is_a_copy(master, calendar, report, hcl):
    code = hcl['bse_code']
    out = run(master, calendar, report, [nse('Siemens International Holding', 50_000, 75_000_000, '2026-09-02', '2026-09-02')],
              [bse(code, 'Siemens International Holding', 50_000, 75_000_000, '02/09/2026'),
               {**bse(code, 'Siemens Internationl Holding', 50_000, 75_000_000, '02/09/2026'), 'broadcast_date': '2026-10-01T00:00:00'}])
    assert out['is_primary'].sum() == 1


def test_an_nse_row_with_no_name_takes_it_from_the_bse_copy(master, calendar, report, hcl):
    out = run(master, calendar, report, [nse('', 848, 141_484, '2026-09-02', '2026-09-02')], [bse(hcl['bse_code'], 'Shiv Nadar', 848, 141_484, '02/09/2026')])
    p = out[out['is_primary']]
    assert p['exchange'].tolist() == ['nse'] and p['person_id'].tolist() == ['shiv-nadar']


def test_two_staff_selling_the_same_shares_the_same_day_stay_two(master, calendar, report, hcl):
    """Sasken, 29 May 2026: 500 of 500 shares, one paired on both exchanges, the other a different person or another value."""
    code = hcl['bse_code']
    out = run(master, calendar, report, [nse('Asha Rao', 500, 1_132_500, '2026-09-02', '2026-09-02', b=500, tt='Disposal', mode='Market Sale')],
              [bse(code, 'Asha Rao', 500, 1_132_500, '02/09/2026', b=500, tt='DISPOSAL', mode='Market Sale'),
               bse(code, 'Vikram Shah', 500, 1_132_500, '02/09/2026', b=500, tt='DISPOSAL', mode='Market Sale'),
               bse(code, 'Asha R Rao', 500, 1_096_936, '02/09/2026', b=500, tt='DISPOSAL', mode='Market Sale')])
    assert out['is_primary'].sum() == 3
