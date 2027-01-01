"""Rights issues and offers to leave the exchange, as the companies file them, while a holder can still act (2 Jan 2027).

NSE's rights list fills in when the new shares are listed, weeks after the last day to apply, and BSE's own list gives a date with no terms;
NSE's list of delisting offers has none of the companies traded on BSE alone. The company's own papers have everything before the day:
the letter of offer, the committee's terms, a later extension of the last day; for a delisting the letter of offer, the result of the
bidding, and the exit letter, which lets a holder who did nothing still sell for a year.

Pure functions, two kinds ('rights', 'delisting'): `wanted` picks the filings to read, `read` turns one into terms, `build` makes a row an
offer. scripts/holder_offers.py downloads and writes `clean/current/holder_offers.parquet`.

A figure is kept only where the filing agrees with itself: the ratio and the price are the ones it repeats, the days are in the order and
the length the rules ask for (a rights issue is open 7 to 30 days; bidding five working days; the exit window a year).
"""
from __future__ import annotations

import re
from collections import Counter

import pandas as pd

from insiders_clean.coming import CUR, NUM, UNIT, _n, flat
from insiders_clean.securities import display_name
from insiders_clean.takeovers import _dates

VERSION = 2     # 2: a fixed price named after its figure with "i.e." (Tips Films): only filings of a delisting that gave the floor price alone are read again
READ_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'broadcast_at', 'file_url', 'exchange', 'kind', 'stage', 'version', 'status', 'reason', 'price', 'price_is', 'pay_now', 'new', 'held', 'shares', 'amount',
                'record_date', 'opens', 'sell_by', 'closes', 'result']
COLUMNS = ['offer_id', 'kind', 'symbol', 'isin', 'company', 'state', 'announced_on', 'price', 'price_is', 'pay_now', 'new', 'held', 'shares', 'amount', 'record_date', 'last_day_to_buy', 'opens', 'sell_by', 'closes', 'allotted_on',
           'last_filed_on', 'read', 'reason', 'file_url', 'filed_on', 'exchange', 'source']
ABOUT = re.compile(r'rights? issue|issue of .{0,60}\brights\b|rights? basis|rights entitlement|rights equity|delist', re.I)
QUIET_DAYS = 150       # a plan nothing was filed about for this long is left out
CLOSED_DAYS = 90      # a closed rights issue waits this long for its new shares
EXIT_MONTHS = 14       # the exit letter stays good for a year

# ---- which filings ----------------------------------------------------------------------------------------------------------------

DELIST = re.compile(r'delist', re.I)
NOT_RIGHTS = re.compile(r'monitoring agency|deviation|variation|reg(?:ulation|\.)? ?32\b|utili[sz]ation|subsidiar|investment (?:in|through|by|under)|further investment|acqui(?:sition|red)|\bcall (?:money|notice)|first (?:and final )?call|final call|'
                        r'subscri(?:ption|be|bed|bing) (?:to|in|on|of) |for payment of|conversion of partly|partly paid[- ]up .{0,40}(?:into|to) fully|debenture|\bncd|credit rating|trading window|\bESOP|employee stock', re.I)
# another exchange's list that no one trades on, the exchange's own order, or leaving one exchange while the other stays (regulation 6): no one is offered a price
NOT_DELIST = re.compile(r'c[au]l?c?[uta]{2,4}a? stock|\bCSE\b|calcutta|metropolitan|\bMSEI?\b|compulsor|show cause|(?:regulation|reg\.?)s? ?(?:5|6)\b|\b6\(1\)|revocation|suspension|liquidat|resolution plan|NCLT', re.I)
LEFT = re.compile(r'admission to dealing|dealings? in (?:the )?(?:securit|equity|share)|(?:has|have) applied for voluntary delisting|regulation 25\b', re.I)     # the exchange withdraws the share from dealing because the offer went through (Hitech, NSE, 15 Dec 2026)
RIGHTS = [('withdrawn', r'withdraw\w*|cancel\w*|abandon\w*|not (?:to )?proceed'), ('allotted', r'allotment|allotted|allot\b|successful completion|closure of (?:the )?(?:rights )?issue|clos(?:ed|ure) of the .{0,20}rights|post[ -]issue|listing (?:and trading )?approval|trading approval'),
          ('extended', r'exten[dst]\w*|revis\w*|corrigend\w*|addend\w*'), ('draft', r'draft letter of offer|in-? ?princip\w*'), ('letter', r'letter of offer|\bLOF\b'), ('terms', r'record date|issue price|terms of (?:the )?(?:rights )?issue|ratio'),
          ('notice', r'newspaper|advertisement|publication|dispatch|despatch'), ('board', r'.')]
