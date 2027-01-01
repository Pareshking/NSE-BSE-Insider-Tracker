"""The depositories' own record of trades by promoters and by holders of 5% and more -> clean tables. No I/O.

SEBI has NSDL and CDSL report these trades to the exchanges themselves ("system driven disclosures"), a day or two after
the trade, from the shares that actually moved between accounts. BSE serves them as data for every listed company
(collectors/bse/depository.py). BSE's typed list of Reg 29 filings, read until 27 Dec 2026, is keyed in by hand three to
five weeks late and is far from complete: of 508 threshold crossings the depositories flagged in 5 Oct - 20 Nov 2026 it
held 56, and for December it held 9 rows while companies had announced about 60 filings a day.

`clean` gives every trade once, with identity, side and route in words. `as_sast` gives the trades the depositories
flagged as a Reg 29(1) or 29(2) disclosure, in the SAST table's columns, less those a filing we hold already covers
(`covered`), so one move is never counted twice.

Two kinds of flagged trade change nobody's stake (28 Dec 2026). Shares that leave an account and come back within BACK days
(`there_and_back`: 43.46% of Akzo Nobel India out and in three times in a week, a settlement account at work) are left out of
the SAST rows and counted. A promoter's shares that go to another promoter of the same company (`within_group`: five holders
of Network18 sold 51% on the day a sixth bought it) stay, with the mode the pages already read as a transfer, not a trade.
Every one of these trades stays in the trades table.
"""
from __future__ import annotations

import hashlib
import io
import re

import pandas as pd

from .entities import entity_display, entity_key
from .securities import SecurityMaster

COLUMNS = ['event_id', 'isin', 'isin_filed', 'symbol', 'nse_symbol', 'bse_code', 'company', 'holder_name', 'holder_id', 'is_promoter',
           'trade_date', 'made_public', 'side', 'route', 'type_filed', 'shares', 'pct_of_company', 'shares_before', 'pct_before',
           'shares_after', 'pct_after', 'group_shares_after', 'group_pct_after', 'regulation']
SAME = ['isin_filed', 'holder_id', 'trade_date', 'type_filed', 'shares', 'shares_after']
NEAR = pd.Timedelta(days=15)      # a filing by the same holder this close to the trade is about the same move
SAME_SIZE = pd.Timedelta(days=10)
BACK, GROUP_DAYS = pd.Timedelta(days=15), pd.Timedelta(days=7)
SINCE_LAST = pd.Timedelta(days=120)   # trades added up into one disclosure go back at most this far
# accounts no investor stands behind: the government's fund for unclaimed shares, a company's suspense or escrow account, a clearing pool
NOT_AN_INVESTOR = re.compile(r'investor education|\biepf\b|suspense|escrow|unclaimed|clearing (?:corp|member)|pool a/?c|pool account', re.I)
LISTING_WORDS = re.compile(r'\s+(?:EQ|NEW FV|EQUITY SHARES?|SHARES OF)\b.*$', re.I)   # "MIC ELECTRONICS LIMITED EQ NEW FV RS. 2/-"
# route -> the words of the type field. The first that matches wins.
ROUTES = (('pledge', r'pledg|encumb|invocation'), ('iepf', r'iepf'), ('market', r'- *market'), ('off_market', r'off ?market'),
          ('warrants', r'warrant'), ('preferential', r'pref(?:erential)? allot'), ('rights', r'rights'), ('qip', r'\bqip\b'),
          ('merger', r'merger|scheme|amalgam|demerger'), ('esop', r'\besop'), ('conversion', r'conv'),
          ('buyback', r'buy ?back'), ('capital_reduction', r'capital redu'), ('corporate_action', r'corporate action'))
