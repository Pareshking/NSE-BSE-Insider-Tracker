"""Every trade and pledge read from a filing, set beside the exchanges' own data (owner, 1 Jan 2027: "Yes", nightly).

Two readers can agree and both be wrong, and a right reading can be lost later (RPEL: three owners' sales of 1,45,350 shares kept as one), so
agreement between readers is not the proof. The data is: the insider list, the takeover lists, the depositories' reports, BSE's pledge page.

For each row read: `result`
  same      the data has it: the company, the side and the shares (or the lots that make them up), within four days;
  differs   the data has it otherwise; `what` says how: shares, side, day, market, owner, or `lost` (the data lists more such trades than we kept);
  waiting   the data has nothing on it yet, or only a part of it (`what` 'part').
Where the shares or the side differ the data wins: the row is held back (`held_back_reason` 'exchange_differs'; `hold`)."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from itertools import combinations

import numpy as np
import pandas as pd

COLUMNS = ['event_id', 'isin', 'symbol', 'company', 'kind', 'side', 'shares', 'day', 'filed', 'result', 'what', 'source', 'data_shares', 'data_side', 'data_day', 'data_market', 'from_scan']
NEAR = pd.Timedelta(days=4)
WRONG = ('shares', 'side')   # a figure the data contradicts: the row is held back
OWNER = ('promoter', 'promoter_group')
DEPOSITORY = 'depositories'


def _name(x) -> str:
    return ' '.join(re.sub(r'\b(?:mr|mrs|ms|dr|shri|smt|limited|ltd|private|pvt|llp|and others)\b|[^a-z ]', ' ', str(x).lower()).split()) if isinstance(x, str) and 'named in the filing' not in x else ''


def alike(a: str, b: str) -> bool:
    """One holder by both names (already bare); a name that is not known is like none."""
    return bool(a and b) and (set(a.split()) <= set(b.split()) or set(b.split()) <= set(a.split()) or SequenceMatcher(None, a, b).ratio() >= .85)


def one_digit(a: float, b: float) -> bool:
    """One figure is the other with a digit changed, lost or added: a misprint. Round numbers are alike by nature and say nothing."""
    x, y = str(int(a)), str(int(b))
    if min(len(x), len(y)) < 5 or x.endswith('00') or y.endswith('00'):
        return False
    if len(x) == len(y):
        return sum(p != q for p, q in zip(x, y)) == 1
    lo, hi = sorted((x, y), key=len)
    return len(hi) - len(lo) == 1 and any(hi[:i] + hi[i + 1:] == lo for i in range(len(hi)))


def _day(s) -> pd.Series:
    return pd.to_datetime(s, errors='coerce', format='mixed').dt.tz_localize(None).dt.normalize()


def _rows(t, source: str, shares: str, to: str, side: str, name: str, frm: str | None = None, market: str | None = None, owner=None, after: str = 'shares_after') -> pd.DataFrame:
    if t is None or t.empty or not {shares, to, side, 'isin'} <= set(t.columns):
        return pd.DataFrame()
    last = _day(t[to])
    first = _day(t[frm]).fillna(last) if frm and frm in t else last
    kind = t[side].astype(str).str.upper().str[:3].map({'ACQ': 'BUY', 'BUY': 'BUY', 'SAL': 'SELL', 'SEL': 'SELL', 'DIS': 'SELL', 'CRE': 'CRE', 'REL': 'REL', 'INV': 'INV'})
    return pd.DataFrame({'i': t['isin'].astype(str).str[:9], 'q': pd.to_numeric(t[shares], errors='coerce').abs(),   # a takeover list writes a sale with a minus
                          'a': first, 'b': last, 'side': kind, 'who': t[name].map(_name) if name in t else '',
                         'after': pd.to_numeric(t[after], errors='coerce') if after in t else float('nan'),
                         'market': t[market].astype('boolean') if market and market in t else pd.array([pd.NA] * len(t), 'boolean'), 'owner': owner(t) if owner else pd.array([pd.NA] * len(t), 'boolean'),
                         'source': source}).dropna(subset=['q', 'b', 'side'])


def data(insider=None, sast=None, bse_sast=None, depository=None, pledges=(), since=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(trades, pledge events) of the exchanges and depositories in one shape. Filings each list copies from another are left out."""
    if insider is not None and 'is_primary' in insider:
        insider = insider[insider['is_primary'].astype('boolean').fillna(True)]
    if bse_sast is not None and 'source' in bse_sast:
        bse_sast = bse_sast[bse_sast['source'].ne('depository')]
    parts = [_rows(insider, 'insider list', 'quantity', 'trade_date_to', 'side', 'person_name', 'trade_date_from', 'is_market', lambda t: t['person_role'].isin(OWNER).astype('boolean') if 'person_role' in t else pd.array([pd.NA] * len(t), 'boolean'), 'holding_after'),
             *(_rows(t, 'takeover list', 'shares_traded', 'trade_date_to', 'action_type', 'acquirer_name', 'trade_date_from') for t in (sast, bse_sast)),
             _rows(depository, DEPOSITORY, 'shares', 'trade_date', 'side', 'holder_name')]
    out = []
    for p in (parts, [_rows(t, 'pledge list', 'shares', 'event_from', 'event_type', 'promoter_name', 'event_from', after='post_event_holding') for t in pledges]):
        p = [x for x in p if len(x)]
        x = pd.concat(p, ignore_index=True) if p else pd.DataFrame(columns=['i', 'q', 'a', 'b', 'side', 'who', 'after', 'market', 'owner', 'source'])
        out.append(x[x['b'].ge(pd.Timestamp(since) - NEAR)] if since is not None and len(x) else x)
    return out[0], out[1]


