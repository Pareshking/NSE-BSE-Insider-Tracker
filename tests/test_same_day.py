"""insiders_clean/same_day.py and scripts/same_day_filings.py: owners' trades and pledges read from the filed document. The layouts are
those of real filings of December 2026; the people, the companies and the figures are made up."""
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / 'scripts')]
import same_day_filings as job  # noqa: E402
import scan_readers  # noqa: E402
from insiders_clean import owners_now, same_day  # noqa: E402

FORM = """Dear Sir, we enclose the disclosure received from Alpha Holdings Private Limited, a promoter group entity, in respect of its
acquisition of 7,00,000 equity shares.
Name of the Target Company (TC)      Alpha Pipes Limited
Name(s) of the acquirer and Persons Acting in Concert (PAC)
with the acquirer                    Alpha Holdings Private Limited
Whether the acquirer belongs to Promoter/Promoter group      Yes
Name(s) of the Stock Exchange(s) where the shares of TC are Listed   NSE and BSE
Details of the acquisition / disposal as follows     Number   % w.r.t. total
Before the acquisition/disposal under consideration, holding of:
a) Shares carrying voting rights
  Alpha Holdings Private Limited   1,00,00,000   0.65   0.62
   PACs   43,30,44,594   28.29   26.97
b) Shares in the nature of encumbrance   -   -   -
e) Total (a+b+c+d)   44,30,44,594   28.94   27.59
Details of acquisition/ sale
a) Shares carrying voting rights acquired/ sold
  Alpha Holdings Private Limited   7,00,000   0.05   0.04
e) Total (a+b+c+d)   7,00,000   0.05   0.04
After the acquisition/ sale, holding of:
a) Shares carrying voting rights
  Alpha Holdings Private Limited   1,07,00,000   0.70   0.66
   PACs   43,30,44,594   28.29   26.97
e) Total (a+b+c+d)**   44,37,44,594   28.99   27.63
Mode of acquisition/ sale (e.g. open market/ off-market/ public  Open Market
issue/ rights issue/ preferential allotment/ inter-se transfer etc.).
Date of acquisition/ sale of shares/ VR or date of receipt of  December 28, 2026
intimation of allotment of shares, whichever is applicable
Equity share capital/ total voting capital of the TC before the said  153,06,02,463 Equity Shares
"""
LETTER = """Sub: Acquisition of Shares by Mr. Ravi Verma, Promoter of the Company
We would like to inform you that Mr. Ravi Verma, Promoter, Chairman and Managing Director of the
   Company, has purchased 6,25,000 equity shares of the Company from the open market on December 28,
   2026. Consequently, shareholding of Mr. Ravi Verma and his family in the Company has increased from
   24,28,08,332 equity shares (25.64 %) to 24,34,33,332 equity shares (25.71%) of the Company."""
PLEDGE = """In compliance with Regulation 31(1), Mr. Ravi Verma, Promoter of the Company has disclosed the pledge.
Name of the promoter or PAC on whose shares encumbrance has been   Mr. Ravi Verma (Promoter)
created/released/invoked
Details of the creation/release of encumbrance:
 Promoter holding (1)  already encumbered (2)  Details of events pertaining to encumbrance (3)  Post event holding
 Type of event (creation/ release/ invocation)  Date of creation/ release  Type (pledge/lien/non disposal undertaking/ others)
 Ravi   3,76,75,882   67.85   80,64,100   14.52%   {rows}
 On behalf of Promoters"""
ONE = 'Creation  29.12.2026   Pledge   To cover margin  3,00,000   0.54%   Some Capital   83,64,100   15.06'
TWO = 'Release   30.11.2026 | Release | 9,00,000   1.62%   Lender\n 80,64,100   14.52\n Creation | 30.11.2026 | Pledge | 9,00,000   1.62%   Lender'


def row(**k):
    return {'event_id': 'e1', 'symbol': 'ALPHA', 'isin': 'INE000A01011', 'company': 'Alpha Pipes Limited', 'about': 'stake', 'broadcast_at': '2026-12-28 21:48:09', 'file_url': 'https://x/a.pdf', 'exchange': 'nse', **k}


def test_the_form_gives_the_one_who_traded_not_the_group():
    why, s, e = same_day.read(FORM, row())
    assert why is None and not e
    r = s[0]
    assert (r['acquirer_name'], r['shares_traded'], r['shares_after'], r['post_stake_pct'], r['is_promoter']) == ('Alpha Holdings Private Limited', 700000, 10700000, 0.70, True)
    assert (r['action_type'], r['mode'], r['is_market'], r['regulation'], r['trade_date_to']) == ('Acquisition', 'Open Market', True, None, pd.Timestamp('2026-12-28'))
    assert r['percent_equity_traded'] == pytest.approx(.0458, abs=1e-4)


def test_a_sale_and_a_scan_with_points_for_commas():
    t = FORM.replace('1,07,00,000', '93.00,000').replace('44,37,44,594', '44,23.44,594').replace('has disclosed', '')
    r = same_day.read_stake(t, '2026-12-28')
    assert (r['side'], r['shares'], r['shares_after']) == ('SELL', 700000, 9300000)


@pytest.mark.parametrize('old, new, reason', [
    ('1,07,00,000   0.70', '1,09,00,000   0.70', 'do not add up'),
    ('December 28, 2026', 'December 28, 2024', 'day of the trade')])
def test_what_does_not_add_up_is_not_read(old, new, reason):
    t = FORM.replace(old, new).replace('44,37,44,594', '44,39,44,594') if 'add' in reason else FORM.replace(old, new)
    why, s, e = same_day.read(t, row())
    assert reason in why and not s and not e


def test_the_forms_own_printed_modes_are_not_the_answer():
    assert same_day.how(FORM) == ('Open Market', True)
    assert same_day.how(FORM.replace('public  Open Market', 'public  Inter-se transfer by way of gift')) == ('Gift', False)
    assert same_day.how(FORM.replace('public  Open Market', 'public  Off Market')) == ('Off Market', False)
    assert same_day.how(FORM.replace('public  Open Market', 'public')) == (None, None)
    assert same_day.how('Mode of acquisition / sale (e.g. open market / off-market / preferential allotment/ interse   Open Market\ntransfer etc). Date of acquisition') == ('Open Market', True)


def test_a_plain_letter():
    r = same_day.read_stake(LETTER, '2026-12-28 19:19', 'Alpha Pipes Limited')
    assert (r['name'], r['side'], r['shares'], r['after_pct'], r['is_promoter'], r['is_market'], r['day_to']) == ('Ravi Verma', 'BUY', 625000, 25.71, True, True, pd.Timestamp('2026-12-28'))
    assert same_day.read_stake(LETTER.replace('6,25,000', '6,52,000'), '2026-12-28')['reason']


