"""Takeover offers read from the filings (insiders_clean/takeovers.py). Wording from filings of November and December 2026, shortened, with made-up companies and people."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import takeover_offers as job
from insiders_clean import takeovers as t

ANNOUNCED = ('PUBLIC ANNOUNCEMENT UNDER REGULATIONS 3(1) AND 4 OF THE SEBI (SUBSTANTIAL ACQUISITION OF SHARES AND TAKEOVERS) REGULATIONS, 2011. Open offer for acquisition of up to 4,07,98,211 (four crore) fully paid-up '
             'equity shares of face value of ₹ 1 each, representing 26.00% of the Expanded Voting Share Capital of Golf Online Limited (“Target Company”) from the Public Shareholders by Travel Holdings Limited (“Acquirer”). '
             'Offer Price: The Open Offer is made at a price of ₹ 110.00/- per Offer Share, aggregating to a total consideration of ₹ 448,78,03,210/-. The Open Offer is not conditional upon any minimum level of acceptance. '
             'Underlying transaction: the Acquirer has agreed to buy up to 9,83,16,858 Equity Shares representing 62.66% of the Expanded Voting Share Capital at a price of ₹ 110.00 per share for ₹ 1081,48,54,380/- under the '
             'Share Purchase Agreement. The transaction is subject to the receipt of approval of the Competition Commission of India.')
TABLE = ('Open Offer. Draft Letter of Offer under the Takeovers Regulations. Golf Online Limited (“Target Company”). Date of commencement of the Tendering Period (“Offer Opening Date”) Friday, February 05, 2027 '
         'Date of closure of the Tendering Period (“Offer Closing Date”) Thursday, February 18, 2027 Last date of communicating the rejection/ acceptance and completion of payment of consideration Friday, March 05, 2027')
REVISED = ('Open Offer. Letter of Offer under the Takeovers Regulations. Golf Online Limited (“Target Company”). Activity Original Revised. Date of commencement of the Tendering Period (Offer Opening Date) Wednesday, June 24, 2026 '
           'Monday, November 2, 2026 Date of closure of the Tendering Period (Offer Closing Date) Wednesday, July 8, 2026 Monday, November 16, 2026')


def test_the_offers_terms_and_not_the_sellers():
    r = t.read(ANNOUNCED, 'announced', 'Golf Online Ltd')
    assert (r['price'], r['shares'], r['pct'], r['amount'], r['checked']) == (110, 40798211, 26, 4487803210, 'sum')
    assert (r['buyer'], r['target'], r['conditional'], r['approvals'], r['opens']) == ('Travel Holdings Limited', 'target', False, True, None)


def test_a_price_that_does_not_fit_the_amount_is_not_kept():
    assert t.read(ANNOUNCED.replace('₹ 110.00/- per Offer', '₹ 101.00/- per Offer').replace('at a price of ₹ 110.00 per share', ''), 'announced')['price'] is None


def test_less_than_26_percent_only_from_the_offers_own_heading():
    # the public holds under 26% (GD Trading, December 2026); the seller's shares alone are never taken for the offer
    low = ANNOUNCED.replace('26.00%', '24.96%')
    assert (t.read(low, 'announced')['shares'], t.read(low, 'announced')['pct']) == (40798211, 24.96)
    only_seller = ANNOUNCED[ANNOUNCED.index('Underlying'):] + ' under the Takeovers Regulations'
    assert t.read(only_seller, 'announced')['price'] is None


def test_a_raised_price_wins():
    up = ANNOUNCED + ' The Offer Price has been revised to ₹ 120.00 per Offer Share, aggregating to ₹ 489,57,85,320/-.'
    assert t.read(up, 'change')['price'] == 120


def test_the_dates_are_the_ten_days_and_not_the_payment_day():
    r = t.read(TABLE, 'draft')
    assert (r['opens'], r['closes'], r['firm']) == (pd.Timestamp('2027-02-05'), pd.Timestamp('2027-02-18'), False)
    r = t.read(REVISED, 'letter')
    assert (r['opens'], r['closes'], r['firm']) == (pd.Timestamp('2026-11-02'), pd.Timestamp('2026-11-16'), True)
    assert t.read(REVISED.replace('Monday, November 16', 'Tuesday, November 16'), 'letter')['opens'] == pd.Timestamp('2026-06-24')   # a day that is not that weekday is a misreading


def test_a_date_broken_over_two_lines():
    # Castrol India and IIFL Capital, 2026: the cells' halves stood apart, and the close and the payment day were taken for the offer's days
    head = 'Open Offer. Target Company. '
    r = t.read(head + 'Date of commencement of the Tendering Period Thursday, December (“Offer Opening Date”) 24, 2026 12. Date of closure of the Tendering Period Thursday, January (“Offer Closing Date”) 7, 2027 '
               '13. Last date of communicating the rejection/acceptance and completion of payment Thursday, January 21, 2027', 'draft')
    assert (r['opens'], r['closes']) == (pd.Timestamp('2026-12-24'), pd.Timestamp('2027-01-07'))
    r = t.read(head + 'Date of commencement of the Tendering Period ("Offer Wednesday, June 24, 2026 Monday, November 2, Opening Date") 2026(5) 12. Date of closure of the Tendering Period Wednesday, July 8, 2026 Monday, November 16, '
               '("Offer Closing Date") 2026 13. Last date of communicating the rejection/acceptance Wednesday, July 22, 2026 Wednesday, November and completion of payment of consideration or refund of 25, 2026', 'letter')
    assert (r['opens'], r['closes']) == (pd.Timestamp('2026-11-02'), pd.Timestamp('2026-11-16'))
    r = t.read(head + 'Date of closure of the Tendering Period Monday, 13 July, 2026 (“Offer Closing Date”) 13. Last date of communicating the rejection and completion of payment Monday, 27 July, 2026', 'statement')
    assert r['opens'] is None


def test_an_opening_notices_old_schedule_is_not_the_offers_days():
    # Oseaspre, 29 Dec 2026: the notice printed the first plan (9 to 23 Nov) beside the new days; the letter had them (30 Dec to 12 Jan)
    text = 'Open Offer. Target Company. The Tendering Period opens on Monday, November 9, 2026 and closes on Monday, November 23, 2026.'
    assert t.read(text, 'opening', filed='2026-12-29 12:16:52')['opens'] is None
    r = t.read(text, 'opening', filed='2026-11-06 18:00:00')
    assert (r['opens'], r['closes'], r['firm']) == (pd.Timestamp('2026-11-09'), pd.Timestamp('2026-11-23'), True)


def test_a_person_is_never_named():
    x = ANNOUNCED.replace('Travel Holdings Limited (“Acquirer”)', 'Mr. Ravi Example (“Acquirer 1”), Mrs. Sita Example (“Acquirer 2”) and Example Family HUF (“Acquirer 3”)')
    r = t.read(x, 'announced', 'Golf Online Ltd')
    assert (r['buyer'], r['buyers']) == (None, 3) and 'Example' not in str(r)


def test_the_buyers_own_filing_and_a_rights_issue_are_not_an_offer():
    assert t.read(ANNOUNCED, 'announced', 'Travel Holdings Limited')['target'] == 'buyer'
    assert t.read('Letter of Offer for issue of up to 10,00,000 equity shares on a rights basis at a price of Rs. 10 aggregating to Rs. 1,00,00,000. ' * 3, 'letter')['target'] == 'other'


@pytest.mark.parametrize('head,want', [
    ('Public Announcement - Open Offer', 'announced'), ('Detailed Public Statement', 'statement'), ('Draft Letter of Offer', 'draft'), ('Letter of Offer', 'letter'), ('Updates on Open Offer', 'update'),
    ('Pre-Offer Advertisement & Corrigendum to Detailed Public Statement', 'opening'), ('Corrigendum to Detailed Public Statement', 'change'), ('Post Offer Advertisement', 'post'), ('Withdrawal of Open Offer', 'withdrawn'),
    ('Recommendations of the Committee of ID under Reg 26(7) of SEBI (SAST)', None), ('Corporate Insolvency Resolution Process (CIRP)-Public Announcement', None), ('Letter Of Offer For Right Issue Of Equity Shares', None), ('Public Announcement', None)])
def test_the_kind_of_filing(head, want):
    assert t.stage_of(head) == want


def test_the_managers_summary_tells_the_document():
    by = 'X Ltd ("Manager to the Offer") has submitted to BSE a copy of '
    assert t.stage_of('Updates on Open Offer', by + 'Pre-offer Advertisement in accordance with Regulation 18(7), after the Letter of Offer') == 'opening'
    assert t.stage_of('Public Announcement - Open Offer', by + 'Letter of Offer for the attention of the Public Shareholders') == 'letter'
    assert t.stage_of('Updates on Open Offer', 'has submitted to BSE as under: "Please note that in relation to the Open Offer constituting 26%, the Letter of Offer dated ..., Nil shares') == 'count'


def ann(*rows):
    return pd.DataFrame([{'event_id': f'e{i}', 'symbol': s, 'isin': 'INE' + s, 'company': c, 'subject': h, 'text': '', 'file_url': f'http://x/{i}.pdf', 'broadcast_at': d, 'exchange': 'bse'} for i, (s, c, h, d) in enumerate(rows)])


GOLF = [('GOLF', 'Golf Online Ltd', 'Public Announcement - Open Offer', '2026-12-15T10:00:00'), ('GOLF', 'Golf Online Ltd', 'Draft Letter of Offer', '2026-12-29T10:00:00')]
TEXT = {'0': ANNOUNCED, '1': TABLE, '2': REVISED}


def go(a, today, files=TEXT, old=None, refuse=()):
    asked = []
    def download(url):
        asked.append(url)
        if url in refuse:
            e = RuntimeError('no')
            e.response = type('R', (), {'status_code': 403})()
            raise e
        return url.encode()
    reads, table, n = job.run(a, old, pd.Timestamp(today).date(), download, lambda d, limit=None: (files[d.decode().rsplit('/', 1)[1][:-4]] + ' ' * 300, []), sleep=lambda _: None)
    return reads, table, n, asked


def test_an_offer_from_its_announcement_to_its_last_day():
    a = ann(*GOLF, ('GOLF', 'Golf Online Ltd', 'Letter of Offer', '2026-12-30T10:00:00'))
    _, x, n, _ = go(a[:2], '2026-12-31')
    r = x.iloc[0]
    assert (len(x), r['state'], r['price'], r['announced_on'], r['opens'], bool(r['dates_firm'])) == (1, 'announced', 110, pd.Timestamp('2026-12-15'), pd.Timestamp('2027-02-05'), False)
    late = {**TEXT, '2': TABLE.replace('Draft Letter', 'Letter')}
    for day, want in (('2026-12-31', 'dates_set'), ('2027-02-05', 'open'), ('2027-02-18', 'open'), ('2027-02-19', 'closed')):
        r = go(a, day, late)[1].iloc[0]
        assert (r['state'], r['price'], bool(r['dates_firm'])) == (want, 110, True), day


def test_a_withdrawn_offer_and_a_second_one_later():
    a = ann(*GOLF[:1], ('GOLF', 'Golf Online Ltd', 'Withdrawal of Open Offer', '2026-12-20T10:00:00'), ('GOLF', 'Golf Online Ltd', 'Public Announcement - Open Offer', '2026-12-28T10:00:00'))
    x = go(a, '2026-12-31', {'0': ANNOUNCED, '2': ANNOUNCED.replace('110.00', '120.00').replace('448,78,03,210', '489,57,85,320')})[1]
    assert dict(zip(x['state'], x['price'])) == {'withdrawn': 110, 'announced': 120}


def test_what_is_known_is_not_read_again_and_a_refusal_stops():
    reads, _, _, asked = go(ann(*GOLF), '2026-12-31')
    assert len(asked) == 2
    _, x, _, asked = go(ann(*GOLF), '2026-12-31', old=reads)
    assert asked == [] and x['price'].iloc[0] == 110
    a = ann(*GOLF, ('HOTEL', 'Hotel Labs Ltd', 'Public Announcement - Open Offer', '2026-12-16T10:00:00'))
    _, x, n, asked = go(a, '2026-12-31', refuse=('http://x/0.pdf', 'http://x/1.pdf', 'http://x/2.pdf'))
    assert n['refused'] == {'bse': 403} and len(asked) == 1
    assert len(x) == 2 and x['price'].isna().all() and x['reason'].eq('the filing is not read yet').all()


def test_a_scan_makes_a_row_that_says_so():
    _, x, _, _ = go(ann(*GOLF[:1]), '2026-12-31', {'0': ''})
    assert not x['read'].iloc[0] and 'scan' in x['reason'].iloc[0]


def test_sebis_copy_fills_what_the_exchange_left_out():
    sec = pd.DataFrame([{'isin': 'INEGOLF', 'name': 'Golf Online Limited', 'display_name': 'Golf Online', 'nse_symbol': 'GOLF', 'bse_code': '543992'}])
    row = "<td>Dec 14, 2026</td>\n<td><a href=\"https://www.sebi.gov.in/filings/takeovers/dec-2026/{0}.html\" target=\"_blank\" title=\"{1}\" class=\"points\"> x</a>"
    pages = {job.SEBI: row.format('golf', 'Golf Online Limited') + row.format('nobody', 'Nobody Limited'),
             'https://www.sebi.gov.in/filings/takeovers/dec-2026/golf.html': 'https://www.sebi.gov.in/sebi_data/commondocs/dec-2026/Golf-PA_p.pdf'}
    s, lost = job.sebi_offers(pages.get, sec, '2026-12-31')
    assert lost == ['Nobody Limited'] and s[['symbol', 'subject']].values.tolist() == [['GOLF', 'Open Offer, Public Announcement']]
    a = ann(*GOLF[:1])
    reads, x, _, _ = go(a, '2026-12-31', {'0': ''})
    more = job.second_copies(x, s, '2026-12-31')
    _, x, _, _ = go(job.joined(a, more, x), '2026-12-31', {'Golf-PA_p': ANNOUNCED}, old=reads)
    assert len(x) == 1 and x['price'].iloc[0] == 110 and x['announced_on'].iloc[0] == pd.Timestamp('2026-12-15')
    assert job.second_copies(x, s, '2026-12-31').empty


def test_an_old_plan_still_running_when_the_notice_came_does_not_replace_the_letters_days():
    # 531301: the letter gave 2 to 15 Dec; the notice of 1 Dec printed the first plan (20 Nov to 4 Dec) too, and the offer was shown to close eleven days early
    text = 'Open Offer. Target Company. The Tendering Period opens on Friday, November 20, 2026 and closes on Friday, December 4, 2026.'
    assert t.read(text, 'opening', filed='2026-12-01 12:34:34')['opens'] is None
    assert t.read(text, 'letter', filed='2026-12-01 12:34:34')['opens'] is None
    assert t.read(text, 'opening', filed='2026-11-20 13:00:00')['opens'] == pd.Timestamp('2026-11-20')
    # readings kept from before this rule are put right when the table is made
    a = ann(*GOLF[:1], ('GOLF', 'Golf Online Ltd', 'Letter of Offer', '2026-12-30T10:00:00'), ('GOLF', 'Golf Online Ltd', 'Offer Opening Public Announcement', '2027-02-04T10:00:00'))
    reads = go(a, '2027-02-05', {**TEXT, '1': TABLE.replace('Draft Letter', 'Letter'), '2': TABLE})[0]
    i = reads.index[reads['stage'].eq('opening')]
    assert len(i) == 1
    reads.loc[i, ['opens', 'closes']] = [pd.Timestamp('2027-01-20'), pd.Timestamp('2027-02-04')]
    reads.loc[i, 'firm'] = True
    r = t.build(a, reads, '2027-02-05').iloc[0]
    assert (r['state'], r['opens'], r['closes']) == ('open', pd.Timestamp('2027-02-05'), pd.Timestamp('2027-02-18'))