MODE = {'market': 'Market', 'off_market': 'Off Market', 'pledge': 'Encumbrance', 'warrants': 'Conversion of warrants', 'preferential': 'Preferential allotment',
        'rights': 'Rights issue', 'qip': 'QIP', 'merger': 'Merger or scheme', 'esop': 'ESOP', 'conversion': 'Conversion',
        'buyback': 'Buyback', 'capital_reduction': 'Capital reduction', 'corporate_action': 'Corporate action', 'iepf': 'Transfer to IEPF'}


def _squash(v) -> str:
    return re.sub(r'\s+', ' ', str(v or '')).strip(' .')


def _route(text: str) -> str:
    return next((r for r, p in ROUTES if re.search(p, text, re.I)), 'other')


def _side(text: str, before, after) -> str | None:
    if pd.notna(before) and pd.notna(after) and before != after:
        return 'BUY' if after > before else 'SELL'
    return 'BUY' if re.match(r'acq', text, re.I) else 'SELL' if re.match(r'(?:sale|dispos)', text, re.I) else None


def event_ids(t: pd.DataFrame) -> list[str]:
    """A trade's id, from the trade itself (SAME). BSE's own number (RTAReg29Id) is given out afresh when it rebuilds its list:
    on 28 Dec 2026 the numbers of 4,700 older trades came back on other trades and took their place in the archive."""
    day = pd.to_datetime(t['trade_date'], errors='coerce').dt.strftime('%Y-%m-%d').fillna('')
    num = lambda c: pd.to_numeric(t[c], errors='coerce').map(lambda v: '' if pd.isna(v) else f'{v:.3f}')   # noqa: E731
    text = lambda c: t[c].map(lambda v: '' if v is None or v != v else str(v))   # noqa: E731
    parts = zip(text('isin_filed'), text('holder_id'), day, text('type_filed'), num('shares'), num('shares_after'))
    return ['bse:sdd:' + hashlib.sha256('|'.join(p).encode()).hexdigest()[:20] for p in parts]


def once(t: pd.DataFrame) -> pd.DataFrame:
    """Every trade once: the row sent last, with the first day it was made public; a promoter's if either of BSE's lists says so."""
    t = t.reset_index(drop=True)
    g = t.groupby('event_id')
    return t.assign(made_public=g['made_public'].transform('min'), is_promoter=g['is_promoter'].transform('max').astype(bool)).drop_duplicates('event_id', keep='last').reset_index(drop=True)


def parse(rows: list[dict]) -> pd.DataFrame:
    """BSE's rows (sddsastPM) as sent, in COLUMNS (identity still empty)."""
    if not rows:
        return pd.DataFrame(columns=COLUMNS)
    r = pd.DataFrame(rows)
    text = lambda c: r[c].map({v: _squash(v) for v in r[c].unique()}) if c in r else pd.Series('', index=r.index)   # noqa: E731
    n = lambda c: pd.to_numeric(r[c].astype('string').str.replace(',', '').str.strip(), errors='coerce').astype('float64') if c in r else float('nan')   # noqa: E731
    who, kind = text('PromName'), text('TransType')
    reg = text('reg29_1_2').str.extract(r'29\((\d)\)')[0]
    df = pd.DataFrame({
        'isin_filed': text('ProISIN').str.upper().replace('', None),
        'company': text('ComName').str.replace(LISTING_WORDS, '', regex=True).replace('', None), 'holder_name': who.map({v: entity_display(v) for v in who.unique()}),
        'holder_id': who.map({v: entity_key(v) for v in who.unique()}), 'is_promoter': text('Promoter_NonPromoter').str.lower().eq('promoter'),
        'trade_date': pd.to_datetime(r['DATETrans'], errors='coerce'),
        'made_public': pd.to_datetime(r['CreatedDate'], format='%m/%d/%Y %I:%M:%S %p', errors='coerce'),
        'route': kind.map({v: _route(v) for v in kind.unique()}), 'type_filed': kind.replace('', None), 'shares': n('QTYTrans'),
        'pct_of_company': n('PerQTY'), 'shares_before': n('PreHold'), 'pct_before': n('PerPreHold'), 'shares_after': n('PostHold'),
        'pct_after': n('PerPostHold'), 'group_shares_after': n('share_holdings'), 'group_pct_after': n('percent_holdings'),
        'regulation': ('Reg29(' + reg + ')').where(reg.notna(), None)})
    df['side'] = [_side(k, b, a) for k, b, a in zip(kind, df['shares_before'], df['shares_after'])]
    for c in ('group_shares_after', 'group_pct_after'):
        df[c] = df[c].where(df[c] > 0)
    return df.assign(event_id=event_ids(df)).reindex(columns=COLUMNS).reset_index(drop=True)


