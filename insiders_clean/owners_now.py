"""What owners did that neither an insider filing nor the last quarter's shareholding shows (data panel, 28 Dec 2026).

- `sales`: an owner's sale in a named large deal that no insider filing repeats. A holder who is an owner but no "designated person"
  files no insider form, so APL Apollo's page said nobody had sold while its owner sold 9.99% (Rs 5,825 Cr) on 23 Nov 2026.
- `depository_sales`: the same from the depositories' record, as far as the owners' quarterly holding bears it out.
- `pledges`: the pledge as filed for the last quarter end, plus the pledge filings of events after it. 500399's owners pledged all they
  hold on 18 Nov 2026 and the page said "no pledge found"; RACE's were released on 8 Dec and the page still said 100%.

Nothing is guessed: every figure is a row the exchange, the depository or the company filed."""
from __future__ import annotations

import pandas as pd

from . import signals

YEAR = 365
MIN_PCT = 0.1      # % of the company: a smaller net sale is not worth a sentence
SIGN = {'Creation': 1, 'Release': -1, 'Invocation': -1}


def _num(s) -> pd.Series:
    return pd.to_numeric(s, errors='coerce')


def _flag(d: pd.DataFrame, k: str) -> pd.Series:
    return d[k].astype('boolean').fillna(False).astype(bool) if k in d else pd.Series(False, index=d.index)


def deal_rows(deals: pd.DataFrame | None, trades: pd.DataFrame | None) -> pd.DataFrame:
    """The owners' legs of large deals that no insider filing repeats, `s` = shares of the company sold (+) or bought (-) in %."""
    if deals is None or deals.empty or not {'client_is_promoter', 'pct_of_mcap', 'value', 'date', 'side', 'isin'} <= set(deals.columns):
        return pd.DataFrame()
    d = deals[_flag(deals, 'is_primary') & _flag(deals, 'client_is_promoter') & ~_flag(deals, 'client_is_market_maker')]
    if len(d) and trades is not None and len(trades):
        d = d[~signals.deals_also_filed(d, trades).astype(bool)]
    if d.empty:
        return pd.DataFrame()
    k = d['side'].map({'SELL': 1, 'BUY': -1}).fillna(0)
    return d.assign(_day=pd.to_datetime(d['date'], errors='coerce').dt.normalize(), _s=_num(d['pct_of_mcap']) * k, _v=_num(d['value']) * k)


def sales(deals, trades, ref, days: int = YEAR) -> dict:
    """{isin: {'value', 'pct', 'day', 'names'}} of owners who sold more than they bought in large deals of the `days` to `ref`. A sale to
    another owner of the company nets to nothing."""
    d = deal_rows(deals, trades)
    if d.empty:
        return {}
    ref = pd.Timestamp(ref).normalize()
    d = d[(d['_day'] > ref - pd.Timedelta(days=days)) & (d['_day'] <= ref)]
    out = {}
    for i, g in d.groupby('isin'):
        pct, val = float(g['_s'].sum()), float(g['_v'].sum())
        if pct >= MIN_PCT and val > 0:
            s = g[g['side'].eq('SELL')]
            out[i] = {'value': val, 'pct': pct, 'day': s['_day'].max(), 'names': list(dict.fromkeys(str(x) for x in s['client_name']))}
    return out


def _fell(holding: dict | None, first, last) -> tuple[float | None, pd.Timestamp | None]:
    """(points the owners' holding fell from the quarter end before `first` to the last one filed, that last quarter end). `holding`:
    {quarter end: owners' %}. None where there is no quarter end on both sides."""
    q = sorted((holding or {}).items())
    before = [v for d, v in q if d < first]
    after = [(d, v) for d, v in q if d >= first]
    if not before or not after:
        return None, (q[-1][0] if q else None)
    seen = [v for d, v in after if d >= last] or [after[-1][1]]
    return before[-1] - seen[0], after[-1][0]