def test_pledges_are_kept_where_the_table_adds_up():
    r = same_day.read_pledges(PLEDGE.format(rows=ONE), '2026-12-29', 'Alpha Pipes Limited')
    assert r['reason'] is None and r['name'] == 'Ravi Verma'
    x = r['events'][0]
    assert (x['event'], x['kind'], x['shares'], x['left'], x['pct']) == ('Creation', 'Pledge', 300000, 8364100, pytest.approx(.5403, abs=1e-3))
    two = same_day.read_pledges(PLEDGE.format(rows=TWO), '2026-12-08')['events']
    assert [(x['event'], x['shares'], x['left']) for x in two] == [('Release', 900000, 8064100), ('Creation', 900000, 8064100)]
    assert 'add up' in same_day.read_pledges(PLEDGE.format(rows=ONE.replace('83,64,100', '83,46,100')), '2026-12-29')['reason']
    ndu = same_day.read_pledges(PLEDGE.format(rows=ONE.replace('Pledge', 'Non disposal undertaking')), '2026-12-29')
    assert ndu['events'][0]['kind'] == 'Non-disposal undertaking'      # the heading's "(pledge/lien/..." is not the kind


def test_which_filings_are_opened():
    t = 'SEBI (Substantial Acquisition of Shares and Takeovers) Regulations, 2011'
    assert same_day.about(f'Updates Disclosure under Regulation 29(2) of {t}') == 'stake'
    assert same_day.about(f'Disclosure under Regulation 31(1) of {t}') == 'pledge'
    assert same_day.about('Alpha has informed the Exchange regarding Acquisition of Shares by Mr. Ravi Verma, Promoter') == 'stake'
    assert same_day.about('x', 'Disclosures under Reg. 31(1) and 31(2) of SEBI (SAST) Regulations, 2011') == 'pledge'
    for no in ('Closure of Trading Window', f'Disclosure under Regulation 10(6) of {t}', f'Disclosure under Regulation 31(4) of {t}', 'Application under Regulation 31A for re-classification', 'Sale of land', 'Outcome of Board Meeting'):
        assert same_day.about(no) is None, no


def test_nothing_personal_is_kept():
    why, s, _ = same_day.read(FORM + '\nPAN: ABCDE1234F\nHouse No. 21, Some Road, Phone 9876543210', row())
    assert why is None and not any(x in json.dumps(s, default=str) for x in ('ABCDE1234F', 'House No', '9876543210'))


def ann(**k):
    return {'event_id': 'n1', 'symbol': 'ALPHA', 'isin': 'INE000A01011', 'company': 'Alpha Pipes Limited', 'subject': 'Disclosure under Regulation 29(2) of SEBI Takeover Regulations', 'text': '', 'file_url': 'https://x/n1.pdf', 'broadcast_at': '2026-12-28 21:48:09', 'exchange': 'nse', 'subcategory': '', **k}


class Refused(Exception):
    response = type('R', (), {'status_code': 403})()


def test_the_run_reads_once_stops_at_a_refusal_and_keeps_one_row_a_trade():
    want = same_day.wanted(pd.DataFrame([ann(), ann(event_id='b1', exchange='bse', file_url='https://x/b1.pdf', broadcast_at='2026-12-28 22:10:00'), ann(event_id='n2', file_url='https://x/n2.pdf', isin='INE000B01011')]), '2026-12-30')
    asked = []

    def download(url):
        asked.append(url)
        if 'n2' in url:
            raise ValueError('cut off')
        return url
    kw = dict(minutes={'nse': 5, 'bse': 5}, sleep=lambda _: None)
    reads, n = job.run(want, None, download, lambda d, limit=None: (FORM, []), **kw)
    assert n['of_the_window'] == {'ok': 2, 'failed': 1} and len(asked) == 3
    s, e, _ = job.tables(reads)
    assert len(s) == 1 and e.empty and s['is_promoter'].all() and s['listed_on'].iloc[0] == 'nse'
    reads, n = job.run(want, reads, download, lambda d, limit=None: (FORM, []), **kw)
    assert len(asked) == 4 and asked[-1].endswith('n2.pdf')      # only the failed one again
    assert reads.set_index('event_id').loc['n2', 'tries'] == 2

    def refuse(url):
        raise Refused
    reads, n = job.run(want, None, refuse, None, **kw)
    assert n['nse']['refused'] == 403 and n['nse']['asked'] == 1 and reads.empty


def test_a_half_read_scan_is_not_read():
    x = job.read_one(ann(), lambda u: b'', lambda d, limit=None: (FORM, ['pages without text: 3']))
    assert x['status'] == 'part' and x['rows'] is None


def stakes(**k):
    s, _, _ = job.tables(pd.DataFrame([{'status': 'ok', 'rows': json.dumps({'stakes': same_day.read(FORM, row())[1], 'pledges': []}, default=str)}]))
    return s.assign(**k)


def test_a_row_goes_once_the_exchange_lists_the_trade():
    listed = pd.DataFrame([{'symbol': 'ALPHA', 'isin': None, 'shares_acquired': 700000.0, 'trade_date_to': '2026-12-28', 'broadcast_ts': '05-Jan-2027 10:00:00'}])
    assert len(same_day.with_filed(listed, stakes(), 'stake')) == 1                                 # NSE's list has a symbol only
    both = same_day.with_filed(listed.assign(shares_acquired=5.0), stakes(), 'stake')
    assert len(both) == 2 and both['broadcast_ts'].iloc[1] == '28-Dec-2026 21:48:09'                  # a day kept as text is written the list's way
    assert len(same_day.with_filed(pd.DataFrame(), stakes(), 'stake')) == 1 and same_day.with_filed(listed, None, 'stake') is listed


def test_owners_buying_that_the_insider_list_does_not_have():
    t = pd.DataFrame([{'isin': 'INE000A01011', 'side': 'BUY', 'quantity': 100.0, 'trade_date_to': pd.Timestamp('2026-12-28')}])
    x = same_day.owners_not_listed(stakes(), t, '2026-12-29')
    assert x[['side', 'shares', 'filings']].values.tolist() == [['BUY', 700000.0, 1]] and x['people'].iloc[0] == ['Alpha Holdings Private Limited']
    assert same_day.owners_not_listed(stakes(), t.assign(quantity=700000.0), '2026-12-29').empty
    assert same_day.owners_not_listed(stakes(is_market=False), t, '2026-12-29').empty
    assert same_day.owners_not_listed(None, t, '2026-12-29').empty


def test_a_pledge_read_from_the_filing_counts_as_one_whichever_exchange():
    _, _, e = same_day.read(PLEDGE.format(rows=ONE), row(about='pledge', exchange='bse', broadcast_at='2026-12-29 18:26:53'))
    en = pd.DataFrame(e)
    hold = {'INE000A01011': {'quarter_end': pd.Timestamp('2026-09-30'), 'total_shares': 55528000, 'promoter_holding_pct': 67.85, 'promoter_pledge_pct': 0.0}}
    got = owners_now.pledges(hold, en, '2026-12-29')['INE000A01011']
    assert got['sure'] and got['company'] == pytest.approx(.5403, abs=1e-3)