def clean(arch: pd.DataFrame | None, master: SecurityMaster, since: pd.Timestamp) -> tuple[pd.DataFrame, dict]:
    """(every trade once, with identity; counts by reason left out)."""
    if arch is None or arch.empty:
        return pd.DataFrame(columns=COLUMNS), {'rows': 0}
    df = arch[pd.to_datetime(arch['trade_date'], errors='coerce') >= since].copy()
    n = {'archive_rows': len(arch), 'before_window': len(arch) - len(df)}
    bad = ~(df['shares'] > 0) | df['side'].isna()
    n['no_shares_or_side'] = int(bad.sum())
    df = df[~bad].sort_values(['trade_date', 'event_id'])
    again = df.duplicated(SAME)       # sent twice under two ids, or in both of BSE's lists
    n['sent_twice'] = int(again.sum())
    df = df[~again]
    # the ISIN of the day; a split or a merger gives the company a new one, with the same issuer code (characters 4-7)
    known, by_issuer = master.records, {}
    for i in known:
        by_issuer.setdefault(str(i)[:7], []).append(i)
    listed = lambda x: (known[x] or {}).get('nse_symbol') or (known[x] or {}).get('bse_code')   # noqa: E731
    ordinary = {}     # issuer code -> its ordinary shares: a partly paid line (IN9...: Airtel, Adani Enterprises, Ola) is the same company's
    for i in known:
        if str(i).startswith('INE') and str(i)[7:9] == '01' and listed(i):
            ordinary.setdefault(str(i)[3:7], []).append(i)
    def current(i):   # noqa: E306
        if str(i).startswith('IN9') and len(ordinary.get(str(i)[3:7], [])) == 1:
            return ordinary[str(i)[3:7]][0]
        if i in known and ((known[i] or {}).get('nse_symbol') or (known[i] or {}).get('bse_code')):
            return master.now(i)
        others = [x for x in by_issuer.get(str(i)[:7], []) if str(x)[7:9] == '01' and ((known[x] or {}).get('nse_symbol') or (known[x] or {}).get('bse_code'))]
        return others[0] if len(others) == 1 else i if i in known else None
    to = {i: current(i) for i in df['isin_filed'].dropna().unique()}
    df['isin'] = df['isin_filed'].map(to)
    rec = {i: master.record(i) or {} for i in df['isin'].dropna().unique()}
    for c in ('nse_symbol', 'bse_code'):
        df[c] = df['isin'].map(lambda i: (rec.get(i) or {}).get(c))   # noqa: B023
    df['symbol'] = df['nse_symbol'].where(df['nse_symbol'].notna(), df['bse_code'])
    df['company'] = [(rec.get(i) or {}).get('display_name') or c for i, c in zip(df['isin'], df['company'])]
    n.update(rows=len(df), no_company_matched=int(df['isin'].isna().sum()), companies=int(df['isin'].nunique()),
             routes={str(k): int(v) for k, v in df['route'].value_counts().items()},
             flagged_reg29=int(df['regulation'].notna().sum()), last_trade=str(df['trade_date'].max())[:10])
    return df[COLUMNS].reset_index(drop=True), n


