"""Rights issues and delisting offers read from the filings (insiders_clean/holder_offers.py). Wording from filings of November and December 2026, shortened, with made-up companies."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import holder_offers as job
from insiders_clean import holder_offers as h

D = pd.Timestamp
LETTER = ('Letter of Offer. Issue of up to 9,46,36,480 fully paid-up Equity Shares of face value ₹5 each of our company (the “Rights Equity Shares”) for cash at a price of ₹5.25 per Equity Share aggregating up to ₹4,968.42 Lakhs on a rights basis to the eligible '
          'equity shareholders in the ratio of 8 (Eight) Rights Equity Shares for every 1 (One) fully paid-up Equity Share held on the Record Date i.e. Thursday, December 24, 2026. In our earlier issue of 2021 we offered 3 (Three) Rights Equity Shares for every 7 (Seven) held. '
          'Issue Opening Date Wednesday, January 06, 2027 Renunciation from the demat account must be completed two working days prior to the Issue Closing Date, i.e. Friday, January 15, 2027. '
          'ISSUE OPENING DATE Wednesday, January 06, 2027 LAST DATE FOR ON MARKET RENUNCIATION Wednesday, January 13, 2027 ISSUE CLOSING DATE# Monday, January 18, 2027. Record Date Thursday, December 24, 2026. Issue Price ₹5.25')
BOX = 'Rights issue. ISSUE OPENS ON LAST DATE FOR ON-MARKET RENUNCIATIONS* ISSUE CLOSES ON** Wednesday, January 06, 2027 Wednesday, January 13, 2027 Monday, January 18, 2027. Dispatch of the Letter of Offer is completed.'
LONGER = 'The Board has extended the Issue Closing Date of the rights issue from Monday, January 18, 2027 to Thursday, January 28, 2027. Last Date for On Market Renunciation Monday, January 25, 2027.'
EXIT = 'Exit Letter of Offer. You may tender your Equity Shares at the Exit Price at any time from November 25, 2026 till November 24, 2027 (both days inclusive). EXIT PRICE: ₹ 181.80/- PER EQUITY SHARE. The Floor Price was ₹ 120.10/-.'


def test_the_letter_of_offer():
    r = h.read(LETTER, 'rights', 'letter', 11829560)
    assert (r['price'], r['new'], r['held'], r['shares'], r['record_date'], r['opens'], r['sell_by'], r['closes']) == (5.25, 8, 1, 94636480, D('2026-12-24'), D('2027-01-06'), D('2027-01-13'), D('2027-01-18'))


def test_the_newspapers_box_of_three_dates():
    r = h.read(BOX, 'rights', 'notice')
    assert (r['opens'], r['sell_by'], r['closes']) == (D('2027-01-06'), D('2027-01-13'), D('2027-01-18'))


def test_an_extension_gives_the_later_last_day():
    r = h.read(LONGER, 'rights', 'extended')
    assert (r['closes'], r['sell_by']) == (D('2027-01-28'), D('2027-01-25'))


def test_a_mistyped_ratio_is_not_kept():     # a filing of November 2026 wrote 1 for 131 where its letter says 10 for 131
    one = 'Issue of up to 9,46,36,480 Equity Shares at a price of ₹5.25 per Equity Share aggregating up to ₹4,968.42 Lakhs in the ratio of 1 (One) Rights Equity Share for every 8 (Eight) Equity Shares held.'
    assert 'new' not in h.read(one, 'rights', 'terms', 11829560)


def test_days_that_do_not_fit_the_rules_are_dropped():
    r = h.read('Rights. Issue Opening Date Wednesday, January 06, 2027 Issue Closing Date Wednesday, June 30, 2027', 'rights', 'letter')
    assert 'opens' not in r and 'closes' not in r


def test_the_exit_letter():
    r = h.read(EXIT, 'delisting', 'exit')
    assert (r['price'], r['price_is'], r['opens'], r['closes']) == (181.8, 'exit', D('2026-11-25'), D('2027-11-24'))


@pytest.mark.parametrize('head, want', [
    ('Letter of Offer for rights issue', ('rights', 'letter')), ('Extension of Issue Closing Date of the Rights Issue', ('rights', 'extended')), ('Board approves rights issue of ₹49 crore', ('rights', 'board')),
    ('Allotment of shares on rights basis', ('rights', 'allotted')), ('Exit Letter of Offer - Delisting', ('delisting', 'exit')), ('Detailed Public Announcement for delisting', ('delisting', 'detailed')),
    ('Statement of deviation or variation - rights issue', None), ('Investment in subsidiary by way of rights issue', None), ('First call money on partly paid rights equity shares', None),
    ('Voluntary delisting from the Calcutta Stock Exchange', None), ('Voluntary delisting from BSE under Regulation 6', None), ('Board meeting for dividend', None)])
def test_the_kind_of_filing(head, want):
    assert h.stage_of(head) == want


def ann(*rows):
    return pd.DataFrame([{'event_id': f'e{i}', 'symbol': s, 'isin': 'INE' + s, 'company': s.title() + ' Ltd', 'subject': k, 'text': '', 'file_url': f'http://x/{i}.pdf', 'broadcast_at': d, 'exchange': 'bse'} for i, (s, k, d) in enumerate(rows)])


def go(a, today, files, old=None, refuse=()):
    asked = []

    def download(url):
        asked.append(url)
        if url in refuse:
            e = RuntimeError('no')
            e.response = type('R', (), {'status_code': 403})()
            raise e
        return url.encode()
    reads, x, n = job.run(a, old, pd.Timestamp(today).date(), download, lambda d, limit=None: (files[d.decode().rsplit('/', 1)[1][:-4]] + ' and so on' * 30, []), {'INEGOLF': 11829560}, lambda d: d - pd.Timedelta(days=1), sleep=lambda _: None)
    return reads, x, n, asked


RUN = (('GOLF', 'Board approves rights issue', '2026-11-02T10:00:00'), ('GOLF', 'Letter of Offer - rights issue', '2026-12-21T10:00:00'), ('GOLF', 'Extension of closing date of rights issue', '2027-01-14T10:00:00'))


def test_a_rights_issue_from_its_plan_to_its_last_day():
    files = {'0': 'The board approved raising funds by a rights issue of up to ₹49 crore.', '1': LETTER, '2': LONGER}
    for n, day, want, last in ((1, '2026-12-01', 'planned', None), (2, '2026-12-22', 'terms', '2027-01-18'), (2, '2027-01-06', 'open', '2027-01-18'), (3, '2027-01-20', 'open', '2027-01-28'), (3, '2027-01-29', 'closed', '2027-01-28')):
        r = go(ann(*RUN[:n]), day, files)[1].iloc[0]
        assert (r['state'], None if pd.isna(r['closes']) else str(r['closes'].date())) == (want, last), day
    assert (r['price'], r['new'], r['last_day_to_buy'], r['opens']) == (5.25, 8, D('2026-12-23'), D('2027-01-06'))


def test_an_allotted_issue_is_over_and_the_next_one_is_new():
    a = ann(*RUN[:2], ('GOLF', 'Allotment of rights equity shares', '2027-01-22T10:00:00'), ('GOLF', 'Board approves rights issue', '2027-06-01T10:00:00'))
    reads, x, _, _ = go(a.iloc[:3], '2027-01-25', {'0': '', '1': LETTER})
    assert (x['state'].iloc[0], x['allotted_on'].iloc[0], x['price'].iloc[0]) == ('finished', D('2027-01-22'), 5.25)
    for listed in ({'INEGOLF': [D('2027-01-22')]}, {}):      # on the exchanges' own list: not twice, and nothing is asked for
        assert len(h.wanted(a.iloc[:3], '2027-01-25', listed)) == (0 if listed else 1) and len(h.build(a.iloc[:3], reads, '2027-01-25', listed=listed)) == (0 if listed else 1)
    x = go(a, '2027-06-02', {'3': 'The board approved a rights issue.'})[1]
    assert list(x['state']) == ['planned'] and x['announced_on'].iloc[0] == D('2027-06-01')


def test_a_company_that_left_the_exchange_still_shows_its_way_out_for_a_year():
    a = ann(('HOTEL', 'Detailed Public Announcement - delisting offer', '2026-10-01T10:00:00'), ('HOTEL', 'Exit Letter of Offer - Delisting', '2026-11-24T10:00:00'))
    f = {'0': 'Delisting. Floor price of ₹ 120.10 per share.', '1': EXIT}
    for day, want in (('2026-10-05', 'planned'), ('2026-12-01', 'exit'), ('2027-11-24', 'exit')):
        x = go(a[a['broadcast_at'] <= day], day, f)[1]
        assert x['state'].iloc[0] == want, day
    assert (x['price'].iloc[0], x['price_is'].iloc[0]) == (181.8, 'exit')
    assert not len(go(a, '2027-11-25', f)[1])


def test_known_filings_are_not_read_again_and_a_refusal_stops():
    files = {'0': 'The board approved a rights issue.', '1': LETTER, '2': LONGER}
    reads, _, _, asked = go(ann(*RUN[:2]), '2026-12-22', files)
    assert asked == ['http://x/1.pdf']        # the letter has it all: the older paper is not needed
    assert go(ann(*RUN[:2]), '2026-12-23', files, old=reads)[3] == []
    assert go(ann(*RUN), '2027-01-15', files, old=reads)[3] == ['http://x/2.pdf']
    _, x, n, asked = go(ann(*RUN[:2]), '2026-12-22', files, refuse=('http://x/0.pdf', 'http://x/1.pdf'))
    assert n['refused'] == {'bse': 403} and len(asked) == 1 and x['reason'].iloc[0] == 'the filing is not read yet'


def test_finished_issues_only_where_nse_has_none():
    sec = pd.DataFrame([{'isin': 'INE1', 'bse_code': '500001', 'nse_symbol': None, 'name': 'One Ltd'}, {'isin': 'INE2', 'bse_code': '500002', 'nse_symbol': 'TWO', 'name': 'Two Ltd'}])
    t = pd.DataFrame([{'bse_code': c, 'allotted_on': '2026-12-01', 'issue_price': 10., 'ratio': '1:4', 'shares_allotted': 1e6, 'record_date': '2026-11-01', 'url': None} for c in ('500001', '500002')])
    x = h.finished(t, sec, pd.DataFrame([{'isin': 'INE2', 'allotment_date': D('2026-12-02')}]), '2027-01-01')
    assert list(x['symbol']) == ['500001'] and (x['amount'].iloc[0], x['new'].iloc[0], x['held'].iloc[0], x['state'].iloc[0]) == (1e7, 1, 4, 'finished')


def test_papers_after_the_last_day_are_not_about_the_issue():
    # Jan to Jul 2026: a call for the rest of the money, months after the issue closed, gave the issue a new record date; and a draft's signing day stood as its closing day
    a = ann(*RUN[:2], ('GOLF', 'Board meeting: record date for partly paid rights equity shares', '2027-02-20T10:00:00'))
    f = {'0': '', '1': LETTER, '2': 'Rights issue. Record Date Friday, March 05, 2027. The price of the Issue is ₹9.00. The price of the Issue is ₹9.00.'}
    r = go(a, '2027-02-21', f)[1].iloc[0]
    assert (r['state'], r['price'], r['record_date']) == ('closed', 5.25, D('2026-12-24'))
    r = go(ann(('GOLF', 'Draft letter of offer - rights issue', '2026-12-03T10:00:00')), '2026-12-10', {'0': 'Rights issue. Issue Closing Date Thursday, December 03, 2026'})[1].iloc[0]
    assert r['state'] == 'planned' and pd.isna(r['closes'])


def test_the_boards_paper_gives_the_first_prices_of_a_delisting():
    r = h.read('Delisting. The floor price for the Delisting Offer is Rs. 43.73/- (Rupees) per Equity Share. The Manager has fixed an indicative exit price of Rs. 56/- per Equity Share.', 'delisting', 'board')
    assert (r['price'], r['price_is']) == (56, 'indicative')


def test_a_drafts_blanks_are_not_filled_from_another_issue():
    t = 'Draft letter of offer. Rights issue at a price of ₹ [●] per Equity Share (“Issue Price”) in the ratio of [●] for every [●], aggregating up to ₹ 15,000 Lakhs. Earlier, 16,00,000 equity shares were sold at a price of ₹ 625 per share aggregating up to ₹ 1,000 Lakhs.'
    assert h.read(t, 'rights', 'draft') == {'amount': 1.5e9}


def test_a_call_on_an_older_issue_is_no_new_issue():     # Adani Enterprises, 30 Sep 2026: its 2025 issue's last payment
    t = 'Rights Issue Committee: record date Tuesday, October 06, 2026 for the First Call and the Second and Final Call. The Call Notice will be sent. Issue price of ₹1,800. Payment of call money.'
    assert h.read(t, 'rights', 'board') == {'result': 'call'}
    assert not len(go(ann(('GOLF', 'Outcome of Rights Issue Committee Meeting', '2026-09-30T10:00:00')), '2026-10-02', {'0': t})[1])


def test_the_whole_price_on_application_is_not_partly_paid():
    t = LETTER + ' Partly paid-up shares: none.' + ' Rs. 5.25/- per Rights Equity Share (including a premium of ₹ 0.25/- per share) is payable on application.' * 3
    assert 'pay_now' not in h.read(t, 'rights', 'letter')
    half = LETTER.replace('fully paid-up Equity Shares of', 'partly paid-up Equity Shares of') + ' ₹2.00 per share is payable on application and ₹3.25 later. Amount payable: ₹2.00 per share on application.'
    assert h.read(half, 'rights', 'letter')['pay_now'] == 2


def test_successful_if_the_buyers_accept_is_not_done_and_failure_is():     # Nitin Castings, August 2026
    at = 'Discovered Price (Rs.) Rs. 300.00/- Per Equity Share. The Delisting Offer is successful in terms of Regulation 21, if Discovered Price of Rs. 300.00/- is accepted by the Acquirers. '
    assert 'result' not in h.read(at, 'delisting', 'result')
    a = ann(('HOTEL', 'Letter of Offer - delisting', '2026-07-28T10:00:00'), ('HOTEL', 'Outcome of Reverse Book Building under Regulation 17(3) - delisting', '2026-08-11T10:00:00'), ('HOTEL', 'Post Offer Public Announcement - delisting', '2026-08-13T10:00:00'))
    f = {'0': 'Delisting. Offer Price: Floor Price of Rs. 273.36/- BID OPENING DATE: WEDNESDAY, AUGUST 05, 2026 BID CLOSING DATE: TUESDAY, AUGUST 11, 2026. Turnover from April 01, 2025 to March 31, 2026.', '1': at, '2': 'The Acquirers do not accept. The Delisting Offer is deemed to have failed.'}
    for n, day, want in ((1, '2026-08-01', 'dates_set'), (1, '2026-08-06', 'open'), (2, '2026-08-12', 'closed'), (3, '2026-08-14', 'failed')):
        r = go(a[:n], day, f)[1].iloc[0]
        assert r['state'] == want, day
    assert r['price'] == 300 and r['closes'] == D('2026-08-11')


def test_the_price_before_its_name():     # Tips Films, December 2026
    r = h.read('Delisting. The Floor Price certificate also certifies that INR 400/- (Indian Rupees Four Hundred only) per Equity Share ("Fixed Delisting Price") is offered. the floor price for the Delisting Offer is INR 338/- per Equity Share.', 'delisting', 'board')
    assert (r['price'], r['price_is']) == (400, 'fixed')
    r = h.read('the floor price for the Delisting Offer is INR 338/- (Indian Rupees only) per Equity Share ("Floor Price"). It also certifies that INR 400/- (Indian Rupees Four Hundred only) per Equity Share, i.e., the fixed delisting price proposed by the Acquirers is 18.34% more than the Floor Price', 'delisting', 'board')
    assert (r['price'], r['price_is']) == (400, 'fixed')


def test_a_plan_whose_record_date_has_gone_by_is_no_plan():
    a = ann(('GOLF', 'Board approves rights issue', '2026-10-14T10:00:00'))
    reads = go(a, '2026-10-20', {'0': 'The board approved a rights issue.'})[0]
    assert len(h.build(a, reads, '2026-10-20', None, {'INEGOLF': [D('2026-10-28')]})) == 1 and not len(h.build(a, reads, '2026-11-20', None, {'INEGOLF': [D('2026-10-28')]}))


def test_the_corrected_ratio_and_the_paper_only_nse_has():     # ASMS, December 2026
    t = 'Rights issue. Revised ratio: 22 (Twenty-two) Rights Equity Shares for every 63 (Sixty-three) fully paid-up equity shares held on the Record Date, in place of 7 (Seven) Rights Equity Shares for every 20 (Twenty). The ratio of 7:20 would have been too large.'
    r = h.read(t, 'rights', 'board', 304576740)
    assert (r['new'], r['held']) == (22, 63)
    from takeover_offers import one_a_day
    x = pd.DataFrame([('GOLF', '2026-12-22T10', 'bse'), ('GOLF', '2026-12-22T11', 'nse'), ('GOLF', '2026-12-23T01', 'nse')], columns=['symbol', 'broadcast_at', 'exchange'])
    assert list(one_a_day(x)['broadcast_at']) == ['2026-12-22T10', '2026-12-23T01']


def test_a_share_withdrawn_from_dealing_is_not_an_offer_withdrawn():     # Hitech Corporation, NSE, 15 Dec 2026: the offer had gone through
    said = 'Hotel Limited has applied for Voluntary Delisting in terms of Regulation 25 of the SEBI (Delisting) Regulations, 2021. The admission to dealings shall be withdrawn from December 30, 2026'
    assert h.stage_of('Delisting', said) == ('delisting', 'board') and h.stage_of('Withdrawal of the delisting offer') == ('delisting', 'withdrawn')
    a = ann(('HOTEL', 'Withdrawal of voluntary delisting', '2026-12-15T10:00:00'), ('HOTEL', 'Initial public announcement - delisting', '2026-11-25T10:00:00'), ('HOTEL', 'Exit Letter Of Offer - delisting', '2026-12-23T10:00:00'))
    s = h.staged(a, '2027-01-01')
    assert s['offer_id'].nunique() == 1 and s['ended'].isna().all()