def test_a_layout_is_shown_without_a_name_or_a_number_of_a_person(capsys):
    t = FORM + '\nRavi Verma, House No. 21, Some Road, Pune 411001 PAN ABCDE1234F Ph 9876543210 ravi.verma@mail.com DIN: 01234567'
    job.layouts(pd.DataFrame([{'symbol': 'ALPHA', 'reason': 'r', 'file_url': 'https://x/n1.pdf'}]), ['n1'], lambda u: b'', lambda d, limit=None: (t, []))
    said = capsys.readouterr().out
    assert '1,07,00,000   0.70' in said and 'After the acquisition' in said
    assert not any(x in said for x in ('Ravi', 'Verma', 'verma', 'Some', 'Pune', '411001', 'ABCDE', '98765', '01234567', 'Alpha', 'mail'))


def test_layouts_met_on_the_first_run():
    # a buyer's warrants turned into shares: the shares row counts, not the warrants leaving theirs
    t = FORM.replace('b) Shares in the nature of encumbrance   -   -   -\n', 'd) Warrants/ convertible securities   9,00,000   -   2.0\n').replace('e) Total (a+b+c+d)**', 'd) Warrants/ convertible securities   2,00,000   -   0.4\ne) Total (a+b+c+d)**')
    r = same_day.read_stake(t, '2026-12-28')
    assert (r['side'], r['shares'], r['shares_after']) == ('BUY', 700000, 10700000)
    # a group's total, the same before and after a gift inside it
    g = FORM.replace('1,07,00,000   0.70', '1,00,00,000   0.65').replace('44,37,44,594', '44,30,44,594')
    assert 'inside one group' in same_day.read_stake(g, '2026-12-28')['reason']
    # a scan that lost the row of shares moved: the difference counts only if the filing names it
    lost = """acquisition of {} equity shares. Name of the Target Company (TC) Alpha Pipes Limited
Name(s) of the acquirer and Persons Acting in  Ravi Verma
Concert (PAC) with the acquirer
Whether the acquirer belongs to Promoter group Yes
Before the xxqui/sale under
consideration, holding of: a) Shares 28,85,786 14.41 14.41
Details of acquisition a) Shares ae ae
After the acquisition, holding of: a) Shares 28,95,786 14.46 14.46
Mode of acquisition Open Market Date of acquisition 23" December 2026 Equity share capital"""
    r = same_day.read_stake(lost.format('10,000'), '2026-12-24', 'Alpha Pipes Limited')
    assert (r['shares'], r['name'], r['day_to']) == (10000, 'Ravi Verma', pd.Timestamp('2026-12-23'))
    assert same_day.read_stake(lost.format('12,000'), '2026-12-24')['reason']


def test_other_owners_listed_after_the_event_never_make_it_add_up():
    others = '\n'.join(f'Owner {k}   {n:,}   0.10' for k, n in enumerate(range(1_000_000, 9_000_000, 37_100)))
    assert 'add up' in same_day.read_pledges(PLEDGE.format(rows=ONE.replace('83,64,100', '83,46,100') + '\n' + others), '2026-12-29')['reason']


def test_an_owner_whose_name_a_scan_lost_is_still_an_owner():
    t = FORM.replace('Alpha Holdings Private Limited', '|| ~').replace('disclosure received from || ~, a', 'disclosure of a')
    assert same_day.read(t, row())[1][0]['acquirer_name'] == same_day.NO_NAME
    other = t.replace('group      Yes', 'group      No').replace('a promoter group entity', 'a holder')
    got = same_day.read(other, row())   # someone else trading in the market is a holder; off the market it may be a lender's agent, which only the name tells
    assert got[1][0]['acquirer_name'] == same_day.NO_NAME_OTHER and not got[1][0]['is_promoter']
    assert got[1][0]['acquirer_id'] != same_day.read(other, {**row(), 'isin': 'INE999Z01011'})[1][0]['acquirer_id']   # nobody is the same person in two companies for having no name
    assert 'name' in same_day.read(re.sub('open market(?! ?/)', 'off market', other, flags=re.I), row())[0]


def test_three_releases_in_a_row_each_starting_from_the_last():
    t = """In compliance with Regulation 31(2), Alpha Holdings Private Limited has disclosed the release.
Name of the promoter or PAC on whose shares encumbrance has been created/released/invoked   Alpha Holdings Private Limited
Details of the creation/invocation/release of encumbrance:  18.12.2026, 22.12.2026 and 24.12.2026
Name of the promoter   holding (1)   already encumbered (2)   Details of events (3)   Post event holding
Beta   1,56,49,495  13.26%  1,37,02,525  11.61%  -  -  -  -  1,37,02,525  11.61%
Alpha  1,53,50,400  13.00%  1,53,50,400  13.00%  Release  18.12.2026  Pledge  9,50,000  Release  of  pledge  0.80%  Lender 1,44,00,400  12.20%
  creation of fresh pledge over an equal number of shares by Beta
  on  18.12.2026  1,44,00,400  12.20%  Release  22.12.2026  Pledge  9,50,000  Release  of  pledge  0.80%  Lender 1,34,50,400  11.39%
  1,34,50,400  11.39%  Release  24.12.2026  Pledge  3,00,000  Release  of  pledge  0.25%  Lender 1,31,50,400  11.14%
Signature"""
    got = same_day.read_pledges(t, '2026-12-24')
    assert got['reason'] is None, got
    assert [(x['event'], x['shares'], x['day'].day) for x in got['events']] == [('Release', 950000, 18), ('Release', 950000, 22), ('Release', 300000, 24)]
    assert got['events'][-1]['left'] == 13150400


def test_a_scanned_pledge_row_with_a_clipped_word():
    t = """Details of events  Promoter holding (1)  already encumbered (2)  (2)+(3)
Alpha 15,45,962 0.39 2,00,000 0.05 Creatio 24/12/2026Pledge Exchange & Securities | 10,00,000 | 0.25 Limited 12,00,000 0.30
Beta 29,79,278 0.74
Gamma 5,69,64,966 14.22 | 4,48,02,734"""
    x = same_day.read_pledges(t, '2026-12-26')['events'][0]
    assert (x['event'], x['shares'], x['left'], round(x['pct'], 2)) == ('Creation', 1000000, 1200000, .25)