LEAVE = [('withdrawn', r'withdraw\w*'), ('exit', r'exit (?:letter|offer|window|price)'), ('post', r'post[ -]?offer|successful|success of'), ('result', r'17\(3\)|reverse book|discovered|counter offer|offer price|failure'),
         ('change', r'corrigend\w*|addend\w*'), ('letter', r'letter of offer'), ('detailed', r'detailed public|regulation 15\b'), ('initial', r'initial public|regulation 8\b'), ('board', r'.')]
READ = {'rights': ('letter', 'extended', 'terms', 'notice', 'board', 'draft'), 'delisting': ('exit', 'post', 'result', 'letter', 'detailed', 'change', 'initial', 'board')}


def stage_of(head: str, body: str = '') -> tuple[str, str] | None:
    """(kind, stage) of a filing from its heading and the exchange's summary; None when it is about something else."""
    said = f'{head} {body}'
    if DELIST.search(said):
        if NOT_DELIST.search(said):
            return None
        stages = [(k, rx) for k, rx in LEAVE if k != 'board' and not (k == 'withdrawn' and LEFT.search(said))]
        return 'delisting', next((k for where in (head, said) for k, rx in stages if re.search(rx, where, re.I)), 'board')
    if not ABOUT.search(said) or NOT_RIGHTS.search(said):
        return None
    return 'rights', next(k for k, rx in RIGHTS if re.search(rx, said, re.I))


def staged(ann: pd.DataFrame, today) -> pd.DataFrame:
    """The filings, oldest first, each with `kind`, `stage`, its offer and the day the offer ended (new shares allotted, or dropped)."""
    a = ann[(ann['subject'].fillna('').astype(str) + ' ' + ann['text'].fillna('').astype(str)).str.contains(ABOUT)].copy()
    a['broadcast_at'] = pd.to_datetime(a['broadcast_at'], errors='coerce', format='mixed').dt.tz_localize(None)
    got = [stage_of(str(h or ''), str(b or '')) for h, b in zip(a['subject'], a['text'])]
    a['kind'], a['stage'] = [g and g[0] for g in got], [g and g[1] for g in got]
    a = a[a['kind'].notna() & a['broadcast_at'].notna() & (a['broadcast_at'] < pd.Timestamp(today) + pd.Timedelta(days=1))].sort_values('broadcast_at', kind='stable')
    ids, ends = {}, {}
    for (sym, kind), g in a.groupby(['symbol', 'kind'], sort=False):
        cur, end, last = None, None, None
        for i, r in g.iterrows():
            day = r['broadcast_at'].normalize()
            over = r['stage'] in ('allotted', 'withdrawn')
            if cur is None or (end is not None and not over and (day - end).days > 20) or (day - last).days > (400 if kind == 'delisting' else 240):
                if over and cur is None:    # the end of an issue that began before our files do
                    continue
                cur, end = f'{kind}:{sym}:{day:%Y%m%d}', None
            ids[i], last = cur, day
            if over and end is None:
                end = ends[cur] = day
            elif end is not None and kind == 'delisting' and r['stage'] == 'exit':     # an exit letter: whatever was read as the end was not
                end = None
                ends.pop(cur)
    a['offer_id'] = a.index.map(ids)
    a = a[a['offer_id'].notna()].copy()
    a['ended'] = pd.to_datetime(a['offer_id'].map(ends))
    return a


FINISHED_DAYS = 95     # the Offers page lists new shares of the last 90 days


def _listed(isin, day, listed: dict | None) -> bool:
    return any(abs((pd.Timestamp(d) - day).days) <= 40 for d in (listed or {}).get(isin, ()))


