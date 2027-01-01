"""Offers a company has announced and that have not run yet: buybacks before their record date (or still buying from the
market), and share sales to institutions (QIP) that are open now. Read from the company's own filing on NSE, or on BSE where it files only there.

`buybacks` and `tenders` learn of a buyback only once its window opens, which is after the record date: too late for
anyone who does not hold the share (Vedanta Aluminium, Rs 425, record date 29 Dec 2026: announced on 22 Dec, on no page
until the day itself). `qip` starts at the allotment, when the sale is over.

Pure functions: `wanted` picks the announcements to read, `read_buyback` and `read_qip` turn one filing's text into
terms, `build` makes one row an offer. scripts/coming_offers.py downloads the files and writes the table.

A figure is kept only where the filing agrees with itself: price x shares must be the amount it names (within 3%; for a
buyback from the market price x shares may only be the amount or less). Otherwise the row says so and carries no price.
Only the terms are kept, never the filing's text: filings hold names, phone numbers and holders' lists.
"""
from __future__ import annotations

import re
import unicodedata

import pandas as pd

FEWEST = 1000        # a smaller count is a face value ("2 each fully paid-up equity shares": DCW, Oct 2026)
VERSION = 3          # raise it when the reading changes: every filing in the window is then read again
HAND_IN_DAYS = 9    # trading days: a tender opens within 4 of its record date and stays open 5 (SEBI buyback rules, 2018 as amended); none is called open after this
WINDOW_DAYS = 200    # an approval can wait two months for a postal ballot, and buying from the market then runs up to 66 trading days
QIP_DAYS = 14        # a QIP closes within days; one with no closing filed after this is no longer called open

READ_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'broadcast_at', 'file_url', 'about', 'version', 'status', 'reason', 'says', 'route', 'price',
                'max_price', 'shares', 'amount', 'pct_of_company', 'record_date', 'needs_holders_vote', 'owners_take_part', 'floor_price',
                'max_discount', 'issue_price', 'event_date']
COLUMNS = ['offer_id', 'kind', 'symbol', 'isin', 'company', 'state', 'route', 'announced_on', 'price', 'max_price', 'shares', 'amount', 'pct_of_company',
           'record_date', 'last_day_to_buy', 'needs_holders_vote', 'owners_take_part', 'floor_price', 'max_discount', 'issue_price', 'ended_on',
           'read', 'reason', 'file_url', 'filed_on']

BUYBACK = re.compile(r'buy[\s-]*back', re.I)
QIP = re.compile(r'\bQIP\b|qualified institution', re.I)
# not worth a download: the offer is over, or the same terms on a copy of the newspaper
ENDED = re.compile(r'clos(?:ure|ing) of (?:the )?buy|post[\s-]*buy|completion of (?:the )?buy', re.I)
PAST_RECORD = re.compile(r'letter of offer|tender(?:ing)? period|tender form|extinguish', re.I)
TAKEN = re.compile(r'extinguish', re.I)   # the shares are bought and cancelled: nothing is left to hand in
TOLD = re.compile(r'outcome|\bapproved\b|approval of (?:the )?buy|record date', re.I)   # a decision; a notice that a board "will consider and approve" one is not an offer
ANNOUNCED = re.compile(r'public announcement', re.I)   # the newspaper page itself: used only for what no letter said
SKIP = re.compile(r'newspaper|email communication|committee constitution|press release', re.I)
QIP_SKIP = re.compile(r'newspaper|press release|in-principle|allotment', re.I)
CHANGED = re.compile(r'addendum|corrigendum', re.I)   # a change to the offer: always read
RECORD = re.compile(r'record date for the purpose of buy[\s-]*back\s+is\s+(\d{1,2}-[A-Za-z]{3}-\d{4})', re.I)

CUR = r'(?:₹|Rs\.?|INR|Rupees|[z~`?]|\b[xX](?= ?\d))'   # a scan gives the rupee sign as z, ~ or X ('X 1,547.18': Manorama, 29 Jun 2026)
NUM = r'(\d+(?:,\d+)*(?:\.\d+)?)(?!\d|,\w|, \d)'   # a scan's '40,00,G0,000' is no number
MONTHS = 'January|February|March|April|May|June|July|August|September|October|November|December'
DAY = rf'((?:{MONTHS})\s+\d{{1,2}},?\s*\d{{4}}|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS}),?\s*\d{{4}}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}})'
UNIT = {'crore': 1e7, 'cr': 1e7, 'lakh': 1e5, 'lac': 1e5, 'million': 1e6}