def depository_sales(depository, trades, deals, ref, days: int = YEAR, shareholding: pd.DataFrame | None = None) -> dict:
    """The same shape, with `sure`, from the depositories' record of owners' market sales, where it shows clearly more than the insider filings and
    the large deals do. The three name one trade on different days, so they are never added up.

    The record alone is not enough (audit, 1 Jan 2027). It lists one side of a move between two owners: 15.2% of Sanofi India "sold", and the
    owners held 60.40% before and after; Bajaj Housing's page said an owner had sold 2% when nothing had left. So a sale before the last
    quarter end counts only as far as the owners' holding in the quarterly filings fell. One after it, or of a company with no quarters to
    compare, is given with `sure` False: the next filing will tell. And one officer's small filed sale no longer silences it: SEPC's owners
    went from 26.5% to 5.3% and its page said 1.1%."""
    need = {'isin', 'is_promoter', 'side', 'route', 'trade_date', 'pct_of_company'}
    if depository is None or depository.empty or not need <= set(depository.columns):
        return {}
    ref = pd.Timestamp(ref).normalize()
    a = ref - pd.Timedelta(days=days)
    sign = {'SELL': 1, 'BUY': -1}
    x = depository[_flag(depository, 'is_promoter') & depository['route'].eq('market') & depository['side'].isin(['BUY', 'SELL'])]
    x = x.assign(_day=pd.to_datetime(x['trade_date'], errors='coerce').dt.normalize(), _s=_num(x['pct_of_company']) * x['side'].map(sign))
    x = x[(x['_day'] > a) & (x['_day'] <= ref)]
    told: dict = {}
    if trades is not None and len(trades):
        t = trades[_flag(trades, 'is_primary') & trades['person_role'].isin(['promoter', 'promoter_group']) & trades['side'].isin(['BUY', 'SELL']) & ~trades['kind'].astype(str).str.startswith('pledge')] \
            if {'kind', 'is_primary', 'pct_of_mcap'} <= set(trades.columns) else trades.iloc[0:0]
        t = t[pd.to_datetime(t['broadcast_date'], errors='coerce') > a]
        told = (_num(t['pct_of_mcap']) * t['side'].map(sign)).groupby(t['isin']).sum().clip(lower=0).to_dict()
    d = deal_rows(deals, trades)
    if len(d):
        for i, v in d[(d['_day'] > a) & (d['_day'] <= ref)].groupby('isin')['_s'].sum().items():
            told[i] = told.get(i, 0) + max(0.0, float(v))
    quarters: dict = {}
    if shareholding is not None and {'isin', 'quarter_end', 'promoter_holding_pct'} <= set(shareholding.columns):
        h = shareholding[shareholding['isin'].isin(x['isin'])]
        for i, q, v in zip(h['isin'], pd.to_datetime(h['quarter_end'], errors='coerce'), _num(h['promoter_holding_pct'])):
            if pd.notna(q) and pd.notna(v):
                quarters.setdefault(i, {})[q.normalize()] = float(v)
    out = {}
    for i, g in x.groupby('isin'):
        sold = g[g['side'].eq('SELL')]
        if sold.empty or g['_s'].sum() < MIN_PCT:
            continue
        fell, upto = _fell(quarters.get(i), sold['_day'].min(), sold['_day'].max())
        late = g[g['_day'] > upto] if upto is not None else g
        late = max(0.0, float(late['_s'].sum()))
        early = max(0.0, float(g['_s'].sum()) - late)
        early = min(early, max(0.0, fell)) if fell is not None else early if upto is None else 0.0
        pct, known = early + late, told.get(i, 0.0)
        if pct >= MIN_PCT and pct - known >= (max(0.5, pct / 4) if known else MIN_PCT):
            out[i] = {'value': None, 'pct': pct, 'day': sold['_day'].max(), 'names': [], 'sure': fell is not None and early >= late}
    return out


def pledge_events(events: pd.DataFrame | None) -> pd.DataFrame:
    """Pledge filings (not other undertakings), each event once. One pledge is filed again for a second lender, on the other exchange, or by
    several owners together: the same company, kind, day, shares and shares pledged before it (Kronox, 3 Nov 2026: 14% under two lenders)."""
    if events is None or events.empty or not {'isin', 'event_type', 'event_from', 'shares', 'broadcast_date', 'encumbrance_type'} <= set(events.columns):
        return pd.DataFrame()
    e = events[events['isin'].notna() & events['encumbrance_type'].astype(str).str.contains('pledge', case=False) & events['event_type'].isin(SIGN)]
    get = lambda k: _num(e[k]) if k in e else pd.Series(float('nan'), index=e.index)  # noqa: E731
    e = e.assign(_on=pd.to_datetime(e['event_from'], errors='coerce').dt.normalize(), _pub=pd.to_datetime(e['broadcast_date'], errors='coerce').dt.normalize(), _n=_num(e['shares']),
                 _before=get('encumbered_shares'), _after=get('post_event_holding_pct'), _who=e['promoter_id'] if 'promoter_id' in e else '', _bse=(e['listed_on'].eq('bse') & ~(e['source'].eq('filing') if 'source' in e else False)) if 'listed_on' in e else False)
    e['_before'] = e['_before'].where(e['_before'].ne(e['_n']))      # BSE's form repeats the event's own shares there
    e = e.dropna(subset=['_on', '_n']).sort_values(['_on', '_pub'])
    e = e.drop_duplicates(['isin', '_who', 'event_type', '_on', '_n', '_before'], keep='last')
    joint = e['_before'].gt(0) & e.duplicated(['isin', 'event_type', '_on', '_pub', '_n', '_before'])   # one filing for several owners (DevX, 11 Dec 2026)
    return e[~joint]