def wanted(ann: pd.DataFrame, today, listed: dict | None = None) -> pd.DataFrame:
    """What to read: an offer still on, its newest papers first. A rights issue that has ended is read only where the exchanges' own lists do not have it
    (`listed`: ISIN -> allotment days): NSE's leaves out its small-company market."""
    a, today = staged(ann, today), pd.Timestamp(today).normalize()
    late = a['kind'].eq('rights') & a['stage'].isin(('letter', 'notice', 'terms', 'extended')) & (a['broadcast_at'] < a['ended']) & (a['ended'] > today - pd.Timedelta(days=FINISHED_DAYS))
    late &= ~pd.Series([pd.notna(e) and _listed(i, e, listed) for i, e in zip(a['isin'], a['ended'])], index=a.index, dtype=bool)
    a = a[(a['ended'].isna() | late) & a['file_url'].notna()]
    last = a.groupby('offer_id')['broadcast_at'].transform('max')
    a = a[(a['kind'].eq('delisting') & (last > today - pd.DateOffset(months=EXIT_MONTHS))) | (last > today - pd.Timedelta(days=QUIET_DAYS))]
    a = a[pd.Series([s in READ[k] for k, s in zip(a['kind'], a['stage'])], index=a.index, dtype=bool)]
    a = a.assign(_t=[READ[k].index(s) for k, s in zip(a['kind'], a['stage'])]).sort_values('broadcast_at', ascending=False, kind='stable')
    a['alike'] = a.groupby(['offer_id', 'stage']).cumcount()
    a['_new'] = a.groupby('offer_id')['broadcast_at'].transform('max')
    return a[a['alike'] < [6 if k == 'delisting' else 3 for k in a['kind']]].sort_values(['alike', '_t', '_new'], ascending=[True, True, False], kind='stable').drop(columns=['_t', '_new'])


def enough(reads: list[dict]) -> bool:
    """A rights issue whose price, ratio and days are known; a delisting whose price and days are. Then only newer papers are opened."""
    ok = [r for r in reads if r and r['status'] == 'ok']
    has = lambda k, q=ok: any(_has(r.get(k)) for r in q)  # noqa: E731
    return any(r['stage'] == 'exit' for r in ok) or (has('price') and has('closes') and ok[0]['kind'] == 'delisting') or (bool(ok) and ok[0]['kind'] == 'rights' and all(has(k) for k in ('price', 'new', 'opens', 'closes', 'record_date')))


# ---- one filing -------------------------------------------------------------------------------------------------------------------

def _has(v) -> bool:
    return v is not None and v == v and v is not pd.NaT


SAID = r'(?:\s*\([^)]{0,80}\))?'    # "8 (Eight)"
RATIO = re.compile(rf'(?<![\d,.:])(\d{{1,4}}){SAID}\s*(?:new\s+)?(?:fully|partly)?[\s-]*(?:paid[\s-]*up\s*)?(?:new\s+)?(?:rights?\s+)?(?:equity\s+)?(?:ratio\s+)?(?:shares?|entitlements?)\b[^.;]{{0,90}}?\bfor\s+(?:every|each)\s+(\d{{1,5}})(?![\d,.])', re.I)
RATIO2 = re.compile(r'(?:ratio|entitlement)[^.\d]{0,40}?(\d{1,4})\s*:\s*(\d{1,5})(?![\d:])', re.I)
REVISED = re.compile(r'revised (?:\w+ ){0,3}ratio\W{0,4}(?:(?:of|is|as|to|at)\W{0,3})?$', re.I)
PRICE = re.compile(rf'(?:issue price|at (?:a|the) price|price of the (?:rights )?issue)\s*(?:\([^)]{{0,60}}\)\s*)?(?:per (?:rights )?(?:equity )?share\s*)?(?:of|is|as|at|being|fixed|:|-|=|\s){{0,5}}\s*(?:only\s*)?{CUR}\s*{NUM}', re.I)
SIZE = re.compile(rf'(?:up\s?-?to|issue of|offer of|issuance of|not exceeding)\s*(?:up\s?-?to\s*)?{NUM}{SAID}\s*(?:fully|partly|equity|rights)', re.I)
SUM = re.compile(rf'(?:aggregat\w*|amount|size|not exceeding|up\s?-?to)[^.\d]{{0,60}}?{CUR}\s*{NUM}(?:\s*/?-)?{SAID}\s*(crores?|cr\b|lakhs?|lacs?|million)?', re.I)
NOW = re.compile(rf'{CUR}\s*{NUM}(?:\s*/?-)?[^.;₹]{{0,110}}?\b(?:payable|paid|pay)?\s*on\s+(?:the\s+)?application\b', re.I)
LABEL = {'opens': r'issue\s+open(?:s|ing)?(?:\s+(?:date|on))*|(?:date\s+of\s+)?opening\s+(?:date\s+)?of\s+(?:the\s+)?(?:rights\s+)?issue', 'closes': r'issue\s+clos(?:es|ing|ure)?(?:\s+(?:date|on))*|(?:date\s+of\s+)?clos(?:ing|ure)\s+(?:date\s+)?of\s+(?:the\s+)?(?:rights\s+)?issue',
         'sell_by': r'last\s+date\s+(?:for|of)\s+on[\s-]*market\s+renunciation(?:\s+of\s+rights\s+entitlements?)?', 'record_date': r'record\s+date'}