def flat(text) -> str:
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(text or '')).replace('“', '"').replace('”', '"')).strip()


def _n(s):
    try:
        return float(str(s).replace(',', ''))
    except (TypeError, ValueError):
        return None


def _day(s):
    s = re.sub(r'(?<=\d)(st|nd|rd|th)\b', '', str(s or ''))
    d = pd.to_datetime(s, errors='coerce', dayfirst=True)
    return None if pd.isna(d) else d.normalize()


def _money(t: str, lead: str):
    m = re.search(lead + rf'\s*{CUR}\s*{NUM}\s*(?:/-)?\s*(crores?|cr\b|lakhs?|lacs?|million)?', t, re.I)
    if not m:
        return None
    unit = (m[m.lastindex] or '').lower().rstrip('s') if m.lastindex and not m[m.lastindex][:1].isdigit() else ''
    num = next(g for g in m.groups() if g and g[:1].isdigit())
    v = _n(num)
    return v if v >= 1e6 else v * UNIT.get(unit, 1)   # 'Rs. 50,00,00,000 Crores' is fifty crore (Dhampur Bio, 14 Nov 2026)


def read_buyback(text) -> dict:
    """The terms in one filing. `says`: 'approved', 'raised' (a new price), 'dropped' or 'nothing' (a notice, or a letter that names no terms)."""
    t = flat(text)
    out = {'says': 'nothing', 'record_date': None}
    if not BUYBACK.search(t):
        return out
    m = re.search(rf'(?:fixed|record date (?:is|shall be|as|for)|purpose of buy[\s-]*back is)[^.]{{0,40}}?(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)?,?\s*{DAY}[^.]{{0,60}}', t, re.I)
    if m and re.search('record date', t[max(0, m.start() - 60):m.end() + 60], re.I):
        out['record_date'] = _day(m[1])
    if out['record_date'] is None:   # 'the Record Date for determining the entitlement and names of the equity shareholders ... shall be October 9, 2026' (TCI)
        m = re.search(rf'record date for (?:determining|the purpose|ascertaining)[^.]{{0,220}}?\b(?:shall be|is|will be|as)\s+(?:\w+day,?\s*)?{DAY}', t, re.I)
        out['record_date'] = _day(m[1]) if m else None
    # "shall not withdraw the buyback" is in every filing: only a decision counts
    if re.search(r'no further actions? (?:shall |will )?be taken|terms of the buy[\s-]*back be revisited|(?:decided|resolved|approved)[^.]{0,60}(?:withdraw|cancel|not to proceed)[^.]{0,40}buy[\s-]*back', t, re.I):
        return {**out, 'says': 'dropped', 'record_date': None}
    # the board may raise the price until the day before the record date (Jyothy Labs, 9 Nov 2026: 215 to 240)
    m = re.search(rf'(?:increase[sd]?|revis(?:ed|ion))[^.₹]{{0,80}}?(?:from\s*)?{CUR}\s*{NUM}\s*(?:/-)?\s*(?:\([^)]*\)\s*)?(?:per (?:equity )?share\s*)?to\s*{CUR}\s*{NUM}', t, re.I)
    if m and 'price' in t[max(0, m.start() - 60):m.end()].lower() and _n(m[2]) > _n(m[1]):
        # the letter may restate the offer at its new price: 'BUYBACK UP TO 61,25,000 ... AT A PRICE OF ₹ 240' (Jyothy Labs)
        n = re.search(rf'up ?to\s+{NUM}\s*(?:\([^)]*\))?[^.₹]{{0,160}}?shares.{{0,200}}?price of\s*{CUR}\s*{NUM}', t, re.I)
        count = _n(n[1]) if n and _n(n[2]) == _n(m[2]) and _n(n[1]) >= FEWEST else None
        return {**out, 'says': 'raised', 'price': _n(m[2]), 'shares': count}
    route = 'market' if re.search(r'open market', t, re.I) else 'tender' if re.search(r'tender offer|proportionate basis', t, re.I) else None
    ceil = _money(t, r'price\s*(?:\([^)]*\)\s*)?not exceeding')
    price = _money(t, r'price\s*(?:\([^)]*\)\s*)?(?:of|being|shall be|at|is)') if ceil is None else None
    amount = _money(t, r'(?:amount|consideration|size)\s*(?:\([^)]*\)\s*)?(?:of up to|of|not exceeding|up to|being|aggregating to)')
    m = (re.search(rf'(?:up ?to|not exceeding|maximum (?:of|number of))\s+(?:an? )?{NUM}\s*(?:\([^)]*\))?[^.₹]{{0,80}}?(?:equity )?shares', t, re.I)
         or re.search(rf'(?:purchase|buy[\s-]*back)[^.₹]{{0,60}}?{NUM}\s*(?:\([^)]*\))?[^.₹]{{0,60}}?equity shares', t, re.I))
    amount = amount if amount and amount >= 1e6 else None
    shares = _n(m[1]) if m and _n(m[1]) >= FEWEST else None
    pct = None
    if m:
        tail = t[m.start():m.start() + 700]
        for q in re.finditer(r'(\d{1,2}(?:\.\d+)?) ?%\)?\s*(?:\([^)]*\)\s*)?(?:of|to)\s+(?:the )?(?:total|aggregate|existing|paid|fully|number|issued)', tail, re.I):
            if _n(q[1]) != 25 and 'reserve' not in tail[q.end():q.end() + 140].lower():   # 25% is the law's limit, quoted in many (DCW, Oct 2026);
                #   # "8.04% of the paid-up capital and free reserves" is the amount, not the shares
                pct = _n(q[1])
                break
    if price is None and ceil is None:
        said = re.search(r'approved[^.]{0,250}buy[\s-]*back|buy[\s-]*back[^.]{0,250}approved', t, re.I) and amount
        return {**out, 'says': 'approved' if said else 'nothing', 'route': route, 'amount': amount, 'reason': 'its price was not found in the text' if said else None}
    if amount is None and (shares is None or route is None) and route != 'market':   # a letter that names the price only, or a subsidiary buying from its parent (Digicontent, 28 Sep 2026)
        return {**out, 'price': price, 'max_price': ceil}
    if route == 'market' and price:   # bought at the market's price: a price named there is the most it may pay (SIS, 29 Jun 2026)
        price, ceil = None, price
    bad = None
    if not (amount and shares):
        pct = None   # a percentage that nothing confirms may be the law's 25% limit (DCW, Oct 2026)
    if amount and shares:
        value = shares * (price or ceil)
        if price and not .97 <= value / amount <= 1.03 or ceil and value > amount * 1.03:
            bad = 'its price, shares and amount do not agree with each other'
        elif ceil and value < amount * .97:
            shares, pct = None, None   # the smaller number the filing must buy, not the most it can
    no = re.search(r'(?:excluding|other than|except)[^.]{0,20}(?:the )?promoters|promoter[^.]{0,260}(?:to |will |shall |do )?not (?:to )?(?:participate|tender)', t, re.I)
    yes = re.search(r'including (?:the )?(?:members of the )?promoter|promoter[^.]{0,200}(?:intend|confirm|intention|wish)[^.]{0,120}to participate', t, re.I)
    vote = re.search(r'subject to (?:the )?(?:approval of (?:the )?(?:shareholders|members)|(?:shareholders|members).{0,3} approval)', t, re.I)
    # VAML's filing is under the board's own power and names no vote; ALLDIGI's says the vote is done
    return {**out, 'says': 'approved', 'route': route, 'price': None if bad else price, 'max_price': None if bad else ceil, 'shares': None if bad else shares, 'amount': amount,
            'pct_of_company': None if bad else pct, 'needs_holders_vote': bool(vote), 'owners_take_part': False if no else True if yes else None, 'reason': bad}