def test_a_neighbours_figures_never_add_up_to_an_event():
    # two owners swap a pledge; the second row lost its total: nothing is made from the first one's numbers
    t = """Name of the promoter  holding (1)  already encumbered (2)  Details of events (3)  Post event holding
Alpha 1,56,49,495 13.26% 1,37,02,525 11.61% Release 18.12.2026 Pledge 9,50,000 0.80% Lender 1,27,52,525 10.81%
Beta 1,53,50,400 13.00% 1,34,50,400 11.39% Creation 22.12.2026 Pledge 13,02,125 1.10% Lender
Gamma 1,14,02,525 9.66% - - 1,14,02,525 9.66%"""
    assert 'add up' in same_day.read_pledges(t, '2026-12-24')['reason']


def test_what_the_old_reader_read_is_checked_again_and_a_failed_check_loses_nothing():
    assert set(same_day.GOOD_SINCE.values()) == {12} and same_day.TRIED_SINCE == 12      # scans were read by one weak reader before 12
    old = pd.DataFrame([{'event_id': 'n1', 'status': 'ok', 'version': 11, 'about': 'stake', 'broadcast_at': '2026-12-28T10:00:00', 'rows': '{}'}])

    def cut(url):
        raise ValueError('cut off')
    reads, n = job.run(pd.DataFrame([{**row(), 'event_id': 'n1', 'exchange': 'nse'}]), old, cut, None, {'nse': 5, 'bse': 5}, sleep=lambda s: None)
    assert n['nse']['asked'] == 1 and reads[['status', 'version', 'rows']].values.tolist() == [['ok', 11, '{}']]


# ---- the 66 forms of December 2026 whose figures "did not add up" (31 Dec 2026): made-up names and numbers in the same layouts --------

def _form(before, moved, after, heading='Details of acquisition/sale\n', after_heading='After the acquisition/sale, holding of:\n', day='17-12-2026'):
    others = 'b) Shares in the nature of encumbrance - - -\nc) Warrants/convertible securities/any other instrument that entitles the acquirer to receive shares carrying voting rights in the TC\n'
    return (f'Name of the Target Company (TC) Made Up Limited\nBefore the acquisition under consideration, holding of:\n{before}\n{others}'
            f'{heading}{moved}\n{others}{after_heading}{after}\n{others}'
            f'Mode of acquisition / sale (e.g. open market / off-market) Open market\nDate of acquisition / sale of shares {day}\nEquity share capital 1,00,00,000\n')


ROW = 'a) Shares carrying voting rights '


def _got(text):
    x = same_day.read_stake(text, '2026-12-20')
    return x['reason'] or (x['side'], x['shares'], x['shares_after'], x['after_pct'])


def test_a_form_without_the_middle_heading_is_read_from_its_rows():
    text = _form(f'{ROW}2,00,000 2.00 2.00\ne) Total 2,00,000 2.00 2.00', f'{ROW}acquired 50,000 0.50 0.50', f'{ROW}2,50,000 2.50 2.50', heading='')
    assert _got(text) == ('BUY', 50_000, 250_000, 2.5)
    assert _got(text.replace('After the acquisition/sale, holding of:\n', '')) == ('BUY', 50_000, 250_000, 2.5)
    assert 'add up' in _got(text.replace('After the acquisition/sale, holding of:\n', '').replace('2,50,000 2.50', '2,50,000 9.50'))   # no headings, and the percentages do not bear it out


def test_a_number_split_by_the_page_or_with_a_footnote_mark_is_mended():
    assert _got(_form(f'{ROW}9,03,16,39 1 25.39 25.39', f'{ROW}acquired 83,868 0.02 0.02', f'{ROW}9,04,00,25 9 25.41 25.41')) == ('BUY', 83_868, 90_400_259, 25.41)
    assert _got(_form(f'{ROW}6,038,4861 5.7744%1', f'{ROW}sold -2,152,676 -2.0625%', f'{ROW}3,885,810 3.7119%')) == ('SELL', 2_152_676, 3_885_810, 3.7119)


def test_a_tiny_first_holding_and_a_sale_of_everything():
    assert _got(_form(f'{ROW}10 0.00 0.00', f'{ROW}acquired 1,48,650 1.49 1.49', f'{ROW}1,48,660 1.49 1.49')) == ('BUY', 148_650, 148_660, 1.49)
    assert _got(_form(f'{ROW}3,02,500 3.03 3.03', f'{ROW}sold 3,02,500 3.03 3.03', f'{ROW}Nil Nil Nil')) == ('SELL', 302_500, 0, 0.0)
    assert _got(_form(f'{ROW}Nil Nil Nil', f'{ROW}acquired 3,02,500 3.03 3.03', f'{ROW}3,02,500 3.03 3.03')) == ('BUY', 302_500, 302_500, 3.03)


def test_a_holding_lost_by_a_scan_is_never_taken_as_nothing():
    lost = _form(f'{ROW}%', f'{ROW}sold 3,02,500', f'{ROW}3,02,500 3.03 3.03').replace(' - - -', '')
    assert 'add up' in _got(lost)
    assert 'add up' in _got(_form(f'{ROW}3,02,500 3.03 3.03', f'{ROW}3,02,500 3.03 3.03', f'{ROW}~~').replace(' - - -', ''))


def test_a_number_lost_by_a_scan_is_worked_out_only_when_the_percentages_leave_one_answer():
    total = 'e) Total '
    before, after = (f'{ROW}{x}\n{total}{x}' for x in ('28,85,786 14.41', '28,95,786 14.46'))
    assert _got(_form(before, f'{ROW}~~', after)) == ('BUY', 10_000, 2_895_786, 14.46)
    assert 'add up' in _got(_form(before, f'{ROW}~~', after.replace('14.46', '15.46')))
    moved, after = (f'{ROW}{x}\n{total}{x}' for x in ('2,70,975 0.05', '43,76,76,799 74.27'))
    assert _got(_form(f'{ROW}3,74,05,824 74.22', moved, after)) == ('BUY', 270_975, 437_676_799, 74.27)
    assert 'add up' in _got(_form(f'{ROW}3,74,05,824 74.27', moved.replace('2,70,975', '2,975'), after))   # too small to tell a purchase from a sale


def test_the_reason_says_what_the_filing_is():
    assert _got(_form(f'{ROW}5700 0.04 0.04', f'{ROW}acquired 22 0.0002 0.0002', f'{ROW}5722 0.04 0.04')) == 'fewer than 100 shares moved'
    assert _got(_form(f'{ROW}As per Annexure', f'{ROW}acquired As per Annexure', f'{ROW}As per Annexure')) == 'the figures are only in an annexure'
    gave = _form(f'{ROW}\nOne 5,00,000 5.00\nTwo 2,00,000 2.00', f'{ROW}\nOne 1,00,000 1.00', f'{ROW}\nOne 4,00,000 4.00\nTwo 3,00,000 3.00')
    assert 'inside one group' in _got(gave)


