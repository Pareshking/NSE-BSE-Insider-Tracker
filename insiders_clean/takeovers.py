"""Takeover (open) offers as the companies and the regulator file them, from the day they are announced.

NSE's own list (`tenders`) starts on the day an offer opens and has no BSE-only company: 64 of the 70 companies with takeover filings in
Oct-Dec 2026 were in no table. The filings of one offer, in order: public announcement, detailed public statement, draft letter of
offer, letter of offer (with the real dates), opening advertisement, post-offer advertisement. Months can pass between two of them.

Pure functions: `wanted` picks the announcements to read, `read` turns one filing's text into terms, `build` makes one row an offer.
scripts/takeover_offers.py downloads the files and writes the table.

A price is kept only where the filing agrees with itself: shares x price is the amount it names, or it says both twice. Dates are kept only
where the offer stays open for the ten working days the rules ask for (SEBI takeover rules 2011, regulation 18(8)).
A buyer who is a person is never named: the table says how many, and a company's name only where it reads as one.
"""
from __future__ import annotations

import re

import pandas as pd

from insiders_clean.coming import CUR, MONTHS, NUM, UNIT, _n, flat

VERSION = 1

READ_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'broadcast_at', 'file_url', 'stage', 'version', 'status', 'reason', 'price', 'shares', 'pct', 'amount', 'checked',
                'buyer', 'buyers', 'target', 'opens', 'closes', 'firm', 'conditional', 'approvals', 'exchange']
COLUMNS = ['offer_id', 'symbol', 'isin', 'company', 'state', 'announced_on', 'stage', 'price', 'shares', 'pct', 'amount', 'buyer', 'buyers', 'opens', 'closes', 'dates_firm',
           'conditional', 'approvals', 'ended_on', 'last_filed_on', 'read', 'reason', 'file_url', 'filed_on', 'exchange']

# ---- which announcements ---------------------------------------------------------------------------------------------------------

OFFER = re.compile(r'open offer|detailed public statement|letter of offer|post[ -]?offer|pre[ -]?offer|offer opening|public announ?cement', re.I)
NOT_BODY = re.compile(r'buy[\s-]*back|rights? (?:issue|entitlement|equity)|right issue|delisting|\bIPO\b|initial public|\bCIRP\b|insolvency|liquidat|resolution (?:plan|professional)|expression of interest|\bform g\b', re.I)
NOT_HEAD = re.compile(r'reclassif|31A|trading window|reg(?:ulation|\.)? ?(?:29|31|10)\b|credit rating|financial results|postal ballot|debenture|resignation|partly paid', re.I)
STAGES = [('opinion', r'recommendation|independent director|\bIDC\b|committee of ID\b'), ('withdrawn', r'withdraw(?:al|n|s)?\b.{0,40}offer|offer.{0,40}withdraw'), ('post', r'post[ -]?(?:open )?offer'),
          ('opening', r'pre[ -]?offer|offer opening|opening of (?:the )?(?:open )?offer'), ('change', r'corrigend|addendum'), ('draft', r'draft letter of offer|\bDLO?O?F\b'), ('letter', r'letter of offer|\bLOF\b'),
          ('statement', r'detailed public statement|\bDPS\b'), ('announced', r'public announ?cement'), ('update', r'open offer')]
READ_STAGES = ('announced', 'statement', 'change', 'draft', 'letter', 'opening', 'update')
ANN = ['event_id', 'symbol', 'isin', 'company', 'subject', 'text', 'file_url', 'broadcast_at', 'exchange']
ENDED_DAYS = 120    # after this an ended offer's filings are not read, and a new document without an announcement is a new offer
QUIET_DAYS, QUIET_MORE = 120, 260   # planned dates passed this long ago and nothing filed since; with no planned dates, a year and more (Castrol India waited eleven months)
GONE_DAYS = 90      # an offer that closed longer ago is left out of the table