LABEL = {k: re.compile(v, re.I) for k, v in LABEL.items()}
BID = {'opens': re.compile(r'(?:bid|offer|tender\w*)(?:\s+period)?\s+open(?:s|ing)?(?:\s+(?:date|on))*|date of opening of (?:the )?(?:bid|offer|tender)\w*(?: period)?', re.I),
       'closes': re.compile(r'(?:bid|offer|tender\w*)(?:\s+period)?\s+clos(?:es|ing|ure)?(?:\s+(?:date|on))*|date of clos(?:ing|ure) of (?:the )?(?:bid|offer|tender)\w*(?: period)?', re.I)}
BLANK = re.compile(r'(?:price|ratio)[^.]{0,80}\[\s*[^\w\s\]]{1,2}\s*\]', re.I)     # "issue price of ₹ [●]": a draft's own terms are not set, and the prices it does print are of other issues
CALL = re.compile(r'\bcall (?:money|monies|notice|amount)|\b(?:first|second|third|final|and final)\s+call\b|(?:reminder|demand)[\s-]*(?:cum[\s-]*\w+ )?notice', re.I)
HEADER = re.compile(r'issue\s+opens?(?:\s+on)?.{0,40}?last\s+date.{0,90}?issue\s+closes?(?:\s+on)?\W{0,6}', re.I)
BEFORE = re.compile(r'(?:prior to|before|preceding|after|from)\s+(?:the\s+)?$', re.I)     # "two working days prior to the Issue Closing Date, i.e. January 15": not the closing day


def _votes(t: str, rx, d: list) -> Counter:
    """The days that stand right after a label."""
    got, k = Counter(), 0
    for m in rx.finditer(t):
        if BEFORE.search(t[max(0, m.start() - 30):m.start()]):
            continue
        while k < len(d) and d[k][0] < m.end():
            k += 1
        if k < len(d) and not re.search(r'\d', t[m.end():d[k][0]]) and d[k][0] - m.end() <= 48:
            got[d[k][1]] += 1
    return got


def _top(c: Counter):
    """The value said most often; None when two are said equally often."""
    x = c.most_common(2)
    return None if not x or (len(x) > 1 and x[0][1] == x[1][1]) else x[0][0]