def test_the_forms_own_printed_list_is_never_the_mode():
    text = 'Before the acquisition, holding\nMode of acquisition / sale (e.g. open market / inter-se transfer etc) ~~\nDate of acquisition December.17,2026'
    assert same_day.how(text) == (None, None) and [d.day for d in same_day.dates('December.17,2026 and December 18;2026')] == [17, 18]


def test_the_day_is_read_where_the_next_label_is_lost():
    text = _form(f'{ROW}2,65,474 2.49%', f'{ROW}acquired 44,64,812 41.93%', f'{ROW}47,30,286 44.42%').replace('Equity share capital 1,00,00,000', 'before the said deal\n' + 'notes to the form ' * 60)
    assert _got(text) == ('BUY', 4_464_812, 4_730_286, 44.42)
    signed = text.replace('before the said deal', 'whichever is applicable\nDate: 18.12.2026')
    assert same_day.read_stake(signed, '2026-12-20')['day_to'].day == 17   # never the day it was signed
    boxed = _form(f'{ROW}13,07,000 1.65', f'{ROW}50,000 0.06', f'{ROW}12,57,000 1.58', day='/ VR or | Date: 17.12.2026') + 'Date: 19.12.2026'
    assert same_day.read_stake(boxed, '2026-12-20')['day_to'].day == 17


def test_a_holding_diluted_by_new_shares_is_not_a_sale():
    """Shalimar Paints, 22 Dec 2026: the promoter's shares stayed the same, its percentage fell from 52.85 to 8.29. Read once as "sold everything"."""
    held = 'a) Shares carrying voting rights 4,42,42,921'
    warrants = 'd) Warrants / convertible securities / any other\ninstrument that entitles the acquirer to receive\nNil Nil Nil\nshares carrying voting rights in the TC (specify\nholding in each category)\n'
    text = (f'Before the acquisition / disposal under consideration, holding of:\n{held} 52.85% 52.85%\n{warrants}e) Total 4,42,42,921 52.85% 52.85%\n'
            f'Details of acquisition / sale:\na) Shares carrying voting rights acquired / sold(1) Nil Nil Nil\n{warrants}e) Total Nil Nil Nil\n'
            f'After the acquisition / sale, holding of:\n{held} 8.29% 7.22%\n{warrants}e) Total 4,42,42,921 8.29% 7.22%\n'
            'Mode of acquisition / sale (e.g. open market) preferential allotment\nDate of acquisition / sale of shares December 17, 2026\nEquity share capital 53,35,59,988\n')
    assert _got(text) == 'no shares moved: only the share of the company changed'
    assert 'SELL' not in _got(text.replace('acquired / sold(1) Nil Nil Nil', 'acquired / sold(1)'))


def test_a_date_typed_without_a_space_keeps_its_year():
    text = _form(f'{ROW}86475 0.5781%', f'{ROW}acquired 1200 0.0080%', f'{ROW}87675 0.5861%', day='December 16,2026')
    assert _got(text) == ('BUY', 1200, 87_675, 0.5861)


# ---- pledges told by their day and their sum, and sideways scans (31 Dec 2026) ------------------------------------------------------

BY_DAY = """Name of the promoter  holding (1)  already encumbered (2)  Details of events (3)  Post event holding
Alpha  4,32,96,000  4.52  1,07,59,774  1.12  -  -  -  -  1,07,59,774  1.12
Beta  19,00,00,000  20.00  4,75,00,000  5.00  23.12.2026  Pledge  {}  {}  {}  {}  {}  Lender
Gamma  43,70,000  0.46  0  0.00  -  -  -  0  0.00
Date: 24.12.2026"""


def _day(*a):
    return same_day.read_pledges(BY_DAY.format(*a), '2026-12-24')


def test_a_pledge_whose_event_word_stands_elsewhere_is_told_by_its_sum():
    e = _day('19,00,000', '0.20', '4,94,00,000', '5.20', 'Creation')['events'][0]
    assert (e['event'], e['shares'], e['had'], e['left'], str(e['day'])[:10]) == ('Creation', 1900000, 47500000, 49400000, '2026-12-23')
    e = _day('19,00,000', '0.20', '4,56,00,000', '4.80', '')['events'][0]
    assert (e['event'], e['left'], e['left_pct']) == ('Release', 45600000, 4.8)


def test_a_sum_that_fails_or_a_word_against_it_gives_nothing():
    assert _day('19,00,000', '0.20', '4,94,00,001', '5.20', 'Creation')['reason']
    assert _day('19,00,000', '0.90', '4,94,00,000', '5.90', 'Creation')['reason']   # neither the event's percentage nor the total's fits
    assert _day('19,00,000', '0.20', '4,94,00,000', '5.20', 'Release')['reason']


def test_a_percentage_of_something_else_is_worked_out_when_the_sum_and_both_holdings_fit():
    e = _day('19,00,000', '0.90', '4,94,00,000', '5.20', 'Creation')['events'][0]   # Tembo printed the share of the owner's own holding
    assert (e['shares'], e['had'], e['left'], e['pct'], e['left_pct']) == (1900000, 47500000, 49400000, 0.2, 5.2)


def test_a_lenders_release_is_no_sale():
    moved = 'NIL NIL NIL\nd) Shares encumbered / invoked / released by the acquirer 7,00,000 0.62% 0.62%\ne) Total'
    start = FORM.lower().find('details of acquisition')
    end = FORM.find('7,00,000', start)
    text = FORM[:end] + moved + FORM[FORM.index('\n', end):]
    assert 'no shares moved' in same_day.read_stake(text, '2026-12-29')['reason']


def test_two_owners_who_sold_the_same_number_are_two_trades():
    r = lambda n, after: {'isin': 'X', 'shares_traded': 145350, 'action_type': 'Sale', 'shares_after': after, 'trade_date_to': pd.Timestamp('2026-12-23'), 'acquirer_name': n}  # noqa: E731
    n = lambda *rows: len(same_day.tidy(pd.DataFrame(rows), pd.DataFrame())[0])  # noqa: E731
    assert n(r('Asha Rao', 1), r('Vikram Rao', 2), r('Meena Rao', 3)) == 3
    assert n(r('Mr. Asha Rao', 1), r('Asha K Rao', 2)) == 1 and n(r('Asha Rao', 1), r('Vikram Rao and others', 2)) == 1 and n(r('Asha Rao', 1), r(same_day.NO_NAME, 2)) == 1


def test_a_nil_beside_warrants_does_not_make_a_sale_a_pledge():
    rest = '\nb) VRs acquired /sold otherwise than by shares NIL NIL\nd) Shares encumbered / invoked / released by the acquirer NIL NIL\n'
    at = FORM.index('\n', FORM.index('7,00,000', FORM.index('Details of acquisition/')))
    lost = FORM[:at].rsplit('7,00,000', 1)[0] + '00.000   0.05   0.04'   # Symbiotec: the scan lost the number in its own row, the total has it
    assert same_day.read_stake(lost + rest + FORM[at:], '2026-12-29')['shares'] == 700000