def _makes_up(lots: list, q: float) -> bool:
    """Whether some of these lots come to q: one filing can hold several people's trades, listed one by one (Aarnav, 22 Dec 2026)."""
    return len(lots) > 1 and (abs(sum(lots) - q) < 1 or (len(lots) <= 10 and any(abs(sum(c) - q) < 1 for k in range(2, len(lots)) for c in combinations(lots, k))))


def _one(r: dict, near: pd.DataFrame, ours: list, read: int = 0) -> dict:
    """The verdict on one row. `near`: the data on the company within four days; `ours`: the company's other rows read, same side, within four
    days; `read`: how many such trades with different holdings left the filings hold, before copies were taken out."""
    say = lambda result, what=None, m=None: {'result': result, 'what': what, **({} if m is None else {'source': m['source'], 'data_shares': m['q'], 'data_side': m['side'], 'data_day': m['b'], 'data_market': m['market']})}  # noqa: E731
    if near.empty:
        return say('waiting')
    off = (near['a'] - r['day']).clip(lower=pd.Timedelta(0)) + (r['day'] - near['b']).clip(lower=pd.Timedelta(0))
    near = near.assign(_off=off, _who=[not alike(r['who'], w) for w in near['who']], _src=near['source'].ne('insider list')).sort_values(['_off', '_who', '_src'], kind='stable')
    hit = near[near['q'].sub(r['shares']).abs().lt(1)]
    same = hit[hit['side'].eq(r['side'])]
    # the depositories date the day the shares moved, after the trade; another day's round number is another trade
    late = lambda m: m['_off'] > pd.Timedelta(0) and not (m['source'] == DEPOSITORY and 0 <= np.busday_count(r['day'].date(), m['b'].date()) <= 2)  # noqa: E731
    left = lambda m: pd.notna(m['after']) and r.get('after') is not None and abs(m['after'] - r['after']) < 1  # noqa: E731
    same = same[[not late(m) or left(m) or ((not m['_who'] or not r['who']) and not str(int(r['shares'])).endswith('00')) for _, m in same.iterrows()]]
    if len(same):
        m = same.iloc[0]
        what = [w for w, bad in (('day', late(m)), ('market', pd.notna(m['market']) and pd.notna(r['market']) and bool(m['market']) != bool(r['market'])),
                                 # a promoter who is a director is often listed as a director: only the other way round contradicts us
                                 ('owner', pd.notna(m['owner']) and not m['_who'] and bool(m['owner']) and not bool(r['owner']))) if bad]
        kept = 1 + sum(abs(o['shares'] - r['shares']) < 1 and o['day'] == r['day'] for o in ours)
        if read > kept and int((same['source'].eq(m['source']) & same['_off'].eq(m['_off'])).sum()) > kept:
            what.append('lost')
        return say('differs' if what else 'same', ', '.join(what) or None, m)
    on = near[near['_off'].eq(pd.Timedelta(0)) & near['side'].eq(r['side'])]
    for _, g in near[near['side'].eq(r['side'])].groupby('source', sort=False):   # over some days as well (Imagicaa, 28 and 29 Dec 2026: 4,000 and 62,461)
        if _makes_up(g['q'].tolist(), r['shares']):
            return say('same', None, {**g.iloc[0].to_dict(), 'q': r['shares']})
    for _, m in on.iterrows():   # listed as a total, filed in lots
        lots = [o['shares'] for o in ours if m['a'] <= o['day'] <= m['b'] and (alike(r['who'], o['who']) or not r['who'] or not o['who'])]
        if m['q'] > r['shares'] and any(abs(sum(c) + r['shares'] - m['q']) < 1 for k in range(1, min(len(lots), 8) + 1) for c in combinations(lots[:8], k)):
            return say('same', None, m)
    if len(hit) and not hit.iloc[0]['_who'] and hit.iloc[0]['_off'] == pd.Timedelta(0) and hit.iloc[0]['side'] != r['side']:   # the same person, day and number of shares, the other way
        return say('differs', 'side', hit.iloc[0])
    taken, part = {o['shares'] for o in ours}, None
    for _, m in on.iterrows():
        if m['q'] in taken:
            continue
        if (not m['_who'] or not r['who']) and one_digit(m['q'], r['shares']):
            return say('differs', 'shares', m)
        if not m['_who'] and m['q'] > r['shares'] and m['a'] == m['b'] and m['source'] != DEPOSITORY:   # the same person's day, and more of it than we read
            return say('differs', 'shares', m)
        part = m if part is None and m['q'] < r['shares'] else part
    return say('waiting') if part is None else say('waiting', 'part', part)   # the rest of a group's filing is listed later, person by person