def _rights(t: str, stage: str, total=None) -> dict:
    out, d = {}, _dates(t)
    v = {k: _votes(t, rx, d) for k, rx in LABEL.items()}
    for h in HEADER.finditer(t):        # the newspaper's box: three headings in a row, then the three days
        x = [(a, b) for a, b in d if h.end() <= a <= h.end() + 130][:3]
        if len(x) == 3 and x[0][1] < x[1][1] < x[2][1]:
            for k, (_, day) in zip(('opens', 'sell_by', 'closes'), x):
                v[k][day] += 2
            v['closes'][x[0][1]] -= 1
    if stage == 'extended':             # the old last day and the new one stand side by side: the later is the new one
        for k in ('closes', 'sell_by'):
            out[k] = max((x for x, n in v[k].items() if n > 0), default=None)
        later = [b for m in re.finditer(r'extend\w*', t, re.I) for a, b in d if 0 < a - m.end() < 260]
        if later and re.search(r'clos', t, re.I):
            out['closes'] = max([x for x in (out['closes'], max(later)) if x is not None])
        out['opens'], out['record_date'] = _top(v['opens']), _top(v['record_date'])
    else:
        out.update({k: _top(+c) for k, c in v.items()})
    o, s, e = out.get('opens'), out.get('sell_by'), out.get('closes')
    if o is not None and e is not None and not 5 <= (e - o).days <= 32:
        out['opens'] = out['closes'] = out['sell_by'] = o = s = e = None
    if s is not None and ((e is not None and not 0 < (e - s).days <= 14) or (o is not None and s < o)):
        out['sell_by'] = None
    if out.get('record_date') is not None and o is not None and not 0 <= (o - out['record_date']).days <= 45:
        out['record_date'] = None
    if stage in ('board', 'terms', 'notice', 'extended') and out.get('closes') is None and len(CALL.findall(t)) > 1:
        return {'result': 'call'}       # money still due on an older issue's shares, with a record date of its own: not a new issue
    if BLANK.search(t[:60000]) and stage == 'draft':
        big = {a for m in SUM.finditer(t[:20000]) if _n(m[1]) and 1e6 <= (a := _n(m[1]) * UNIT.get((m[2] or '').lower().rstrip('s'), 1)) <= 1e12}
        return {'amount': max(big, default=None)}
    sizes = Counter(x for m in SIZE.finditer(t) if (x := _n(m[1])) and x >= 10000)
    shares = sizes.most_common(1)[0][0] if sizes else None
    sums = {round(_n(m[1]) * UNIT.get((m[2] or '').lower().rstrip('s'), 1), 2) for m in SUM.finditer(t) if _n(m[1])}
    prices = Counter(x for m in PRICE.finditer(t) if (x := _n(m[1])) and x < 25000)
    fits = [(x, n) for x in prices for n in sizes if any(abs(x * n / a - 1) < .006 for a in sums if a >= 1e5)]
    if fits:
        out['price'], shares = max(fits, key=lambda f: prices[f[0]])
    elif prices and (top := _top(prices)) and (prices[top] > 1 or len(prices) == 1):
        out['price'] = top
    said = [(m.start(1), (int(m[1]), int(m[2]))) for rx in (RATIO, RATIO2) for m in rx.finditer(t) if int(m[1]) and int(m[2])]
    now = [x for a, x in said if REVISED.search(t[max(0, a - 50):a])]      # "Revised ratio: 22 for every 63, in place of 7 for every 20" (ASMS, 28 Dec 2026)
    ratios = Counter(now or [x for _, x in said])
    near = [r for r in ratios if total and shares and abs(shares / (total * r[0] / r[1]) - 1) < .12]
    pick = max(near, key=ratios.get) if near else _top(ratios)
    if pick and not (total and shares and not near and ratios[pick] < 3):    # one ratio that the company's own share count denies is a slip of the pen
        out['new'], out['held'] = pick
    out['shares'] = shares
    if out.get('price'):
        paid = Counter(x for m in NOW.finditer(t) if (x := _n(m[1])) and x <= out['price'] and not (')' in (q := m[0][m.end(1) - m.start():]) and '(' not in q.split(')')[0]))     # "₹11 a share (including a premium of ₹1) is payable on application": the 1 is inside the brackets
        out['pay_now'] = paid.most_common(1)[0][0] if paid and out['price'] not in paid and re.search(r'partly[\s-]*paid', t, re.I) and paid.most_common(1)[0][1] > 1 else None     # the whole price on application: nothing is due later
        out['amount'] = out['price'] * shares if shares else None
    elif stage in ('board', 'draft') and sums:
        out['amount'] = max((a for a in sums if 1e6 <= a <= 1e12), default=None)
    out['price_is'] = 'issue' if out.get('price') else None
    return out