def test_a_day_that_lost_its_first_digit_and_a_range_of_years():
    day = lambda d, end='': same_day.read_stake(FORM.replace('December 28, 2026', d) + end, '2026-12-26')  # noqa: E731
    assert str(day('3/12/2026', '\nPlace: Surat\nDate: 23/12/2026')['day_to'])[:10] == '2026-12-23'
    assert str(day('3/12/2026', '\nPlace: Surat\nDate: 24/12/2026')['day_to'])[:10] == '2026-12-03'
    lost = FORM.replace('Date of acquisition/ sale of shares/ VR or date of receipt of', 'xx').replace('December 28, 2026', '3/12/2026')   # RPEL: the label itself is misread
    assert str(same_day.read_stake(lost + '\nPlace: Surat\nDate: 23/12/2026', '2026-12-26')['day_to'])[:10] == '2026-12-23'
    assert 'years' in day('28/05/2018 to 21/12/2026')['reason'] and 'years' in day('28.01.2021   — 21.12.2026')['reason']   # VSSL


def test_only_a_filing_named_again_is_reopened(monkeypatch):
    old = pd.DataFrame([{'event_id': x, 'status': 'not_read', 'version': same_day.TRIED_SINCE, 'about': 'stake', 'broadcast_at': f'2026-12-28T10:00:0{i}'} for i, x in enumerate('ab')])
    monkeypatch.setattr(same_day, 'AGAIN', {'2026-12-28T10:00:01'})
    monkeypatch.setattr(same_day, 'VERSION', same_day.TRIED_SINCE + 1)
    want = pd.DataFrame([{**row(), 'event_id': x, 'exchange': 'nse'} for x in 'ab'])
    _, n = job.run(want, old, lambda u: b'', lambda d, limit=None: ('', []), {'nse': 5, 'bse': 5}, sleep=lambda s: None)
    assert n['nse']['already_read'] == 1 and n['nse']['asked'] == 1


class Scans:
    """Readers that say what they are told."""
    def __init__(self, up=('indra', 'openocr', 'ocria'), **said):
        self.up, self.said, self.asked = list(up), said, []

    def ready(self):
        if len(self.up) < 2:
            raise scan_readers.ReadersDown('did not start')
        return self.up

    def ask(self, names, data, n):
        self.asked += names
        return {k: self.said.get(k, '') for k in names}


OTHER_FORM = FORM.replace('1,07,00,000', '1,08,00,000').replace('7,00,000', '8,00,000')


def scan(monkeypatch, layer='', old=None, is_scan=True, pages=3, **said):
    monkeypatch.setattr(scan_readers, 'pages', lambda d: (pages, is_scan))
    s = Scans(**said)
    return job.read_one(row(), lambda u: b'', lambda d, limit=None: (layer, []), s, old), s.asked


def test_a_scan_is_kept_only_when_two_readings_agree(monkeypatch):
    bad = 'x y z ' * 60
    assert same_day.read(OTHER_FORM, row())[0] is None
    x, asked = scan(monkeypatch, indra=FORM, openocr=FORM)
    assert (x['status'], x['read_by'], asked) == ('ok', 'indra+openocr', ['indra', 'openocr'])        # the third is not needed
    x, asked = scan(monkeypatch, indra=bad, openocr=FORM, ocria=FORM)
    assert x['read_by'] == 'openocr+ocria' and len(asked) == 3
    assert scan(monkeypatch, indra=FORM)[0]['reason'] == 'only one reader could read the scan'
    assert scan(monkeypatch, indra=FORM, openocr=OTHER_FORM)[0]['reason'] == 'two readings of the scan do not agree'
    x, _ = scan(monkeypatch, indra=FORM, openocr=OTHER_FORM, ocria=OTHER_FORM)                           # two against one
    assert json.loads(x['rows'])['stakes'][0]['shares_traded'] == 800000
    assert scan(monkeypatch, layer=FORM, indra=FORM)[0]['read_by'] == 'layer+indra'                  # the scanner's own text is one reading
    assert scan(monkeypatch, layer=FORM)[0]['status'] == 'not_read'
    assert scan(monkeypatch, layer=FORM, is_scan=False) [0]['read_by'] == 'text' and scan(monkeypatch, layer=FORM, is_scan=False)[1] == []
    assert '25 pages' in scan(monkeypatch, pages=26, indra=FORM, openocr=FORM)[0]['reason']


def test_the_reading_that_lost_the_fewest_words_is_kept(monkeypatch):
    mode = lambda x: json.loads(x['rows'])['stakes'][0]['is_market']  # noqa: E731
    lost, off = FORM.replace('Open Market\n', '\n'), FORM.replace('public  Open Market\n', 'public  Off Market\n')
    assert mode(scan(monkeypatch, indra=lost, openocr=FORM)[0]) is None                                # one reader alone never makes it a purchase on the market
    x, asked = scan(monkeypatch, indra=lost, openocr=FORM, ocria=FORM)                                 # the third settles it
    assert mode(x) is True and asked == ['indra', 'openocr', 'ocria']
    assert mode(scan(monkeypatch, indra=lost, openocr=FORM, ocria=off)[0]) is None and mode(scan(monkeypatch, indra=lost, openocr=off)[0]) is False
    rows = lambda t: json.loads(json.dumps(job.read_one(row(), lambda u: b'', lambda d, limit=None: (t, []))['rows']))  # noqa: E731
    old = lambda t, v: {'status': 'ok', 'version': v, 'rows': rows(t)}  # noqa: E731
    assert mode(scan(monkeypatch, old=old(off, 12), indra=FORM, openocr=FORM)[0]) is None               # the earlier reading said it was not
    assert mode(scan(monkeypatch, old=old(FORM, 12), indra=lost, openocr=FORM)[0]) is None               # what today's readers said before is no second voice
    assert mode(scan(monkeypatch, old=old(FORM, 11), indra=lost, openocr=FORM)[0]) is True
    assert mode(scan(monkeypatch, indra=off, openocr=off)[0]) is False and mode(scan(monkeypatch, indra=off, openocr=FORM)[0]) is None