def stage_of(head: str, body: str = '') -> str | None:
    """The kind of filing, from its heading and the exchange's summary. None: it is not about a takeover offer, or holds no terms."""
    said = f'{head} {body}'
    if not OFFER.search(said) or NOT_BODY.search(said) or NOT_HEAD.search(head):
        return None
    # the manager's summary: '... has submitted to BSE a copy of Pre-offer Advertisement in accordance with ...': the document is what follows "copy of"
    copy = re.search(r'cop(?:y|ies) of (.{0,110})', body, re.I)
    if re.search(r'please note that in relation to|shares (?:have been )?tendered', body, re.I) and not copy:
        return 'count'   # the day's number of shares handed in
    st = next((k for where in ((head, copy[1]) if copy else (head, body)) for k, rx in STAGES if k != 'update' and re.search(rx, where, re.I)), None) or 'update'
    if copy and st == 'announced' and re.match(r'(?:the )?letter of offer', copy[1], re.I):   # a wrong heading over the right summary (530173, 4 Dec 2026)
        st = 'letter'
    if st in ('announced', 'update') and not re.search(r'open offer|\bSAST\b|takeover|substantial acqui', said, re.I):   # a newspaper's "public announcement" of anything else
        return None
    return None if st == 'opinion' else st


def staged(ann: pd.DataFrame, today) -> pd.DataFrame:
    """The announcements about a takeover offer, each with its `stage` and the offer it belongs to (`offer_id`), oldest first."""
    a = ann[ann['subject'].astype(str).str.contains(OFFER) | ann['text'].astype(str).str.contains(OFFER)].copy()
    a['broadcast_at'] = pd.to_datetime(a['broadcast_at'], errors='coerce', format='mixed').dt.tz_localize(None)
    a['stage'] = [stage_of(str(h or ''), str(b or '')) for h, b in zip(a['subject'], a['text'])]
    a = a[a['stage'].notna() & a['broadcast_at'].notna() & (a['broadcast_at'] < pd.Timestamp(today) + pd.Timedelta(days=1))].sort_values('broadcast_at', kind='stable')
    a['offer_id'], a['ended'] = None, pd.NaT
    ids, ends = {}, {}
    for _, g in a.groupby('symbol', sort=False):
        cur, end = None, None
        for i, r in g.iterrows():
            day = r['broadcast_at'].normalize()
            if cur is None or (end is not None and ((r['stage'] == 'announced' and (day - end).days > 3) or (r['stage'] in ('statement', 'draft') and (day - end).days > ENDED_DAYS))):
                if r['stage'] in ('post', 'withdrawn'):   # the end of an offer that began before our files do
                    continue
                cur, end = f"{r['symbol']}:{day:%Y%m%d}", None
            ids[i] = cur
            if r['stage'] in ('post', 'withdrawn') and end is None:
                end = day
                ends[cur] = end
    a['offer_id'] = a.index.map(ids)
    a = a[a['offer_id'].notna()]
    a['ended'] = pd.to_datetime(a['offer_id'].map(ends))
    return a


def wanted(ann: pd.DataFrame, today) -> pd.DataFrame:
    """The filings to read, offers that are still on first and the newest of each kind first. An offer that ended long ago is not read.
    The same document is filed by the company and again by the offer's manager: `alike` numbers the copies, and only one need be read."""
    a = staged(ann, today)
    a = a[a['stage'].isin(READ_STAGES) & a['file_url'].notna() & ~(a['ended'] < pd.Timestamp(today) - pd.Timedelta(days=GONE_DAYS))]
    a = a.sort_values('broadcast_at', ascending=False, kind='stable')
    a['alike'] = a.groupby(['offer_id', 'stage']).cumcount()
    a['_on'] = a['ended'].notna()
    return a.sort_values(['_on', 'alike'], kind='stable').drop(columns='_on')


# ---- one filing ------------------------------------------------------------------------------------------------------------------