NAMED = [('exit', r'exit price|final (?:exit |offer |delisting )?price|discovered price'), ('counter', r'counter[\s-]*offer price'), ('fixed', r'fixed (?:delisting |exit |offer )?price|fixed price (?:delisting|process)'), ('indicative', r'indicative (?:exit |offer |delisting )?price'), ('floor', r'floor price')]
FIRST = rf'{CUR}\s*{NUM}[^;₹]{{0,110}}?(?:\(\s*|\bi\.?\s?e\.?,?\s*)(?:the\s+|hereinafter[^)]{{0,30}})?[“"‘\']{{0,2}}'     # INR 400/- per Equity Share ("Fixed Delisting Price"), or "... per Equity Share, i.e., the fixed delisting price" (Tips Films, 7 Dec 2026)
AT = rf'[^.₹]{{0,70}}?{CUR}\s*{NUM}'


def _leave(t: str, stage: str) -> dict:
    out, d = {}, _dates(t)
    for i, (pa, a) in enumerate(d[:-1] if stage in ('exit', 'post') else ()):     # a letter also names the twelve months its turnover is counted over. The exit window: one year, both days named together
        pb, b = d[i + 1]
        if pb - pa < 90 and 355 <= (b - a).days <= 370 and re.search(r'(?:\bto|till|until|closes?|up ?to)\W*$|closes?', t[pa:pb], re.I):
            out.update(opens=a, closes=b, window='exit')
            break
    if 'window' not in out:
        v = {k: _top(_votes(t, rx, d)) for k, rx in BID.items()}
        if all(x is not None for x in v.values()) and 3 <= (v['closes'] - v['opens']).days <= 21:
            out.update(v)
    got = {k: Counter(x for way in (rf'(?:{rx}){AT}', rf'{FIRST}(?:{rx})') for m in re.finditer(way, t, re.I) if (x := _n(m[1]))) for k, rx in NAMED}
    order = ('exit', 'counter', 'fixed', 'indicative', 'floor') if stage in ('exit', 'post', 'result') else ('fixed', 'indicative', 'floor')
    k = next((k for k in order if _top(got[k])), None)
    if k:
        out['price'], out['price_is'] = _top(got[k]), k
    if re.search(r'(?:delisting )?offer (?:is|has|shall|stands?|was)\b[^.]{0,80}(?:fail|unsuccessful|rejected|not (?:been )?successful)|failure of (?:the )?(?:delisting )?offer', t, re.I) and stage in ('result', 'post'):
        out['result'] = 'failed'
    elif re.search(r'(?:delisting )?offer (?:is|has been|was|is deemed to be|is thus)\b[^.]{0,60}\bsuccessful', t, re.I) and stage in ('post', 'exit'):     # the exchange's result says "successful if the buyers accept the price"
        out['result'] = 'done'
    return out


def read(texts, kind: str, stage: str, total=None) -> dict:
    """The terms of one filing. `texts`: the same filing in the file's own order and row by row; the first that gives a figure is kept."""
    out = {}
    for t in ([texts] if isinstance(texts, str) else texts):
        for k, v in (_rights(flat(t), stage, total) if kind == 'rights' else _leave(flat(t), stage)).items():
            if not _has(out.get(k)) and _has(v):
                out[k] = v
    o, e = out.get('opens'), out.get('closes')
    if kind == 'rights' and o is not None and e is not None and not 5 <= (e - o).days <= 32:     # one from each reading, and they do not fit
        out['opens'] = out['closes'] = out['sell_by'] = None
    return out


# ---- the table --------------------------------------------------------------------------------------------------------------------

DATES = ('announced_on', 'record_date', 'last_day_to_buy', 'opens', 'sell_by', 'closes', 'allotted_on', 'last_filed_on', 'filed_on')
NUMBERS = ('price', 'pay_now', 'new', 'held', 'shares', 'amount')