def compare(stakes: pd.DataFrame | None, pledges: pd.DataFrame | None, trades: pd.DataFrame, events: pd.DataFrame, read: dict | None = None) -> pd.DataFrame:
    """One row for each trade or pledge read from a filing. `read`: `in_filings` of the readings. Rows held back as a lender's or a pledge's entry are no trades and are left out."""
    out = []
    for kind, t, have, n, d, side, who, filed, left in (('trade', stakes, trades, 'shares_traded', 'trade_date_to', 'action_type', 'acquirer_name', 'broadcast_ts', 'shares_after'),
                                                 ('pledge', pledges, events, 'shares', 'event_from', 'event_type', 'promoter_name', 'broadcast_date', 'post_event_holding')):
        if t is None or t.empty:
            continue
        if 'held_back_reason' in t:
            t = t[t['held_back_reason'].isna() | t['held_back_reason'].eq('exchange_differs')]
        s = t[side].astype(str).str.upper().str[:3].replace({'ACQ': 'BUY', 'SAL': 'SELL'})
        rows = [{'event_id': e, 'isin': i, 'symbol': y, 'company': c, 'kind': kind, 'side': z, 'shares': float(q), 'day': w, 'filed': f, 'who': _name(p), 'after': float(h) if pd.notna(h) else None, 'market': k, 'owner': o, 'from_scan': b}
                for e, i, y, c, z, q, w, f, p, h, k, o, b in zip(t['event_id'], t['isin'], t['symbol'], t['company'], s, pd.to_numeric(t[n], errors='coerce'), _day(t[d]), _day(t[filed]), t[who], pd.to_numeric(t[left], errors='coerce') if left in t else [None] * len(t),
                                                               t['is_market'] if 'is_market' in t else [pd.NA] * len(t), t['is_promoter'] if 'is_promoter' in t else [pd.NA] * len(t), t['from_scan'] if 'from_scan' in t else [None] * len(t))
                if pd.notna(q) and pd.notna(w)]
        by = dict(tuple(have.groupby('i'))) if len(have) else {}
        groups: dict = {}
        for r in rows:
            groups.setdefault((str(r['isin'])[:9], r['side']), []).append(r)
        for r in rows:
            g = by.get(str(r['isin'])[:9], have.iloc[:0])
            g = g[(g['a'] - NEAR).le(r['day']) & (g['b'] + NEAR).ge(r['day'])] if len(g) else g
            near = [o for o in groups[(str(r['isin'])[:9], r['side'])] if o is not r and abs(o['day'] - r['day']) <= NEAR]
            out.append(r | _one(r, g, near, (read or {}).get((str(r['isin'])[:9], r['side'], r['shares'], r['day']), 0)))
    x = pd.DataFrame(out).reindex(columns=COLUMNS)
    for c in ('shares', 'data_shares'):
        x[c] = pd.to_numeric(x[c], errors='coerce')
    for c in ('day', 'filed', 'data_day'):
        x[c] = pd.to_datetime(x[c], errors='coerce')
    x['data_market'] = x['data_market'].astype('boolean')
    return x.sort_values(['filed', 'symbol'], kind='stable').reset_index(drop=True)