def there_and_back(t: pd.DataFrame) -> pd.Series:
    """True for both trades of a pair by one holder in one company: the same shares out and in (or in and out) within BACK days,
    the holding after the second equal to the holding before the first. Each trade is in one pair at most."""
    out = pd.Series(False, index=t.index)
    x = t[t['shares_before'].notna() & t['shares_after'].notna()].sort_values(['trade_date', 'event_id'])
    x = x[x.duplicated(['isin_filed', 'holder_id', 'shares'], keep=False)]
    for _, g in x.groupby(['isin_filed', 'holder_id', 'shares'], sort=False):
        if g['side'].nunique() < 2:
            continue
        open_ = []
        for i, side, day, before, after in zip(g.index, g['side'], g['trade_date'], g['shares_before'], g['shares_after']):
            k = next((n for n, o in enumerate(open_) if o[1] != side and day - o[2] <= BACK and o[3] == after), None)
            if k is None:
                open_.append((i, side, day, before))
            else:
                out[i] = out[open_.pop(k)[0]] = True
    return out


def within_group(t: pd.DataFrame) -> pd.Series:
    """True for a promoter's trade answered by other promoters of the same company: the same number of shares the other way
    within GROUP_DAYS, or all the promoters' buying of the day within 1% of all their selling."""
    out = pd.Series(False, index=t.index)
    p = t[t['is_promoter'].astype(bool) & t['route'].isin(['market', 'off_market']) & t['isin_filed'].notna()]
    for _, g in p.groupby('isin_filed', sort=False):
        if g['side'].nunique() < 2 or g['holder_id'].nunique() < 2:
            continue
        s, b = g[g['side'].eq('SELL')], g[g['side'].eq('BUY')]
        free = set(b.index)
        for i, day, who, q in zip(s.index, s['trade_date'], s['holder_id'], s['shares']):
            near = b[b.index.isin(free) & b['shares'].eq(q) & b['holder_id'].ne(who) & ((b['trade_date'] - day).abs() <= GROUP_DAYS)]
            if len(near):
                k = (near['trade_date'] - day).abs().idxmin()
                free.discard(k)
                out[i] = out[k] = True
        for _, d in g.groupby('trade_date'):
            sold, bought = d.loc[d['side'].eq('SELL'), 'shares'].sum(), d.loc[d['side'].eq('BUY'), 'shares'].sum()
            if min(sold, bought) > 0 and abs(sold - bought) <= .01 * max(sold, bought) and d['holder_id'].nunique() > 1:
                out[d.index] = True
    return out


def disclosures(trades: pd.DataFrame) -> pd.DataFrame:
    """One row for each trade flagged Reg 29(1) or 29(2), with the shares the holder moved since its last flagged trade (at
    most SINCE_LAST back) added in: the flag falls on the day the 5% or the further 2% was reached, and that day's own trade
    can be tiny (Bandhan Small Cap in Sobha, 27 Oct 2026: 30,000 shares, 0.03%, on the way to 9.01%)."""
    t = trades.sort_values(['isin_filed', 'holder_id', 'trade_date', 'event_id'])
    sign = t['side'].map({'BUY': 1, 'SELL': -1}).fillna(0)
    t = t.assign(_net=t['shares'] * sign, _pct=t['pct_of_company'].fillna(0) * sign, _flag=t['regulation'].notna())
    rows = []
    flagged = t.loc[t['_flag'], ['isin_filed', 'holder_id']].drop_duplicates()
    for _, g in t.merge(flagged, on=['isin_filed', 'holder_id']).groupby(['isin_filed', 'holder_id'], sort=False):
        start = 0
        for k, f in enumerate(g['_flag'].tolist()):
            if not f:
                continue
            x = g.iloc[k]
            run = g.iloc[start:k + 1]
            run = run[(run['trade_date'] >= x['trade_date'] - SINCE_LAST) & run['route'].eq(x['route'])]
            net, pct = run['_net'].sum(), run['_pct'].sum()
            one = net * x['_net'] <= 0          # bought and sold in between and ended the other way: the day's own trade
            rows.append({**x.to_dict(), 'moved': x['_net'] if one else net, 'moved_pct': x['_pct'] if one else pct,
                         'first_day': x['trade_date'] if one else run['trade_date'].min(), 'trades': 1 if one else len(run)})
            start = k + 1
    return pd.DataFrame(rows).drop(columns=['_net', '_pct', '_flag'], errors='ignore')