def build(ann: pd.DataFrame, reads: pd.DataFrame, today, buy_by=None, past: dict | None = None, listed: dict | None = None) -> pd.DataFrame:
    """A row an offer. `state`, rights: 'planned' (no terms yet), 'terms' (price or ratio known, not open), 'open', 'closed', 'finished' (new shares allotted, not on the exchanges' lists); delisting: 'planned', 'dates_set', 'open', 'closed' (bids in, the buyers' answer not), 'succeeded', 'exit' (delisted or
    about to be, and the buyer still pays the exit price), 'failed', 'dropped'. The newest paper that gives a figure wins.
    `past`: ISIN -> record dates of rights issues on the exchanges' lists: a plan whose record date has gone by is no plan, even where its letter was not among the filings."""
    a, today = staged(ann, today), pd.Timestamp(today).normalize()
    got = {r['event_id']: r for r in reads.to_dict('records')} if reads is not None and len(reads) else {}
    out = []
    for oid, g in a.groupby('offer_id', sort=False):
        g = g.to_dict('records')
        kind, last = g[0]['kind'], g[-1]['broadcast_at'].normalize()
        cur = {'offer_id': oid, 'kind': kind, 'symbol': g[0]['symbol'], 'isin': g[-1]['isin'], 'company': display_name(g[-1]['company']), 'exchange': g[-1]['exchange'], 'announced_on': g[0]['broadcast_at'].normalize(), 'last_filed_on': last, 'read': False,
               'file_url': g[-1]['file_url'], 'filed_on': last, 'source': 'filing'}
        said, seen, why, result, window, calls = {r['stage'] for r in g}, 0, None, None, None, 0
        for r in g:
            rd = got.get(r['event_id'])
            if rd is None:
                continue
            if rd.get('result') == 'call':
                calls += 1
                continue
            seen += 1
            if rd['status'] != 'ok':
                why = why or rd['reason']
                continue
            day = r['broadcast_at'].normalize()
            if kind == 'rights':
                if _has(cur.get('closes')) and day > pd.Timestamp(cur['closes']) + pd.Timedelta(days=3):     # what comes after is about the money still due on those shares, or the next plan
                    continue
                rd = {k: None if k in ('sell_by', 'closes') and _has(v) and pd.Timestamp(v) <= day else v for k, v in rd.items()}     # the day it was signed is not a last day
            if r['stage'] in ('terms', 'notice', 'board', 'draft') and cur.get('_letter'):      # the letter's own figures stand; a later short note adds only what it left out
                keep = {k for k in READ_COLUMNS if _has(cur.get(k))}
            else:
                keep = set()
            for k in ('price', 'price_is', 'pay_now', 'new', 'held', 'shares', 'amount', 'record_date', 'opens', 'sell_by', 'closes'):
                if _has(rd.get(k)) and k not in keep:
                    cur[k] = rd[k]
            if _has(rd.get('price')) or _has(rd.get('closes')):
                cur.update(read=True, file_url=r['file_url'], filed_on=day)
            cur['_letter'] = cur.get('_letter') or (r['stage'] == 'letter' and _has(rd.get('price')))
            result = rd.get('result') if _has(rd.get('result')) else result
            window = 'exit' if r['stage'] == 'exit' and _has(rd.get('closes')) else window
        o, e = cur.get('opens'), cur.get('closes')
        gone = 'withdrawn' in said and g[-1]['ended'] == g[-1]['ended']
        if kind == 'rights':
            end = g[-1]['ended']
            if gone or (end == end and (not _has(cur.get('price')) or end < today - pd.Timedelta(days=FINISHED_DAYS) or _listed(cur['isin'], end, listed))):
                continue                                   # dropped, or allotted and on the exchanges' own lists
            if end == end:
                out.append({**cur, 'state': 'finished', 'allotted_on': end, 'reason': None})
                continue
            if _has(e) and pd.Timestamp(e) < today - pd.Timedelta(days=CLOSED_DAYS):
                continue
            if _has(e) and pd.Timestamp(e) < today:
                cur['state'] = 'closed'
            elif _has(o) and pd.Timestamp(o) <= today and _has(e):
                cur['state'] = 'open'
            else:
                cur['state'] = 'terms' if _has(cur.get('price')) or _has(cur.get('record_date')) else 'planned'
            rec = cur.get('record_date')
            if calls and not cur['read'] and not _has(cur.get('amount')):
                continue                                   # only calls on an older issue's shares
            if not _has(e) and ((_has(rec) and pd.Timestamp(rec) < today - pd.Timedelta(days=75)) or (_has(o) and pd.Timestamp(o) < today - pd.Timedelta(days=35))):
                continue                                   # open for 30 days at most: over, its last papers not among ours
            if cur['state'] != 'closed' and not _has(rec) and any(cur['announced_on'] <= x < today for x in (past or {}).get(cur['isin'], ())):
                continue
            if _has(cur.get('record_date')) and buy_by:
                cur['last_day_to_buy'] = buy_by(cur['record_date'])
            if cur['state'] in ('planned', 'terms') and last < today - pd.Timedelta(days=QUIET_DAYS):
                continue
        else:
            if gone:
                continue
            if window == 'exit':
                cur['state'] = 'exit'
                if _has(e) and pd.Timestamp(e) < today:
                    continue
            elif result == 'failed':
                cur['state'] = 'failed'
            elif result == 'done':
                cur['state'] = 'succeeded'
            elif _has(e) and pd.Timestamp(e) < today:
                cur['state'] = 'closed'
            elif _has(o):
                cur['state'] = 'open' if pd.Timestamp(o) <= today else 'dates_set'
            else:
                cur['state'] = 'planned'
            if cur['state'] in ('failed', 'planned', 'closed', 'succeeded') and last < today - pd.Timedelta(days=QUIET_DAYS):
                continue
        cur['reason'] = None if cur['read'] else why or ('the filings give no terms yet' if seen else 'the filing is not read yet')
        out.append(cur)
    return shaped(pd.DataFrame(out))