def in_filings(stakes: list) -> dict:
    """(company, side, shares, day) -> how many different holdings were left after such a trade, in every reading before copies are taken out."""
    seen: dict = {}
    for r in stakes:
        k = (str(r['isin'])[:9], 'BUY' if r['action_type'] == 'Acquisition' else 'SELL', float(r['shares_traded']), pd.Timestamp(r['trade_date_to']).normalize())
        seen.setdefault(k, set()).add(r.get('shares_after'))
    return {k: len(v) for k, v in seen.items()}


def hold(t: pd.DataFrame, checked: pd.DataFrame, kind: str) -> pd.DataFrame:
    """The rows whose shares or side the data contradicts: a trade is held back with the reason, a pledge (which has no such column) goes. The
    reading itself stays in the archive, and the difference in the check's own table."""
    if t is None or t.empty or checked.empty:
        return t
    c = checked[checked['kind'].eq(kind) & checked['result'].eq('differs') & checked['what'].astype(str).str.contains('|'.join(WRONG))]
    bad = pd.Series([k in set(zip(c['event_id'], c['shares'])) for k in zip(t['event_id'], pd.to_numeric(t['shares_traded' if kind == 'trade' else 'shares'], errors='coerce'))], index=t.index, dtype=bool)
    if kind == 'pledge':
        return t[~bad].reset_index(drop=True)
    return t.assign(held_back_reason=t['held_back_reason'].astype(object).mask(bad & t['held_back_reason'].isna(), 'exchange_differs'))


def counts(checked: pd.DataFrame) -> dict:
    """For the run's report: how many of each result, apart for scans and typed documents, and every kind of difference."""
    scan = checked['from_scan'].astype(str).eq('True').map({True: 'scan', False: 'typed'})
    return {'results': checked['result'].value_counts().to_dict(), 'by_document': {f'{a} {b}': int(n) for (a, b), n in checked.groupby([scan, 'result']).size().items()},
            'differences': checked.loc[checked['result'].eq('differs'), 'what'].str.split(', ').explode().value_counts().to_dict()}
