"""Announced buybacks and open QIPs, read from the filing (insiders_clean/coming.py). Wording from December 2026 filings, shortened."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import coming_offers as job
from insiders_clean import coming as c

TENDER = ('The Board approved the buyback of up to 8,00,00,000 (Eight crore) fully paid-up equity shares of face value of INR 1 each, representing 2.05% of the total number of equity shares in the paid-up '
          'capital, at a buy back price of INR 425/- per Equity Share for an amount not exceeding INR 3,400 crore ("Buyback Size"), including members of the promoter group, as on the Record Date, through the '
          '“tender offer” route on a proportionate basis. The Board has fixed Tuesday, December 29, 2026, as the record date for the purpose. The Company shall not withdraw the Buyback once announced.')
VOTE = ('The Board approved buyback of up to 82,50,000 fully paid-up equity shares, being approximately 5.99% of the total number of equity shares, at a price of Rs. 220/- per Equity Share for an aggregate '
        'consideration not exceeding Rs. 1,81,50,00,000/-, from holders on the record date to be decided subsequently, through the tender offer route. The Buyback is subject to approval of the shareholders.')
MARKET = ('approved the Buyback of its equity shares at a price not exceeding INR 1,250/- per Equity Share and for an aggregate amount not exceeding INR 210,00,00,000/-, excluding the promoters, via the "open '
          'market" route. The Company will purchase an indicative maximum of 16,80,000 equity shares.')
DROPPED = 'further to our letter on the Buyback, the Board resolved that: (a) the terms of the Buyback be revisited; and (b) no further actions be taken pursuant to the resolutions passed on December 16, 2026.'
OPENED = ('approved the following: i) opening of the proposed Issue today, i.e. December 28, 2026; ii) the floor price for the Issue, being ₹ 13.41 per Equity Share based on the pricing formula. The Company may '
          'offer a discount of not more than 5% on the Floor Price.')
CLOSED = ('approved i) closure of the Issue today, i.e. December 09, 2026, pursuant to the receipt of forms; ii) the Issue price for 38,11,72,152 Equity Shares at a price of ₹ 13.65 per Equity Share, a discount '
          'to the floor price of ₹ 14.33 per Equity Share')


def test_the_terms_are_read_from_the_filing():
    t = c.read_buyback(TENDER)
    assert (t['says'], t['route'], t['price'], t['shares'], t['amount'], t['pct_of_company']) == ('approved', 'tender', 425, 8e7, 3.4e10, 2.05)
    assert t['record_date'] == pd.Timestamp('2026-12-29') and t['owners_take_part'] is True and not t['needs_holders_vote']
    v = c.read_buyback(VOTE)
    assert (v['price'], v['amount'], v['record_date'], v['needs_holders_vote']) == (220, 1.815e9, None, True)
    m = c.read_buyback(MARKET)
    assert (m['route'], m['price'], m['max_price'], m['shares'], m['owners_take_part']) == ('market', None, 1250, 1.68e6, False)


def test_a_price_that_does_not_fit_the_size_is_not_shown():
    t = c.read_buyback(TENDER.replace('INR 425/-', 'INR 4,250/-'))
    assert t['says'] == 'approved' and t['price'] is None and 'do not agree' in t['reason']


def test_the_reserves_share_is_not_the_companys():
    t = c.read_buyback(VOTE.replace('5.99% of the total number of equity shares', '8.04% of the aggregate paid-up Equity Share capital and free reserves'))
    assert t['price'] == 220 and t['pct_of_company'] is None


def test_a_dropped_buyback_and_a_notice():
    assert c.read_buyback(DROPPED)['says'] == 'dropped'
    assert c.read_buyback('The Board will meet on December 16, 2026 to consider a proposal for buyback of equity shares.')['says'] == 'nothing'


def test_a_share_sale_opens_and_closes():
    o, x = c.read_qip(OPENED), c.read_qip(CLOSED)
    assert (o['says'], o['floor_price'], o['max_discount'], o['event_date']) == ('opened', 13.41, 5, pd.Timestamp('2026-12-28'))
    assert (x['says'], x['issue_price'], x['event_date']) == ('closed', 13.65, pd.Timestamp('2026-12-09'))
    assert c.read_qip('approved the draft Preliminary Placement Document. The opening of the Issue, the relevant date and the floor price shall be considered at a subsequent meeting.')['says'] == 'nothing'


def test_the_last_day_to_buy():
    assert c.last_buying_day('2026-12-29') == pd.Timestamp('2026-12-28')
    assert c.last_buying_day('2026-12-28', ['2026-12-25']) == pd.Timestamp('2026-12-24')   # over a weekend and Christmas
    assert c.last_buying_day('2026-12-27', ['2026-12-25']) == pd.Timestamp('2026-12-23')   # a Sunday record date: in the account by Thursday's close
    assert c.last_buying_day(None) is None


def _ann(*rows):
    return pd.DataFrame([{'event_id': f'e{k}', 'symbol': s, 'isin': 'IN' + s, 'company': s, 'subject': sub, 'text': t, 'file_url': f'u/{k}', 'broadcast_at': d} for k, (s, d, sub, t) in enumerate(rows)])


def _run(ann, texts, today='2026-12-28', old=None, download=None):
    asked = []
    def get(url):
        asked.append(url)
        if download:
            return download(url)
        return texts[url].encode()
    pad = lambda data, limit=None: (data.decode() + ' ' * 5 + 'This is for your information and records. ' * 6, [])  # noqa: E731
    return (*job.run(ann, old, today, get, pad, sleep=lambda s: None), asked)


def test_one_row_an_offer_with_its_state():
    ann = _ann(('VAML', '2026-12-22T16:22:00', 'Buyback', 'informed about Buyback'),
               ('VAML', '2026-12-22T16:23:00', 'Record Date', 'Record date for the purpose of Buyback  is 29-Dec-2026.'),
               ('NIIT', '2026-12-11T19:03:00', 'Buyback', 'The Board approved buyback'),
               ('SUDAR', '2026-12-24T11:13:00', 'Buyback', 'informed about Buyback'),
               ('SUPRI', '2026-12-04T19:21:00', 'Public Announcement - Buyback of Shares', 'informed about public Announcement'),
               ('PATAN', '2026-12-16T21:13:00', 'Buyback', 'informed about Buyback'),
               ('PATAN', '2026-12-18T22:37:00', 'Buyback', 'informed about Buyback'),
               ('PCJ', '2026-12-28T18:26:00', 'Disclosure of material issue', 'Outcome of Qualified Institutions Placement Committee'),
               ('OLDQ', '2026-12-05T18:26:00', 'General Updates', 'Outcome of QIP Committee'),
               ('OLDQ', '2026-12-09T18:26:00', 'General Updates', 'Outcome of QIP Committee'),
               ('NIIT', '2026-12-12T10:00:00', 'Copy of Newspaper Publication', 'Newspaper Publication on Buyback'))
    texts = {'u/0': TENDER, 'u/1': TENDER, 'u/2': VOTE, 'u/3': MARKET, 'u/4': MARKET, 'u/5': MARKET, 'u/6': DROPPED, 'u/7': OPENED, 'u/8': OPENED.replace('December 28', 'December 05'), 'u/9': CLOSED}
    reads, t, n, asked = _run(ann, texts)
    x = t.set_index('symbol')
    assert 'u/10' not in asked and n['read'] == 10 and len(t) == 7   # the newspaper page is not asked for
    assert x['state'].to_dict() == {'VAML': 'coming', 'NIIT': 'coming', 'SUDAR': 'coming', 'SUPRI': 'buying', 'PATAN': 'dropped', 'PCJ': 'open', 'OLDQ': 'over'}
    assert x.at['VAML', 'last_day_to_buy'] == pd.Timestamp('2026-12-28') and x.at['VAML', 'price'] == 425
    assert pd.isna(x.at['NIIT', 'record_date']) and x.at['NIIT', 'needs_holders_vote'] and x.at['OLDQ', 'issue_price'] == 13.65
    # read once: the next run asks for nothing. After the record date holders hand in their shares: the offer is not over
    _, t2, n2, asked2 = _run(ann, texts, today='2026-12-30', old=reads)
    assert not asked2 and n2['already_read'] == 10 and t2.set_index('symbol').at['VAML', 'state'] == 'hand_in'


def test_the_letter_of_offer_opens_an_offer_and_does_not_end_it():
    # Vedanta Aluminium: record date 29 Dec 2026, letter of offer 31 Dec, open 1 to 7 Jan 2027; the site called it over on 31 Dec
    rows = [('VAML', '2026-12-22T16:22:00', 'Buyback', 'informed about Buyback'),
            ('VAML', '2026-12-22T16:23:00', 'Record Date', 'Record date for the purpose of Buyback  is 29-Dec-2026.'),
            ('VAML', '2026-12-31T12:21:23', 'Updates', 'regarding Submission of Letter of Offer for the Buy Back of Equity Shares')]
    state = lambda day, more=(): _run(_ann(*rows, *more), {'u/0': TENDER, 'u/1': TENDER}, today=day)[1].set_index('symbol').loc['VAML']   # noqa: E731
    assert [state(d)['state'] for d in ('2026-12-29', '2026-12-30', '2027-01-01', '2027-01-11', '2027-01-12')] == ['coming', 'hand_in', 'hand_in', 'hand_in', 'over']
    assert pd.isna(state('2027-01-01')['ended_on'])
    for said in ('Post Buyback public announcement', 'Extinguishment of Equity Shares bought under the Buyback'):
        x = state('2027-01-10', [('VAML', '2027-01-09T18:00:00', 'Updates', said)])
        assert x['state'] == 'over' and x['ended_on'] == pd.Timestamp('2027-01-09')


def test_a_refusal_stops_and_a_failure_is_named():
    class Err(Exception):
        def __init__(self, code):
            self.response = type('R', (), {'status_code': code})()
    ann = _ann(('A', '2026-12-22T16:22:00', 'Outcome of Board Meeting', 'approved Buyback'), ('B', '2026-12-23T16:22:00', 'Outcome of Board Meeting', 'approved Buyback'))
    def refuse(url):
        raise Err(403)
    _, t, n, asked = _run(ann, {}, download=refuse)
    assert n['refused'] == 403 and len(asked) == 1 and t.empty
    def missing(url):
        raise Err(404)
    reads, t, n, asked = _run(ann, {}, download=missing)
    assert len(asked) == 2 and list(t['read']) == [False, False] and t['reason'].str.contains('404').all()


def test_what_real_filings_get_wrong():
    # Dhampur Bio wrote fifty crore as "50,00,00,000 Crores"; DCW's scan reads "40,00,G0,000"
    assert c.read_buyback(MARKET.replace('INR 210,00,00,000/-', 'INR 210,00,00,000 Crores'))['amount'] == 2.1e9
    t = c.read_buyback(MARKET.replace('INR 210,00,00,000/-', 'INR 210,00,G0,000/-'))
    assert t['amount'] is None and t['max_price'] == 1250
    # Digicontent told holders of its own subsidiary's buyback, from the parent: no offer to anyone
    assert c.read_buyback('has approved the proposal to buy-back upto 29,26,820 equity shares of Rs. 10/- each, at a price of Rs. 87.68 per equity share.')['says'] == 'nothing'
    # Shalimar Paints: the floor price stands after the price paid
    q = c.read_qip('approved closure of the Issue today, i.e. November 20, 2026; ii) the Issue price of ₹77 (including a premium of ₹75) per Equity Share, a discount of ₹3.87 to the floor price of ₹80.87 per Equity Share')
    assert q['issue_price'] == 77


def test_some_owners_sell_and_some_do_not():
    ann = _ann(('V', '2026-12-22T16:22:00', 'Buyback', 'x'), ('V', '2026-12-24T16:22:00', 'Buyback', 'resolution'))
    _, t, _, _ = _run(ann, {'u/0': TENDER, 'u/1': TENDER.replace('including members of the promoter group', 'members of the promoter group shall not participate')})
    assert len(t) == 1 and pd.isna(t.at[0, 'owners_take_part'])


def test_a_raised_price_replaces_the_first():
    # Jyothy Labs, 9 Nov 2026
    up = 'Addendum to the Public Announcement for the Buyback. The Committee approved: (i) Buyback Price has been increased from ₹ 425 (Indian Rupees Four Hundred only) per Equity Share to ₹ 450 per Equity Share; and (ii) a decrease of the shares.'
    ann = _ann(('V', '2026-12-22T16:22:00', 'Buyback', 'x'), ('V', '2026-12-23T16:22:00', 'Updates', 'Submission of Addendum to Public Announcement for the Buyback'))
    _, t, _, _ = _run(ann, {'u/0': TENDER, 'u/1': up})
    assert len(t) == 1 and t.at[0, 'price'] == 450 and pd.isna(t.at[0, 'shares']) and t.at[0, 'amount'] == 3.4e10


def test_the_isin_of_today():
    a = job.todays_isin(_ann(('PCJ', '2026-12-28', 'x', 'y'), ('GONE', '2026-12-28', 'x', 'y')), pd.DataFrame({'nse_symbol': ['PCJ', None], 'isin': ['NEW', 'Z']}))
    assert list(a['isin']) == ['NEW', 'INGONE']


def test_the_legal_limit_is_not_the_size():
    t = c.read_buyback(MARKET.replace('INR 210,00,00,000/-', 'INR 210,00,G0,000/-') + ' buyback of up to 40 equity shares, not over 25% of the total paid-up capital')
    assert t['max_price'] == 1250 and t['pct_of_company'] is None
    t = c.read_buyback(MARKET + ' This is within 25% of the total paid-up equity capital.')
    assert t['shares'] == 1.68e6 and t['pct_of_company'] is None


def _bse(*rows):
    return pd.DataFrame([{'event_id': f'bse:{i}', 'bse_code': code, 'company': 'Blue Tex Ltd', 'subcategory': sub, 'subject': f'Blue Tex Ltd - {code} - {subj}', 'headline': head, 'file_url': f'b/{i}',
                          'broadcast_at': at + '+05:30', 'raw_json': '{"MORE": "%s"}' % more} for i, (code, at, sub, subj, head, more) in enumerate(rows)])


SEC = pd.DataFrame({'isin': ['INB', 'INN'], 'bse_code': ['506981', '500325'], 'nse_symbol': [None, 'REL']})


def test_a_company_listed_only_on_bse_is_read_from_bse():
    # the headings of Bluechip Tex's buyback, Oct to Dec 2026
    raw = _bse(('506981', '2026-10-26T16:11:00', 'Board Meeting', 'Board Meeting Intimation for Results', 'the meeting is scheduled', 'and to consider the Buyback'),
               ('506981', '2026-10-30T16:11:00', 'Outcome of Board Meeting', 'Board Meeting Outcome', 'With reference to the subject', ''),
               ('506981', '2026-12-03T16:19:00', 'Record Date', 'Intimation Of Record Date', 'Pursuant to SEBI (Buyback) Regulations, 2018', ''),
               ('506981', '2026-11-03T16:19:00', 'Reg. 32 (1), (3) - Statement of Deviation & Variation', 'Statement', 'Use of QIP money', ''),
               ('500325', '2026-12-03T16:19:00', 'General', 'Buyback', 'x', ''))
    a = job.bse_only(raw, SEC)
    assert list(a['event_id']) == ['bse:1', 'bse:2'] and set(a['isin']) == {'INB'} and set(a['symbol']) == {'506981'}   # no notice, no old money, no NSE company
    files = {'b/1': VOTE, 'b/2': 'The Board has fixed Wednesday, December 30, 2026 as the record date for the purpose of the Buyback.'}
    _, t, n = job.run(a, None, '2026-12-29', lambda u: files[u], lambda d, limit=None: (d.ljust(300, '.'), []), sleep=lambda s: None)
    assert len(t) == 1 and (t.at[0, 'state'], t.at[0, 'price'], t.at[0, 'record_date'], t.at[0, 'filed_on']) == ('coming', 220, pd.Timestamp('2026-12-30'), pd.Timestamp('2026-10-30'))
    nse = t.assign(symbol='V', announced_on=pd.Timestamp('2026-12-01'))
    assert list(job.both(nse, t)['symbol']) == ['V', '506981'] and len(job.both(nse, t.iloc[:0])) == 1


def test_a_refusal_by_bse_keeps_what_nse_gave():
    class No(Exception):
        response = type('R', (), {'status_code': 403})

    def refuse(_):
        raise No
    a = job.bse_only(_bse(('506981', '2026-12-03T16:19:00', 'General', 'Buyback approved', 'x', '')), SEC)
    old = pd.DataFrame([{'event_id': 'nse:1', 'version': c.VERSION, 'status': 'ok', 'tries': 1}])
    reads, t, n = job.run(a, old, '2026-12-29', refuse, None, sleep=lambda s: None)
    assert n['refused'] == 403 and list(reads['event_id']) == ['nse:1']


def test_a_company_with_an_nse_symbol_that_files_only_on_bse_is_read_there():
    # Kama Holdings, 30 Dec 2026: on NSE's list of symbols, every filing on BSE
    raw = _bse(('500325', '2026-12-28T17:00:00', 'General', 'Intimation of Record Date For Buy-Back Of Equity Shares', 'x', ''))
    a = job.bse_only(raw, SEC, on_nse={'TCS'})
    assert list(a['symbol']) == ['REL'] and list(a['isin']) == ['INN']
    assert job.bse_only(raw, SEC, on_nse={'REL'}).empty and job.bse_only(raw, SEC).empty   # it files on NSE, or we cannot tell


def test_a_face_value_is_not_a_count_of_shares():
    # DCW, Oct 2026: "purchase of face value of 2 each fully paid-up equity shares"
    ann = _ann(('V', '2026-12-22T16:22:00', 'Buyback', 'x'))
    reads, t, _, _ = _run(ann, {'u/0': TENDER})
    again = c.build(ann, reads.assign(shares=2.0), pd.Timestamp('2026-12-23'))
    assert t['shares'].notna().all() and again['shares'].isna().all()


def test_what_the_blind_sample_found():
    # 1 Jan 2027: every offer of 200 days read beside its filing
    scan = 'Opening of the Issue today, June 29, 2026; Approving the floor price for the Issue, being X 1,547.18 per Equity Share ("Floor Price"), based on the pricing formula.'
    assert c.read_qip(scan)['floor_price'] == 1547.18   # Manorama: the scan gives the rupee sign as X
    tci = TENDER.replace('The Board has fixed Tuesday, December 29, 2026, as the record date for the purpose.', 'the Record Date for determining the entitlement and names of the equity shareholders who would be '
                         'eligible to participate in the buyback shall be October 9, 2026.')
    assert c.read_buyback(tci)['record_date'] == pd.Timestamp('2026-10-09')
    up = ('Addendum to the Public Announcement of the Buyback. The price has been increased from ₹ 215 (Two Hundred Fifteen) per Equity Share to ₹ 240 per Equity Share. “OFFER TO BUYBACK UP TO 61,25,000 (SIXTY-ONE LAKHS) '
          'FULLY PAID UP EQUITY SHARES OF JYOTHY LABS LIMITED OF FACE VALUE OF ₹ 1/- EACH (INDIAN RUPEE ONE ONLY) AT A PRICE OF ₹ 240 (TWO HUNDRED FORTY ONLY)')
    r = c.read_buyback(up)
    assert (r['says'], r['price'], r['shares']) == ('raised', 240, 6125000)
    market = 'approved the Buyback of up to 22,15,256 equity shares through the open market route at a price of ₹ 478.50 per Equity Share, for an amount not exceeding ₹ 106 crore.'
    m = c.read_buyback(market)
    assert (m['route'], m['price'], m['max_price']) == ('market', None, 478.5)   # SIS: bought at the market's price, so this is the most it pays


def test_the_exchanges_record_date_fills_what_no_letter_gave():
    ann = _ann(('N', '2026-12-11T16:22:00', 'Buyback', 'x'))
    reads, t, _, _ = _run(ann, {'u/0': VOTE})
    assert pd.isna(t.at[0, 'record_date'])
    lists = [None, pd.DataFrame({'symbol': ['N', 'N', 'M'], 'isin': ['x', 'x', 'y'], 'subject': ['Buy Back', 'Dividend', 'Buy Back'], 'record_date': ['2026-12-30', '2026-12-28', '2026-12-29'], 'ex_date': [None] * 3})]
    t = c.build(ann, reads, '2026-12-28', lists=lists)
    assert t.at[0, 'record_date'] == pd.Timestamp('2026-12-30') and t.at[0, 'last_day_to_buy'] == pd.Timestamp('2026-12-29') and t.at[0, 'state'] == 'coming'
    assert t.attrs['record_dates'] == {'filled': ['N 2026-12-30'], 'changed': []}


def test_a_buyback_from_the_market_shows_its_price_as_the_most_it_may_pay():
    # SIS, 2026: one letter named the price, another the way of buying, and the page called it a fixed price
    a = pd.DataFrame([{'event_id': i, 'symbol': 'SISX', 'isin': 'I', 'company': 'S', 'subject': 'Buyback', 'text': 'Board approved the buyback', 'file_url': i, 'broadcast_at': d} for i, d in (('a', '2026-12-01 10:00'), ('b', '2026-12-02 10:00'))])
    base = {'symbol': 'SISX', 'isin': 'I', 'company': 'S', 'about': 'buyback', 'version': c.VERSION, 'status': 'ok', 'says': 'approved'}
    x = c.build(a, pd.DataFrame([{**base, 'event_id': 'a', 'price': 478.5}, {**base, 'event_id': 'b', 'route': 'market'}]).reindex(columns=c.READ_COLUMNS), '2026-12-10')
    assert pd.isna(x['price'].iloc[0]) and x['max_price'].iloc[0] == 478.5 and x['route'].iloc[0] == 'market'