WEEK = r'(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day'
DATE = (rf'(?:{WEEK},? ?)?(?:(?P<m1>{MONTHS})\s+(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?,?\s*(?P<y1>20\d\d)|(?P<d2>\d{{1,2}})\s?(?:st|nd|rd|th)?\s*(?P<m2>{MONTHS}),?\s*(?P<y2>20\d\d)'
        r'|(?P<d3>\d{1,2})[./-](?P<m3>\d{1,2})[./-](?P<y3>20\d\d))')
DATE_RE = re.compile(DATE, re.I)
AMOUNT = re.compile(rf'{CUR}\s*{NUM}(?:\s*/?-)?\s*(crores?|cr\b|lakhs?|lacs?|million)?', re.I)
COMPANY = re.compile(r'(?:\b(?:Limited|Ltd|LLP|Inc|Corporation|Corp|Plc|GmbH|LLC|L\.P|LP|B\.V|N\.V|S\.A|Pte|Bank|AG|Holdings?|Company|Co|Trust|Fund)\b\.?|S\.A\.|B\.V\.|N\.V\.)\s*$', re.I)
MANY = {'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6}


def _dates(t: str) -> list[tuple[int, pd.Timestamp]]:
    """(place, day) of each date whose weekday, where it is written, is the right one."""
    out = []
    for m in DATE_RE.finditer(t):
        g = m.groupdict()
        try:
            if g['m3']:
                day = pd.Timestamp(year=int(g['y3']), month=int(g['m3']), day=int(g['d3']))
            else:
                day = pd.to_datetime(f"{g['d1'] or g['d2']} {g['m1'] or g['m2']} {g['y1'] or g['y2']}", format='%d %B %Y')
        except ValueError:
            continue
        w = re.match(WEEK, m[0], re.I)
        if w and day.day_name().lower() != w[0].lower():
            continue
        out.append((m.start(), day))
    return out


def window(opens, closes) -> bool:
    """Ten working days: 11 to 20 calendar days apart with holidays, both on weekdays."""
    return 10 <= (closes - opens).days <= 20 and opens.weekday() < 5 and closes.weekday() < 5


OPEN_CUE = re.compile(r'(?:commenc\w+|open(?:s|ing)?\b|start\w*)', re.I)
CLOSE_CUE = re.compile(r'(?:clos(?:e|es|ure|ing)\b|expir\w+|\bend(?:s|ing)?\b)', re.I)


# a table's cell that breaks a date over two lines, with the next cell's words between: 'Thursday, January (“Offer Closing Date”) 7, 2027', 'Monday, November 2, Opening Date") 2026'
BROKEN = [(re.compile(rf'({WEEK},?\s+(?:{MONTHS}))\s+([^\d]{{1,70}}?)\s*(\d{{1,2}},\s*20\d\d)', re.I), r'\1 \3 \2'), (re.compile(rf'({WEEK},?\s+(?:{MONTHS})\s+\d{{1,2}},)\s+([^\d]{{1,70}}?)\s*(20\d\d)', re.I), r'\1 \3 \2'),
          (re.compile(rf'({WEEK},)\s+([^\d]{{1,70}}?)\s*((?:{MONTHS})\s+\d{{1,2}},\s*20\d\d)', re.I), r'\1 \3 \2'), (re.compile(rf'({WEEK},?\s+\d{{1,2}}\s+(?:{MONTHS}),?)\s+([^\d]{{1,70}}?)\s*(20\d\d)', re.I), r'\1 \3 \2')]
PAID = re.compile(r'payment|communicat|reject|refund|settle', re.I)   # the line after the close: the money is due ten working days later


def _last_cue(t: str) -> str | None:
    """The last word of opening or closing in a piece of text: what the date after it is."""
    o = max((m.start() for m in OPEN_CUE.finditer(t)), default=-1)
    c = max((m.start() for m in CLOSE_CUE.finditer(t)), default=-1)
    return None if o < 0 and c < 0 else 'open' if o > c else 'close'


def old_plan(stage, opens, filed) -> bool:
    """The letter and the opening notice come out before the offer opens (a day or so late at most): an opening day well before the filing is
    the first plan, printed beside the new dates."""
    return stage in ('letter', 'opening') and filed is not None and pd.notna(filed) and pd.Timestamp(opens) < pd.Timestamp(filed).normalize() - pd.Timedelta(days=3)


def tendering(t: str, stage: str = '', filed=None) -> tuple | None:
    """(first day, last day) to hand in shares: two dates ten working days apart, the word before the first one of opening and before the
    second one of closing (payment is due ten working days after the close: that pair is not it). The latest pair wins, as a letter's
    table gives the first plan beside the revised dates. Days that `old_plan` names are the first plan, the new ones not read (two offers by one buyer, Dec 2026: open to 12 Jan, and shown as closed in November)."""
    for rx, to in BROKEN:
        t = rx.sub(to, t)
    d, got = _dates(t), {}
    for i, (pa, a) in enumerate(d):
        before = t[max(0, pa - 170):pa]
        if _last_cue(before) != 'open' and not re.search(r'(?:from|period)[^.]{0,25}$', before, re.I):
            continue
        for pb, b in d[i + 1:i + 9]:
            if pb - pa > 420:
                break
            if window(a, b) and not PAID.search(t[pa:pb]) and re.search(r'tender|offer', t[max(0, pa - 250):pb + 60], re.I) and (_last_cue(t[pa:pb]) == 'close' or re.fullmatch(DATE + r'[^.]{0,30}?\b(?:to|till|until)\s*', t[pa:pb], re.I)):
                got[(a, b)] = got.get((a, b), 0) + 1
    got = {k: n for k, n in got.items() if not any(o[1] == k[0] for o in got)}   # the days after the close, to the payment
    got = {k: n for k, n in got.items() if not old_plan(stage, k[0], filed)}
    return max(got, key=lambda k: (k[0], got[k])) if got else None


def _amounts(t: str) -> list[float]:
    out = []
    for m in AMOUNT.finditer(t):
        v = _n(m[1])
        if v:
            out.append(v * UNIT.get((m[2] or '').lower().rstrip('s'), 1))
    return out


SHARES = re.compile(rf'(?:up\s?-?to|upto|acquir\w*|means|aggregat\w* of|offer shares?|offer size)[^.]{{0,60}}?{NUM}(?=\s*(?:\*|\([^)]{{0,160}}\)|\[[^\]]{{0,160}}\])?\s*(?:fully|partly|equity|shares|offer shares|\())', re.I)
PRICES = re.compile(rf'(?:price|@|at|(?:revis|increas|rais|enhanc)ed[^.]{{0,60}}?\bto)\s*(?:\([^)]{{0,40}}\)\s*)?(?:of|is|at|as|being|:|-|=|\s){{0,4}}\s*(?:of\s*)?(?:only\s*)?{CUR}\s*{NUM}', re.I)
PCT = re.compile(r'(\d{1,2}(?:\.\d+)?)\s*%')


LEAST = 26.0   # an offer is for at least 26% of the company, less only where the public holds less (regulation 7(1))


def _terms(t: str) -> dict:
    """Price, shares, share of the company and amount. The filing multiplies the seller's shares by the seller's price too, so the count must
    be the one for 26%, or stand in the offer's own heading."""
    out = {k: None for k in ('price', 'shares', 'pct', 'amount', 'checked')}
    sh, pr, offer = {}, {}, set()
    for m in SHARES.finditer(t):
        v = _n(m[1])
        if v and v >= 1000 and float(v).is_integer():
            sh.setdefault(v, []).append((m.start(), m.end(1)))
    for m in PRICES.finditer(t):
        v = _n(m[1])
        if v and v < 1e6:
            pr[v] = pr.get(v, 0) + 1
            lead = t[max(0, m.start() - 130):m.start() + 8]
            if re.search(r'offer', lead, re.I) and not re.search(r'warrant|preferential|issue price|purchase agreement|\bSPA\b|seller', lead, re.I):
                offer.add(v)
    amounts, good = sorted(set(_amounts(t))), []
    for s, at in sh.items():
        near = [PCT.search(re.split(r'\d{1,3}(?:,\d{2,3}){1,}', t[b:b + 260], maxsplit=1)[0]) for _, b in at]   # up to the next count
        pcts = [float(m[1]) for m in near if m and float(m[1]) <= 75]
        full = any(abs(x - LEAST) < .006 for x in pcts)
        head = min((a for a, _ in at if re.search(r'open offer[^.]{0,160}$', t[max(0, a - 170):a], re.I)), default=None)
        if not pcts or not (full or head is not None):
            continue
        for v, n in pr.items():
            exact = next((x for x in amounts if x > v and abs(x - s * v) <= max(2, 2e-6 * s * v)), None)
            near_ = next((x for x in amounts if x >= 1e5 and abs(x - s * v) <= 6e-3 * s * v), None) if v in offer else None   # an amount said in crore
            a = exact if exact is not None else near_
            if a is not None or (len(at) >= 2 and n >= 2 and v in offer):   # a price is only ever raised (regulation 18(4)): of two, the higher
                good.append(((full, v in offer, exact is not None, a is not None, 0 if full else -head, v if a is not None else n), v, s, LEAST if full else pcts[0], a))
    if good:
        _, v, s, pct, a = max(good)
        out.update(price=v, shares=s, pct=pct, amount=a if a is not None else s * v, checked='sum' if a is not None else 'twice')
    return out


def _buyer(t: str) -> tuple[str | None, int | None]:
    """(a company's name or None, how many buyers). A person's name is not kept."""
    named, people = [], 0
    for m in re.finditer(r'[("“\[][^)\]]{0,60}?["“\']\s*(?:the\s+)?Acquirer(?:\s?-?\s?(?:No\.?\s*)?(\d|I{1,3}|IV|V)\b)?\s*["”\']', t[:60000]):
        before = re.sub(r'\(?(?:formerly|previously|erstwhile)[^)]*\)|\([^()]*(?:PAN|CIN|aged|registration)[^()]*\)?', ' ', t[max(0, m.start() - 160):m.start()], flags=re.I).strip(' ,(')
        part = re.split(r'\b(?:by|and|of|with|from|to|means|i\.e\.|namely|that|is)\b|[,;:“”"]|\d\.', before)[-1].strip()
        if COMPANY.search(part) and 3 < len(part) < 80 and re.match(r'[A-Z0-9]', part):
            named.append(part)
        else:
            people += 1
        if named and not m[1]:   # a cover page can lose the name: the next mention has it
            break
    named = [re.sub(r'^(?:Information about |M/s\.? ?)+', '', x) for x in named]
    k = {int(x) if x.isdigit() else {'I': 1, 'II': 2, 'III': 3, 'IV': 4, 'V': 5}[x] for x in re.findall(r'Acquirer\s?-?\s?(?:No\.?\s*)?(\d|IV|I{1,3}|V)\b', t[:60000])}
    n = max(k) if k and k == set(range(1, max(k) + 1)) and len(k) > 1 else None
    return (named[0] if named else None), n


def whose(t: str, company: str) -> str | None:
    """'target' where the filing calls this company the target, 'buyer' where it only ever calls it the buyer, None where it says neither.
    No other company may stand between the name and the word ("Tata Steel Limited to the holders of APL Apollo Tubes Limited (Target Company)")."""
    name = re.sub(r'\W+', r'\\W+', re.sub(r'\W*\b(?:limited|ltd|the)\b\W*', ' ', str(company or ''), flags=re.I).strip())
    if len(name) < 3:
        return None

    def called(word: str) -> bool:
        for m in re.finditer(rf'{name}\W(?P<gap>.{{0,300}}?)["“\'(]\s*(?:the\s+)?(?:{word})\b', t, re.I):
            gap = re.sub(r'^\W*(?:limited|ltd)\b', '', re.sub(r'\([^()]*\)', ' ', m['gap']), flags=re.I)
            if not re.search(r'\b(?:limited|ltd|acquirers?|target)\b', gap, re.I):
                return True
        return False
    return 'target' if called('target company|target|TC') else 'buyer' if called('acquirers?') else None


def same_company(a, b) -> bool:
    k = lambda x: re.sub(r'\W+', '', re.sub(r'\b(?:limited|ltd|the|private|pvt)\b', '', str(x or '').lower()))  # noqa: E731
    return bool(k(a)) and k(a) == k(b)


def read(texts, stage: str, company: str = '', filed=None) -> dict:
    """The terms one filing gives. `texts`: the same filing in one or two reading orders (a newspaper page in columns reads rightly in only
    one of them); the first that agrees with itself is taken. Nothing of the text is kept."""
    ts = [flat(x) for x in ([texts] if isinstance(texts, str) else texts) if x and x.strip()]
    got = [_terms(t) for t in ts]
    out = next((g for g in got if g['price'] and g['pct'] == LEAST), None) or next((g for g in got if g['price']), None) or _terms('')
    if not any(re.search(r'open\s*offer', t, re.I) and re.search(r'target\s*company', t, re.I) for t in ts):   # a rights issue's or buyback's letter of offer names the takeover rules too
        return {**_terms(''), **{k: None for k in ('buyer', 'buyers', 'opens', 'closes', 'firm', 'conditional', 'approvals')}, 'target': 'other'}
    first = lambda f: next((v for v in map(f, ts) if v is not None), None)  # noqa: E731
    buyer, n = first(lambda t: _buyer(t)[0]), first(lambda t: _buyer(t)[1])
    w = first(lambda t: tendering(t, stage, filed)) if stage != 'announced' else None
    t = ts[0]
    low = re.search(r'not (?:conditional|subject to) (?:up)?on (?:any |the )?(?:minimum|a minimum)|not conditional on any|(?:is|being) not (?:a )?conditional', t, re.I)
    cond = False if low else True if re.search(r'(?:is|being) (?:a )?conditional (?:offer|upon|on)[^.]{0,80}minimum', t, re.I) else None
    none = re.search(r'no (?:other )?(?:statutory|regulatory)[^.]{0,60}approvals?[^.]{0,80}(?:is|are)? ?(?:required|needed)', t, re.I)
    need = re.search(r'required statutory approval|subject to (?:the )?(?:receipt|receiving)[^.]{0,80}approval|Competition Commission|receipt of[^.]{0,60}approvals?', t, re.I)
    who = first(lambda t: whose(t, company))
    return {**out, 'buyer': buyer, 'buyers': n, 'target': 'buyer' if same_company(buyer, company) else who, 'opens': w[0] if w else None, 'closes': w[1] if w else None,
            'firm': (stage in ('letter', 'opening', 'update')) if w else None, 'conditional': cond, 'approvals': True if need and not (none and not re.search('Competition Commission', t)) else False if none else None}


# ---- the table -------------------------------------------------------------------------------------------------------------------

def _has(v) -> bool:
    return v is not None and v == v and v is not pd.NaT


def build(ann: pd.DataFrame, reads: pd.DataFrame, today) -> pd.DataFrame:
    """One row an offer. state: 'announced' (no fixed dates yet; a planned pair may be there with `dates_firm` False), 'dates_set', 'open',
    'closed', 'withdrawn', 'quiet' (its planned dates passed four months ago and nothing was filed since). The newest filing that gives a figure wins. An offer none of whose filings could be read still makes a row, with the reason."""
    a, today = staged(ann, today), pd.Timestamp(today).normalize()
    got = {r['event_id']: r for r in reads.to_dict('records')} if reads is not None and len(reads) else {}
    out = []
    for oid, g in a.groupby('offer_id', sort=False):
        g = g.to_dict('records')
        opened = next((r for r in g if r['stage'] == 'announced'), None)
        cur = {'offer_id': oid, 'symbol': g[0]['symbol'], 'isin': g[-1]['isin'], 'company': g[-1]['company'], 'exchange': g[-1]['exchange'], 'announced_on': opened['broadcast_at'].normalize() if opened else None,
               'last_filed_on': g[-1]['broadcast_at'].normalize(), 'read': False, 'reason': None, 'file_url': g[0]['file_url'], 'filed_on': g[0]['broadcast_at'].normalize()}
        ended, others, seen, its = None, 0, 0, False
        for r in g:
            day, rd = r['broadcast_at'].normalize(), got.get(r['event_id'])
            if r['stage'] in ('post', 'withdrawn'):
                ended = ended or (r['stage'], day)
                continue
            if rd is None:
                continue
            seen += 1
            if rd['status'] != 'ok':
                cur['reason'] = cur['reason'] or rd['reason']
                continue
            if rd['target'] in ('buyer', 'other'):
                others += 1
                continue
            its = its or rd['target'] == 'target'
            if _has(rd['price']):
                cur.update({k: rd[k] for k in ('price', 'shares', 'pct', 'amount')}, read=True, file_url=r['file_url'], filed_on=day)
            if _has(rd['opens']) and not old_plan(r['stage'], rd['opens'], day) and (bool(rd['firm']) or not cur.get('dates_firm')):
                cur.update(opens=pd.Timestamp(rd['opens']), closes=pd.Timestamp(rd['closes']), dates_firm=bool(rd['firm']))
            for k in ('buyer', 'buyers', 'conditional', 'approvals'):
                if _has(rd[k]):
                    cur[k] = rd[k]
            if r['stage'] != 'update':
                cur['stage'] = r['stage']
        if others and not cur['read']:   # the buyer's own filing, or a rights issue's letter of offer
            continue
        if seen and not cur['read'] and not cur['reason'] and not its and not opened:   # read, and it never says this company is the one being bought
            continue
        if not seen and not opened and not any(r['stage'] in ('statement', 'draft') for r in g):   # nothing but "updates", none read
            continue
        cur['stage'] = cur.get('stage') or next((r['stage'] for r in reversed(g) if r['stage'] in READ_STAGES and r['stage'] != 'update'), None)
        firm = bool(cur.get('dates_firm'))
        if ended and ended[0] == 'withdrawn':
            cur.update(state='withdrawn', ended_on=ended[1])
        elif ended or (firm and cur['closes'] < today):
            cur.update(state='closed', ended_on=cur['closes'] if firm else ended[1])
        else:
            cur['state'] = 'announced' if not firm else 'open' if cur['opens'] <= today else 'dates_set'
        if not cur['read'] and not cur['reason']:
            cur['reason'] = 'the filing’s figures could not be read, or do not agree with each other' if seen else 'the filing is not read yet'
        if cur['read']:
            cur['reason'] = None
        out.append(cur)
    x = pd.DataFrame(out).reindex(columns=COLUMNS)
    if x.empty:
        return x
    for k in ('announced_on', 'opens', 'closes', 'ended_on', 'last_filed_on', 'filed_on'):
        x[k] = pd.to_datetime(x[k])
    for k in ('price', 'shares', 'pct', 'amount', 'buyers'):
        x[k] = pd.to_numeric(x[k], errors='coerce')
    for k in ('dates_firm', 'conditional', 'approvals', 'read'):
        x[k] = x[k].astype('boolean')
    bought = {(r['price'], r['shares']): r['buyer'] for r in x[x['buyer'].notna()].to_dict('records')}   # the buyer files the same offer under its own name (Tata Steel, APL Apollo's)
    x = x[[not (r['read'] and same_company(bought.get((r['price'], r['shares'])), r['company'])) for r in x.to_dict('records')]]
    still = x['state'].eq('announced')
    x.loc[still & (x['closes'].fillna(x['last_filed_on'] + pd.Timedelta(days=QUIET_MORE)) < today - pd.Timedelta(days=QUIET_DAYS)), 'state'] = 'quiet'
    x = x[~(x['ended_on'] < today - pd.Timedelta(days=GONE_DAYS))]
    return x.sort_values(['last_filed_on', 'symbol'], ascending=[False, True], kind='stable').reset_index(drop=True)