def _filings(*tables) -> pd.DataFrame:
    out = []
    for f in tables:
        if f is None or f.empty or not {'isin', 'action_type', 'trade_date_to'} <= set(f.columns):
            continue
        buy = f['action_type'].astype(str).str.lower().str.startswith('acq')
        num = lambda c: pd.to_numeric(f[c], errors='coerce') if c in f else pd.Series(float('nan'), index=f.index)   # noqa: B023, E731
        out.append(pd.DataFrame({'issuer': f['isin'].astype(str).str[:7], 'side': buy.map({True: 'BUY', False: 'SELL'}),
                                 'day': pd.to_datetime(f['trade_date_to'], errors='coerce', format='mixed').dt.normalize(),
                                 'shares': num('shares_acquired').where(buy, num('shares_sold')), 'after': num('post_stake_pct'),
                                 'who': f['acquirer_id'].astype(str)}))
    return pd.concat(out, ignore_index=True).dropna(subset=['day']) if out else pd.DataFrame(columns=['issuer', 'side', 'day', 'shares', 'after', 'who'])


def covered(d: pd.DataFrame, *filings) -> pd.Series:
    """True where a filing we hold is about the same move: same company and side, and (a) the same holder within NEAR, or
    (b) the same shares (within 1%), or the same stake after (0.02 points), within SAME_SIZE. Names differ between a filing
    and an account ("X & PACs"), so two shared words of a name are enough, unless the filing names clearly fewer shares than the move (audit, 1 Jan 2027: an owner's
    sale of 9.3% of Vishal Mega Mart, and of 4% of IRFC, was taken as filed because of another filing by a like name two weeks away)."""
    f = _filings(*filings)
    out = pd.Series(False, index=d.index)
    if f.empty or d.empty:
        return out
    groups = {k: g for k, g in f.groupby(['issuer', 'side'])}
    words = lambda s: {w for w in str(s).split('-') if len(w) > 2 and w not in ('ltd', 'limited', 'private', 'pvt', 'fund', 'and')}   # noqa: E731
    for i, r in d.iterrows():
        g = groups.get((str(r['isin'])[:7], r['side']))
        if g is None:
            continue
        gap = (g['day'] - r['trade_date']).abs()
        g = g[gap <= NEAR]
        if g.empty:
            continue
        mine = words(r['holder_id'])
        name = [len(mine & words(w)) >= min(2, len(mine) or 9) for w in g['who']]
        close = (g['day'] - r['trade_date']).abs() <= SAME_SIZE
        near = lambda a: (g['shares'] - a).abs() <= max(1, abs(a) * .01)   # noqa: B023, E731
        size = near(r['shares']) | near(abs(r['moved'])) | (g['after'] - r['pct_after']).abs().le(.02)
        least = .75 * min(x for x in (abs(r['shares']), abs(r['moved'])) if x == x) if r['shares'] == r['shares'] or r['moved'] == r['moved'] else 0
        enough = ~(g['shares'] < least) | (g['after'] - r['pct_after']).abs().le(.3)
        out[i] = bool(((pd.Series(name, index=g.index) & enough) | (close & size)).any())
    return out