def read_qip(text) -> dict:
    """`says`: 'opened' (with the floor price), 'closed' (with the price paid) or 'nothing' (a draft, a board's plan)."""
    t = flat(text)
    m = re.search(rf'clos(?:ure|ing) of the (?:proposed )?issue\b(?!\s+period).{{0,30}}?(?:today|on)\b.{{0,20}}?{DAY}', t, re.I)
    if m:
        paid, tail = None, t[m.end():]
        for q in re.finditer(rf'price[^₹]{{0,140}}?{CUR}\s*{NUM}', tail, re.I):
            if 'floor' not in tail[max(0, q.start() - 8):q.end()].lower() and 'premium' not in q[0].lower():
                paid = _n(q[1])
                break
        f = re.search(rf'floor price[^₹]{{0,60}}?{CUR}\s*{NUM}', tail, re.I)
        if paid and f and not .9 <= paid / _n(f[1]) <= 1.5:   # the law allows 5% off the floor price
            paid = None
        return {'says': 'closed', 'event_date': _day(m[1]), 'issue_price': paid}
    m = re.search(rf'opening of the (?:proposed )?issue\b.{{0,30}}?(?:today|on)\b.{{0,20}}?{DAY}', t, re.I)
    if not m:
        return {'says': 'nothing'}
    f = re.search(rf'floor price[^₹]{{0,160}}?{CUR}\s*{NUM}\s*(?:/-)?\s*per (?:equity )?share', t, re.I)
    d = re.search(r'discount of (?:not more than|up ?to)\s*(\d+(?:\.\d+)?) ?%', t, re.I)
    return {'says': 'opened', 'event_date': _day(m[1]), 'floor_price': _n(f[1]) if f else None, 'max_discount': _n(d[1]) if d else None,
            'reason': None if f else 'its floor price was not found in the text'}