def shaped(x: pd.DataFrame) -> pd.DataFrame:
    x = x.reindex(columns=COLUMNS)
    for k in DATES:
        x[k] = pd.to_datetime(x[k], errors='coerce')
    for k in NUMBERS:
        x[k] = pd.to_numeric(x[k], errors='coerce')
    x['read'] = x['read'].astype('boolean')
    return x.sort_values(['last_filed_on', 'symbol'], ascending=[False, True], kind='stable').reset_index(drop=True) if len(x) else x


def finished(terms: pd.DataFrame | None, securities: pd.DataFrame, nse: pd.DataFrame | None, today, days: int = 400) -> pd.DataFrame:
    """Finished rights issues NSE's list does not have, from the listing papers BSE keeps as data (collectors/bse/rights.py)."""
    if terms is None or terms.empty:
        return shaped(pd.DataFrame())
    s = securities.dropna(subset=['isin', 'bse_code'])
    code = s['bse_code'].astype('string').str.replace(r'\.0$', '', regex=True)
    ids = {c: (i, y if isinstance(y, str) else c, n) for c, i, y, n in zip(code, s['isin'], s['nse_symbol'], s['name'])}
    have = {}
    if nse is not None and len(nse) and {'isin', 'allotment_date'} <= set(nse):
        for i, d in zip(nse['isin'], pd.to_datetime(nse['allotment_date'], errors='coerce')):
            have.setdefault(i, []).append(d)
    out = []
    for r in terms.to_dict('records'):
        who, day = ids.get(re.sub(r'\.0$', '', str(r.get('bse_code')))), pd.to_datetime(r.get('allotted_on'), errors='coerce', dayfirst=not re.match(r'\d{4}', str(r.get('allotted_on'))))
        if who is None or pd.isna(day) or day < pd.Timestamp(today) - pd.Timedelta(days=days) or not r.get('ratio') or not _has(r.get('issue_price')):
            continue
        if any(pd.notna(d) and abs((d - day).days) <= 30 for d in have.get(who[0], [])):
            continue
        new, held = map(int, str(r['ratio']).split(':'))
        n = pd.to_numeric(r.get('shares_allotted'), errors='coerce')
        out.append({'offer_id': f'rights:{who[1]}:done:{day:%Y%m%d}', 'kind': 'rights', 'symbol': who[1], 'isin': who[0], 'company': display_name(who[2]), 'state': 'finished', 'price': r['issue_price'], 'price_is': 'issue', 'new': new, 'held': held, 'shares': n,
                    'amount': n * r['issue_price'] if pd.notna(n) else None, 'record_date': r.get('record_date'), 'allotted_on': day, 'last_filed_on': day, 'read': True, 'file_url': r.get('url'), 'filed_on': day, 'exchange': 'bse', 'source': 'list'})
    return shaped(pd.DataFrame(out)).drop_duplicates('offer_id')