def as_sast(trades: pd.DataFrame, columns: list[str], *filings) -> tuple[pd.DataFrame, dict]:
    """(flagged trades no filing covers, in the SAST columns; counts)."""
    if trades is None or trades.empty:
        return pd.DataFrame(columns=columns), {'flagged': 0}
    trades = trades[trades['isin'].notna()]
    n = {'flagged': int(trades['regulation'].notna().sum())}
    back = there_and_back(trades)
    n['there_and_back'] = int((back & trades['regulation'].notna()).sum())
    trades = trades[~back]
    trades = trades.assign(in_group=within_group(trades))
    d = disclosures(trades)
    if d.empty:
        return pd.DataFrame(columns=columns), n
    gov = d['holder_name'].astype(str).str.contains(NOT_AN_INVESTOR) | d['route'].eq('iepf')
    n['not_an_investor'] = int(gov.sum())
    d = d[~gov].reset_index(drop=True)
    held = covered(d, *filings)
    n['a_filing_covers'] = int(held.sum())
    d = d[~held].reset_index(drop=True)
    n['added'], n['within_the_group'] = len(d), int(d['in_group'].sum())
    buy = d['side'].eq('BUY')
    moved = d['moved'].abs()
    # the % from the shares and the stake after (or before): the filed % of a day's trade is cut to two decimals, so many small days add up to nothing
    per = (d['pct_after'] / d['shares_after'].where(d['shares_after'] > 0)).where(d['pct_after'] >= 1)
    per = per.fillna((d['pct_before'] / d['shares_before'].where(d['shares_before'] > 0)).where(d['pct_before'] >= 1))
    pct = (moved * per).fillna(d['moved_pct'].abs()).round(4)
    out = pd.DataFrame({
        'event_id': d['event_id'], 'symbol': d['symbol'], 'company': d['company'], 'target_company': d['company'], 'transaction_date': d['trade_date'],
        'shares_traded': d['moved'], 'percent_equity_traded': pct.where(buy, -pct), 'acquirer_name': d['holder_name'], 'acquirer_id': d['holder_id'],
        'is_promoter': d['is_promoter'].astype(bool), 'regulation': d['regulation'], 'action_type': buy.map({True: 'Acquisition', False: 'Sale'}),
        'mode': d['route'].map(MODE).fillna('Others').mask(d['in_group'].astype(bool), 'Inter-se transfer'), 'is_market': d['route'].eq('market') & ~d['in_group'].astype(bool), 'trade_date_from': d['first_day'],
        'trade_date_to': d['trade_date'], 'shares_acquired': moved.where(buy), 'shares_sold': moved.where(~buy), 'shares_after': d['shares_after'],
        'pct_acquired': pct.where(buy), 'pct_sold': pct.where(~buy), 'post_stake_pct': d['pct_after'],
        'broadcast_ts': d['made_public'].map(lambda x: x.isoformat() if pd.notna(x) else None), 'broadcast_date': d['made_public'].dt.normalize(),
        'exchange': 'BSE', 'bse_code': d['bse_code'], 'isin': d['isin'], 'nse_symbol': d['nse_symbol'], 'company_display': d['company'],
        'unmatched_security': False, 'source': 'depository'})
    return out, n


DAYS = ('transaction_date', 'trade_date_from', 'trade_date_to', 'trade_date_filed', 'broadcast_date')


def join(filings: pd.DataFrame, more: pd.DataFrame) -> pd.DataFrame:
    """The filings with the depository's rows under them, each day written the way the filings' own column writes it (text, a date
    or a timestamp): one column of two kinds cannot be saved, and that stopped the whole BSE step on 27 Dec 2026."""
    more = more.copy()
    for c in DAYS:
        if c not in more:
            continue
        have = filings[c].dropna() if c in filings else pd.Series(dtype=object)
        day = pd.to_datetime(more[c], errors='coerce')
        one = have.iloc[0] if len(have) else ''
        if isinstance(one, str):
            more[c] = day.dt.strftime('%Y-%m-%d').where(day.notna(), None)
        elif not isinstance(one, pd.Timestamp):
            more[c] = day.dt.date.where(day.notna(), None)
        else:
            more[c] = day
    out = pd.concat([filings.assign(source='filing'), more], ignore_index=True)
    out.to_parquet(io.BytesIO(), index=False)     # refused here, where the caller keeps the filings, not at the save
    return out