def test_shares_passed_inside_the_group_are_no_purchase_on_the_market():
    """543860, 29 Dec 2026: one owner's 63.8 lakh shares went to two others; a scan called both sides "open market"."""
    one = lambda a, n, pct, **k: {'isin': 'INE1', 'trade_date_to': '2026-12-29', 'action_type': a, 'shares_traded': n, 'percent_equity_traded': pct, 'is_promoter': True, 'is_market': True, 'mode': 'Open Market', 'from_scan': True, **k}  # noqa: E731
    got = lambda *rs: same_day.not_on_market(pd.DataFrame(list(rs)))['is_market'].isna().tolist()  # noqa: E731
    assert got(one('Acquisition', 4464812, 20), one('Acquisition', 1903491, 17), one('Sale', 6378303, -24, is_market=None)) == [True, True, True]
    assert got(one('Acquisition', 286000, 2), one('Sale', 271559, -2)) == [False, False]                  # Mitsu: both were in the market, and not the same shares
    assert got(one('Acquisition', 4464812, 41.9)) == [True] and got(one('Acquisition', 4464812, 41.9, from_scan=False)) == [False]


def test_a_scan_that_one_reader_called_a_market_trade_is_opened_again(monkeypatch):
    monkeypatch.setattr(scan_readers, 'pages', lambda d: (2, True))
    want = pd.DataFrame([{**row(), 'event_id': x, 'exchange': 'nse', 'file_url': x} for x in ('scan', 'typed')])
    have = pd.DataFrame([{**row(), 'event_id': x, 'version': 12, 'status': 'ok', 'read_by': b, 'rows': '{"stakes": [{"is_market": true}], "pledges": []}'} for x, b in (('scan', 'indra+openocr'), ('typed', 'text'))])
    _, n = job.run(want, have, lambda u: b'', lambda d, limit=None: ('', []), {'nse': 5, 'bse': 5}, sleep=lambda s: None, scans=Scans(indra=FORM, openocr=FORM))
    assert n['nse']['asked'] == 1 and n['nse']['already_read'] == 1


def test_an_owner_to_one_reader_and_not_to_another_is_no_agreement(monkeypatch):
    assert scan(monkeypatch, indra=FORM, openocr=FORM.replace('Promoter/Promoter group      Yes', 'Promoter/Promoter group      No').replace(', a promoter group entity,', ''))[0]['status'] == 'not_read'


def test_what_was_read_before_stands_until_a_reader_says_otherwise(monkeypatch):
    old = {'status': 'ok', 'rows': json.loads(json.dumps(job.read_one(row(), lambda u: b'', lambda d, limit=None: (FORM, []))['rows']))}
    assert scan(monkeypatch, old=old)[0]['read_by'] == 'before'
    assert scan(monkeypatch, old=old, indra=FORM)[0]['read_by'] == 'before+indra' or scan(monkeypatch, old=old, indra=FORM)[0]['read_by'] == 'indra+before'
    years = FORM.replace('December 28, 2026', '28.01.2021 — 28.12.2026')
    assert 'years' in scan(monkeypatch, old=old, indra=years, openocr=years)[0]['reason']                 # two say it is no one day's trade
    assert scan(monkeypatch, old=old, indra=OTHER_FORM)[0]['reason'] == 'two readings of the scan do not agree'
    assert json.loads(scan(monkeypatch, old=old, indra=OTHER_FORM, openocr=OTHER_FORM)[0]['rows'])['stakes'][0]['shares_traded'] == 800000


def test_scans_wait_when_the_readers_do_not_start_and_the_rest_is_read(monkeypatch):
    monkeypatch.setattr(scan_readers, 'pages', lambda d: (2, d == b'scan'))
    want = pd.DataFrame([{**row(), 'event_id': x, 'exchange': 'nse', 'file_url': x} for x in ('scan', 'typed')])
    reads, n = job.run(want, None, lambda u: u.encode(), lambda d, limit=None: ('' if d == b'scan' else FORM, []), {'nse': 5, 'bse': 5}, sleep=lambda s: None, scans=Scans(up=['indra']))
    assert reads['event_id'].tolist() == ['typed'] and n['readers_down'] and n['nse']['left_for_next_run'] == 1


def test_a_row_says_whether_it_came_off_a_scan():
    one = {'status': 'ok', 'rows': json.dumps({'stakes': same_day.read(FORM, row())[1], 'pledges': []}, default=str)}
    got = lambda by: job.tables(pd.DataFrame([{**one, 'read_by': by}]))[0]['from_scan'].iloc[0]  # noqa: E731
    assert got('indra+openocr') == True and got('text') == False and got(None) is None and same_day.scanned({'from_scan': True}) and not same_day.scanned({'from_scan': float('nan')})  # noqa: E712
    assert not same_day.owners_not_listed(stakes(), None, '2026-12-29')['scan'].iloc[0] and same_day.owners_not_listed(stakes(from_scan=True), None, '2026-12-29')['scan'].iloc[0]


def test_a_reader_is_a_program_of_its_own_that_can_fail(tmp_path):
    prog = tmp_path / 'r.py'
    prog.write_text("import json,sys\nif sys.argv[1]=='openocr': sys.exit(1)\nprint(json.dumps({'ready':sys.argv[1]}),flush=True)\nfor l in sys.stdin:\n    d=open(l.strip(),'rb').read()\n    if d==b'die': sys.exit(1)\n    print(json.dumps({'text':sys.argv[1]+' '+d.decode()}),flush=True)\n")
    r = scan_readers.Readers(tmp_path, lambda python, name: [sys.executable, str(prog), name])
    assert r.ready() == ['indra', 'ocria'] and r.broken == {'openocr': 'did not start'}
    assert r.ask(['indra', 'ocria'], b'page', 1) == {'indra': 'indra page', 'ocria': 'ocria page'}
    assert r.ask(['indra'], b'die', 1) == {'indra': ''} and r.ask(['indra'], b'page', 1) == {'indra': 'indra page'}      # started again
    r.close()
    none = scan_readers.Readers(tmp_path, lambda python, name: [str(tmp_path / 'nothing')])
    with pytest.raises(scan_readers.ReadersDown):
        none.ready()


def test_a_reader_gets_no_password_and_no_network():
    cmd = scan_readers._alone('py', 'indra')
    assert 'unshare' in cmd and cmd[cmd.index('unshare') + 1] == '-n' and cmd[cmd.index('env') + 1] == '-i' and not any(x.startswith(('R2_', 'CLOUDFLARE')) for x in cmd)


def test_words_level_on_the_page_make_one_line_and_a_picture_is_a_scan():
    box = lambda x, y, w=40: [(x, y), (x + w, y), (x + w, y + 10), (x, y + 10)]  # noqa: E731
    assert scan_readers.rows([(box(200, 1), '7,00,000'), (box(0, 0), 'Shares'), (box(45, 0), 'sold'), (box(0, 30), 'Total')]) == 'Shares sold   7,00,000\nTotal'
    import pymupdf
    typed = pymupdf.open()
    typed.new_page().insert_text((50, 50), 'The number of shares held before the sale by the promoter\n' * 3)
    assert scan_readers.pages(typed.tobytes()) == (1, False) and scan_readers.pages(b'<x>') == (0, False)
    pix = typed[0].get_pixmap()
    typed[0].insert_image(typed[0].rect, pixmap=pix)       # a scanner's page: a picture with text behind it
    assert scan_readers.pages(typed.tobytes()) == (1, True)