def _said(a: pd.DataFrame) -> pd.Series:
    return a['subject'].fillna('').astype(str) + ' | ' + a['text'].fillna('').astype(str)


def recent(ann: pd.DataFrame, today) -> pd.DataFrame:
    """The window's announcements about a buyback or a QIP, oldest first, each `about` one of them."""
    if ann is None or ann.empty:
        return pd.DataFrame(columns=['event_id', 'symbol', 'isin', 'company', 'subject', 'text', 'file_url', 'broadcast_at', 'said', 'about'])
    a = ann[~ann['event_id'].astype(str).str.startswith('nse:xbrl:')].copy()
    a['broadcast_at'] = pd.to_datetime(a['broadcast_at'].astype(str).str[:19], errors='coerce')
    a = a[a['broadcast_at'] >= pd.Timestamp(today) - pd.Timedelta(days=WINDOW_DAYS)]
    a['said'] = _said(a)
    a['about'] = ['buyback' if BUYBACK.search(s) else 'qip' if QIP.search(s) else None for s in a['said']]
    return a[a['about'].notna()].drop_duplicates('event_id').sort_values('broadcast_at', kind='stable')


def wanted(ann: pd.DataFrame, today) -> pd.DataFrame:
    """The filings to read: those that may hold terms, one of each file sent twice."""
    a = recent(ann, today)
    if a.empty:
        return a
    bb = a['about'].eq('buyback')
    drop = bb & a['said'].str.contains(ENDED) | bb & a['said'].str.contains(PAST_RECORD) | bb & a['said'].str.contains(SKIP) | ~bb & a['said'].str.contains(QIP_SKIP)
    return a[~drop & a['file_url'].notna()].drop_duplicates('file_url')


def hand_in_end(record, closed=()) -> pd.Timestamp | None:
    """The last day a tender offer can still be open, counted in trading days from its record date (Christmas and a long weekend moved the
    end past a fixed 14 days, or kept a closed one open). The filed closing day, where known, is used before this."""
    if record is None or pd.isna(record):
        return None
    off, d, n = {pd.Timestamp(x).normalize() for x in closed}, pd.Timestamp(record).normalize(), 0
    while n < HAND_IN_DAYS:
        d += pd.Timedelta(days=1)
        n += d.weekday() < 5 and d not in off
    return d


def last_buying_day(record, closed=()) -> pd.Timestamp | None:
    """The last trading day whose shares reach the buyer by the record date: a trade settles one trading day later, so the
    trading day before it. `closed`: the exchange's listed holidays."""
    if record is None or pd.isna(record):
        return None
    off = {pd.Timestamp(d).normalize() for d in closed}
    d = pd.Timestamp(record).normalize()
    while d.weekday() > 4 or d in off:   # a record date on a closed day: the shares must already be there on the trading day before
        d -= pd.Timedelta(days=1)
    d -= pd.Timedelta(days=1)
    while d.weekday() > 4 or d in off:
        d -= pd.Timedelta(days=1)
    return d


TERMS = ('route', 'price', 'max_price', 'shares', 'amount', 'pct_of_company', 'needs_holders_vote', 'owners_take_part')


def _has(v) -> bool:
    return v is not None and not (isinstance(v, float) and v != v) and v is not pd.NaT