def pledges(hold: dict, events: pd.DataFrame | None, ref, sold: dict | None = None, depository: pd.DataFrame | None = None) -> dict:
    """{isin: {'pledge': % of the owners' shares pledged now, 'company': the same in % of the company, 'was': as filed for the quarter end,
    'day': when the last of it was made public, 'sure': whether it is known to be a pledge}} for companies with a pledge filing of an event after
    their last quarter end. `hold` is one shareholding row per ISIN; `sold` = {isin: [(day, % of the company the owners sold (+) or bought (-))]},
    so the share is of what they still hold (Mphasis, 10 Dec 2026).

    BSE's list calls every encumbrance a pledge (Vedanta's undertakings: NSE says "Others", the shareholding filing 0% pledged and 99%
    encumbered). A new one that only BSE lists is a pledge (`sure`) where NSE's list, the depositories or the quarter's own filing says so."""
    e = pledge_events(events)
    out: dict = {}
    if e.empty:
        return out
    ref = pd.Timestamp(ref).normalize()
    named = set()
    if depository is not None and len(depository) and {'isin', 'route', 'trade_date'} <= set(depository.columns):
        dp = depository[depository['route'].eq('pledge')]
        named = set(zip(dp['isin'], pd.to_datetime(dp['trade_date'], errors='coerce').dt.normalize()))
    for i, g in e[e['_pub'] <= ref].groupby('isin'):
        h = hold.get(i) or {}
        q, tot, own, was = pd.to_datetime(h.get('quarter_end'), errors='coerce'), _one(h.get('total_shares')), _one(h.get('promoter_holding_pct')), _one(h.get('promoter_pledge_pct'))
        g = g[g['_on'] > q] if pd.notna(q) else g.iloc[0:0]
        if g.empty or not tot or not own:
            continue
        sure = bool(was) or not g['_bse'].all() or any((i, d + pd.Timedelta(days=k)) in named for d in g['_on'] for k in range(-3, 4))
        if not sure and (_one(h.get('promoter_encumbered_pct')) or 0) > 0:
            continue      # already told as tied up in that filing
        gone = sum(p for d, p in (sold or {}).get(i, []) if d > q)
        taken = float(g.loc[g['event_type'].eq('Invocation'), '_n'].sum() / tot * 100)   # shares a lender took are the owners' no more
        now_own = own - max(gone, taken)     # a lender who sells them at once is in both: never both
        now_own = now_own if now_own > 0 else own
        company = (was or 0) * own / 100 + float((g['_n'] * g['event_type'].map(SIGN)).sum() / tot * 100)
        if company > now_own + 0.01:      # shares freed first in a filing we lack: the filings' own total after the event, no less than the quarter's
            after = max(float(g.groupby('_who')['_after'].last().sum()), min((was or 0) * own / 100, now_own))
            company = after if after <= now_own + 0.01 else now_own
        company = min(max(company, 0.0), now_own)
        out[i] = {'pledge': company / now_own * 100, 'company': company, 'was': was, 'day': g['_pub'].max(), 'sure': sure}
    return out


def _one(x) -> float | None:
    v = pd.to_numeric(x, errors='coerce')
    return None if pd.isna(v) else float(v)


def pledged_buys(events: pd.DataFrame | None, buys: pd.DataFrame | None, days: int = 30) -> dict:
    """{isin: shares} bought on the market and pledged by an owner, the same number of shares, within `days` (Varmora, 14 to 16 Dec 2026: 4 and
    2 and 2 lakh shares, pledged the days they were bought): the money may be the lender's."""
    e = pledge_events(events)
    if e.empty or buys is None or buys.empty:
        return {}
    e = e[e['event_type'].eq('Creation')]
    b = pd.DataFrame({'isin': buys['isin'], '_n': _num(buys['quantity']), '_to': pd.to_datetime(buys['trade_date_to'], errors='coerce').dt.normalize()}).dropna()
    m = b.reset_index().merge(e[['isin', '_n', '_on']], on=['isin', '_n'])
    m = m[(m['_on'] - m['_to']).dt.days.between(0, days)].drop_duplicates('index')
    return m.groupby('isin')['_n'].sum().to_dict()