def test_owners_who_release_everything_on_the_same_day_each_keep_a_row():
    t = """Name of the promoter  holding (1)  already encumbered (2)  Details of events (3)  Post event holding
Alpha | 50,00,000 2.50  2,00,000 0.10 Release 15-12-2026 Release of pledge 2,00,000 0.10 | Lender 0 0
Beta | 1,00,00,000 5.00 10,00,000 0.50 Release | 16.12.2026 Release of pledge 10,00,000 | 0.50 Lender | 0 0
Gamma | 40,00,000 2.00  2,00,000 0.10 Release 15.12.2026 Release of pledge 2,00,000 0.10 | Lender | 0 0
Date: 18-12-2026"""
    x = same_day.read_pledges(t, '2026-12-18')
    assert [(e['event'], e['shares'], e['left']) for e in x['events']] == [('Release', 200000, 0), ('Release', 1000000, 0), ('Release', 200000, 0)]
    assert x['name'] is None   # three owners: no one name for all
    _, _, e = same_day.read(t, {**row(), 'about': 'pledge', 'broadcast_at': '2026-12-18T10:00:00'})
    twice = pd.DataFrame(e + [{**r, 'attachment': 'the other exchange'} for r in e])
    assert len(same_day.tidy(pd.DataFrame(), twice)[1]) == 3


def test_a_pledge_day_that_is_misread_or_has_lost_its_figures_gives_nothing():
    head = 'Name of the promoter  holding (1)  already encumbered (2)  Details of events (3)  Post event holding\n'
    a = 'Alpha 5,00,00,000 50.00 80,00,000 8.00 {} Undertaking 50,00,000 5.00 1,30,00,000 13.00 given\n'
    b = 'Alpha 5,00,00,000 50.00 1,30,00,000 13.00 {} Undertaking 10,00,000 1.00 1,40,00,000 14.00 given\n'
    assert len(same_day.read_pledges(head + a.format('21-12-2026') + b.format('22-12-2026'), '2026-12-24')['events']) == 2
    assert same_day.read_pledges(head + a.format('21-12-2026') + b.format('2-12-2026'), '2026-12-24')['reason']
    assert same_day.read_pledges(head + a.format('21-12-2026') + 'Beta Creation of 22-12-2026 Pledge lender\n', '2026-12-24')['reason']


def test_a_pledge_in_a_stake_form_is_no_purchase():
    t = FORM.replace('Before the acquisition', 'There is no acquisition or disposal of shares, the form is for a pledge.\nBefore the acquisition', 1)
    assert t != FORM and 'no shares moved' in same_day.read_stake(t, '2026-12-28')['reason']


def test_a_misread_percentage_is_put_right_by_the_company_s_own_count():
    f = _form(ROW + '21,12,000 2.2 21.12', ROW + 'sold 21,12,000 21.12 21.12', ROW + 'Nil Nil Nil').replace('Details of acquisition/sale', 'Details of sale')
    assert same_day.read_stake(f, '2026-12-18')['pct'] == 21.12


def test_the_answer_on_owner_or_not_is_found_where_it_stands():
    q = 'the acquirer belongs to Promoter/Promoter group'
    assert same_day.promoter(f'Name\nPROMOTER GROUP\nWhether {q}\nNSE') is True
    assert same_day.promoter(f'3 Wheather {q}\nYes\nName of the stock') is True and same_day.promoter(f'Wheather {q} No\nName of the stock') is False
    big = FORM.replace('group      Yes', 'group      ').replace('a promoter group entity', 'a holder').replace('0.70', '30.70').replace('0.65', '30.65')
    assert 'owner' in same_day.read(big, row())[0]


def test_a_stocks_code_is_no_name():
    """RPEL, 23 Dec 2026: the readers put the seller's name above its label, and "NSE Company Symbol: RPEL" became the name of every seller."""
    form = lambda n: f'Name of the Target Company (TC)\nRaghav Ltd\nBSE Scrip Code: #\nNSE Company Symbol: RAGH\n{n}\nName(s) of the Seller\nWhether the Seller belongs to Promoter/Promoter group  Yes'  # noqa: E731
    assert same_day.who(form('Asha Rao'), 'Raghav Ltd') == 'Asha Rao' and same_day.who(form('Vikram Rao'), 'Raghav Ltd') == 'Vikram Rao'


def test_a_reading_with_an_old_fault_is_opened_again():
    r = lambda **k: json.dumps({'stakes': [{'acquirer_name': 'Asha Rao', 'is_market': True, 'percent_equity_traded': .4, **k}], 'pledges': []})  # noqa: E731
    assert not job._in_doubt(r()) and job._in_doubt(r(acquirer_name='NSE Company Symbol: RPEL')) and job._in_doubt(r(percent_equity_traded=-2.02)) and not job._in_doubt(None)


def test_a_scan_does_not_count_for_a_company_and_says_so():
    from insiders_clean import plain_words as w
    t = pd.DataFrame({'isin': ['A', 'B', 'C'], 'from_scan': [True, False, None]})
    assert same_day.no_scans(t)['isin'].tolist() == ['B', 'C']
    assert same_day.no_scans(t[['isin']]) is not None and len(same_day.no_scans(t[['isin']])) == 3 and same_day.no_scans(None) is None
    f = {'just_filed': {'side': 'BUY', 'pct': 1.2, 'day': pd.Timestamp('2026-12-30'), 'scan': True}}
    assert 'scanned letter' in w.just_filed_said(f)
    f['just_filed']['scan'] = False
    assert 'scanned letter' not in w.just_filed_said(f)


def test_every_stored_reading_a_new_rule_changes_is_listed_without_names():
    import json

    import same_day_filings as sf
    row = lambda q: json.dumps({'stakes': [{'action_type': 'Sale', 'shares_traded': q, 'shares_after': 5, 'transaction_date': '2026-12-01', 'is_promoter': True, 'acquirer_name': 'Some Person'}], 'pledges': []})  # noqa: E731
    at = {'symbol': 'ABC', 'broadcast_at': '2026-12-02T10:00:00'}
    old = pd.DataFrame([{**at, 'event_id': i, 'status': 'ok', 'rows': row(10)} for i in 'xyz'])
    new = pd.DataFrame([{**at, 'event_id': 'x', 'status': 'ok', 'rows': row(10)}, {**at, 'event_id': 'y', 'status': 'ok', 'rows': row(12)}, {**at, 'event_id': 'z', 'status': 'unread', 'rows': None}])
    got = sf.rewritten(old, new)
    assert len(got) == 2 and '10.0' in got[0] and '12.0' in got[0] and got[1].endswith('not read') and 'Person' not in ''.join(got)
    assert sf.rewritten(None, new) == []