def record_dates(table: pd.DataFrame, lists) -> tuple[pd.DataFrame, dict]:
    """The exchanges' own lists of record dates ('Buy Back' in `actions` and `coming_actions`) beside the letters': a date no letter gave is filled
    in, and where the two differ the exchange's stands (a tender's record date was blank for 4 of 25, blind sample, 1 Jan 2027)."""
    n = {'filled': [], 'changed': []}
    lists = [x for x in lists if x is not None and len(x)]
    if not len(table) or not lists:
        return table, n
    a = pd.concat([x.reindex(columns=['symbol', 'isin', 'subject', 'record_date', 'ex_date']) for x in lists], ignore_index=True)
    a = a[a['subject'].fillna('').astype(str).str.contains(BUYBACK)]
    a['day'] = pd.to_datetime(a['record_date'], errors='coerce').fillna(pd.to_datetime(a['ex_date'], errors='coerce')).dt.normalize()
    table = table.copy()
    for i, r in table[table['kind'].eq('buyback') & ~table['route'].eq('market')].iterrows():
        last = r['ended_on'] if pd.notna(r['ended_on']) else pd.Timestamp.max
        d = a.loc[(a['symbol'].eq(r['symbol']) | a['isin'].eq(r['isin'])) & a['day'].gt(r['announced_on']) & a['day'].le(last), 'day']
        if len(d) and d.min() != r['record_date']:
            n['filled' if pd.isna(r['record_date']) else 'changed'].append(f"{r['symbol']} {d.min():%Y-%m-%d}")
            table.at[i, 'record_date'] = d.min()
    return table, n


def build(ann: pd.DataFrame, reads: pd.DataFrame, today, closed=(), lists=()) -> pd.DataFrame:
    """One row an offer. state: 'coming' (approved, and no record date yet or one that has not passed), 'buying'
    (from the market, its public announcement is out), 'hand_in' (the record date has passed and holders can give in their shares, now or
    within days), 'open' (a QIP),
    'over' or 'dropped'. A filing that could not be read still makes a row, `read` False with the reason. `lists`: the exchanges' lists of
    record dates (`record_dates`), whose counts are in the table's `attrs`."""
    a = recent(ann, today)
    got = {r['event_id']: r for r in reads.to_dict('records')} if reads is not None and len(reads) else {}
    today = pd.Timestamp(today).normalize()
    out = []
    for (sym, about), g in a.groupby(['symbol', 'about'], sort=False):
        cur = None
        for r in g.to_dict('records'):
            day, rd = r['broadcast_at'].normalize(), got.get(r['event_id'])
            new = lambda **k: {'offer_id': f'{about}:{sym}:{day:%Y%m%d}', 'kind': about, 'symbol': sym, 'isin': r['isin'], 'company': r['company'], 'announced_on': day, 'read': True, 'file_url': r['file_url'], **k}  # noqa: E731,B023
            if about == 'buyback':
                m = RECORD.search(r['said'])
                rec = _day(m[1]) if m else None
                if cur and ENDED.search(r['said']) and not SKIP.search(r['said'].split('|')[0]):
                    cur.update(state='over', ended_on=day)
                    cur = None
                    continue
                if cur and cur.get('route') != 'market' and PAST_RECORD.search(r['said']):
                    # the letter of offer goes out as the offer opens, not when it ends (Vedanta Aluminium: letter 31 Dec 2026, open 1 to 7 Jan)
                    if TAKEN.search(r['said']):
                        cur.update(state='over', ended_on=cur.get('ended_on') or day)
                    else:
                        cur.setdefault('_letter', day)
                    continue
                if rd is not None and rd['status'] == 'ok' and rd['says'] == 'dropped':
                    if cur:
                        cur.update(state='dropped', ended_on=day, file_url=r['file_url'])
                    cur = None
                    continue
                if cur and rd is not None and rd['status'] == 'ok' and rd['says'] == 'raised':   # fewer shares at a higher price: the old count is wrong now
                    cur.update({'max_price' if cur.get('route') == 'market' else 'price': rd['price']}, shares=rd.get('shares') if _has(rd.get('shares')) else None, pct_of_company=None, file_url=r['file_url'])
                fresh = rd is not None and rd['status'] == 'ok' and rd['says'] == 'approved'
                unread = rd is not None and rd['status'] != 'ok' and re.search(TOLD, r['said'])
                if fresh or unread or rec is not None:
                    if cur is None:
                        cur = new()
                        out.append(cur)
                    if fresh:
                        got_ = {k: rd[k] for k in TERMS if _has(rd.get(k))}
                        if ANNOUNCED.search(r['said']) and (_has(cur.get('price')) or _has(cur.get('max_price'))):
                            got_ = {k: v for k, v in got_.items() if not _has(cur.get(k))}
                        else:
                            cur['file_url'] = r['file_url']
                        if cur.get('needs_holders_vote'):   # a later letter need not repeat it; the record date ends it
                            got_.pop('needs_holders_vote', None)
                        if _has(got_.get('owners_take_part')):   # some owners sell and some do not (Vedanta Aluminium): said by nobody here
                            cur['_own'] = cur.get('_own', set()) | {bool(got_['owners_take_part'])}
                            got_['owners_take_part'] = got_['owners_take_part'] if len(cur['_own']) == 1 else None
                        cur.update(got_)
                        if _has(cur.get('price')):
                            cur['max_price'] = None
                    if unread and not cur.get('amount'):
                        cur.update(read=False, reason=rd['reason'])
                    if fresh:
                        cur.update(read=True, reason=rd.get('reason') if _has(rd.get('reason')) and not _has(cur.get('price')) and not _has(cur.get('max_price')) else None)
                if cur and ANNOUNCED.search(r['said']):   # it comes after any vote, and a purchase from the market starts within days of it
                    cur.update(needs_holders_vote=False, _public=True)
                if cur and rec is not None:
                    cur['_named'] = True   # the date the company gave under NSE's own heading: a later letter's wording does not move it (VRL, Oct 2026)
                elif not (cur and cur.get('_named')) and rd is not None and rd['status'] == 'ok' and _has(rd.get('record_date')):
                    rec = rd['record_date']
                if cur and rec is not None:
                    cur.update(record_date=pd.Timestamp(rec), needs_holders_vote=False)
            else:
                if rd is not None and rd['status'] == 'ok' and rd['says'] == 'opened':
                    cur = new(state='open', floor_price=rd.get('floor_price'), max_discount=rd.get('max_discount'), reason=rd.get('reason') if _has(rd.get('reason')) else None)
                    if _has(rd.get('event_date')):
                        cur['announced_on'] = pd.Timestamp(rd['event_date'])
                    if not (out and out[-1]['offer_id'] == cur['offer_id']):   # the same letter under two headings
                        out.append(cur)
                    else:
                        cur = out[-1]
                elif cur and (rd is not None and rd['status'] == 'ok' and rd['says'] == 'closed' or re.search(r'allotment|clos(?:ure|ing)', r['said'], re.I)):
                    cur.update(state='over', ended_on=cur.get('ended_on') or day)
                    if rd is not None and _has(rd.get('issue_price')):
                        cur['issue_price'] = rd['issue_price']
    for r in out:   # one letter names the price and another says it is bought from the market: that price is the most it may pay (SIS, 2026)
        if r['kind'] == 'buyback' and r.get('route') == 'market' and _has(r.get('price')):
            r.update(max_price=r['max_price'] if _has(r.get('max_price')) else r['price'], price=None)
    public = pd.Series([bool(r.get('_public')) for r in out], dtype=bool)
    letter = pd.Series([r.get('_letter') for r in out], dtype='datetime64[ns]')
    x = pd.DataFrame(out).reindex(columns=COLUMNS)
    if x.empty:
        return x
    x['filed_on'] = pd.to_datetime(x['file_url'].map(a.drop_duplicates('file_url').set_index('file_url')['broadcast_at'])).dt.normalize()   # BSE moves a file after two days: its link needs the day
    for k in ('announced_on', 'record_date', 'ended_on'):
        x[k] = pd.to_datetime(x[k])
    for k in ('price', 'max_price', 'shares', 'amount', 'pct_of_company', 'floor_price', 'max_discount', 'issue_price'):
        x[k] = pd.to_numeric(x[k], errors='coerce')
    x['shares'] = x['shares'].where(x['shares'] >= FEWEST)   # readings saved before the rule
    x, given = record_dates(x, lists)
    x.attrs['record_dates'] = given
    x['last_day_to_buy'] = pd.to_datetime([last_buying_day(d, closed) for d in x['record_date']])
    x['last_day_to_buy'] = x['last_day_to_buy'].where(x['kind'].eq('buyback') & ~x['route'].eq('market'))
    open_ = x['state'].isna()
    x.loc[open_ & x['route'].eq('market') & public, 'state'] = 'buying'
    since = x['record_date'].fillna(pd.to_datetime(letter))
    ahead = open_ & x['state'].isna() & (since < today)
    x.loc[ahead, 'state'] = 'hand_in'
    x.loc[ahead & (x['route'].eq('market') | (pd.to_datetime([hand_in_end(d, closed) for d in since]) < today)), 'state'] = 'over'
    x['state'] = x['state'].fillna('coming')
    x.loc[x['state'].eq('open') & (x['announced_on'] < today - pd.Timedelta(days=QIP_DAYS)), 'state'] = 'over'
    return x.sort_values(['announced_on', 'symbol'], ascending=[False, True], kind='stable').reset_index(drop=True)
