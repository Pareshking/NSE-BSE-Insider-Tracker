"""What owners did that neither an insider filing nor the last quarter's shareholding shows (data panel, 28 Dec 2026).

- `sales`: an owner's sale in a named large deal that no insider filing repeats. A holder who is an owner but no "designated person"
  files no insider form, so APL Apollo's page said nobody had sold while its owner sold 9.99% (Rs 5,825 Cr) on 23 Nov 2026.
- `depository_sales`: the same from the depositories' record, for a company with neither (Bajaj Housing Finance).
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


def depository_sales(depository, trades, deals, ref, days: int = YEAR) -> dict:
    """The same shape from the depositories' record of owners' market sales, only for companies whose owners show no sale in either
    the insider filings or the large deals of the time: the three name one trade on different days, so they are never added up."""
    need = {'isin', 'is_promoter', 'side', 'route', 'trade_date', 'pct_of_company'}
    if depository is None or depository.empty or not need <= set(depository.columns):
        return {}
    ref = pd.Timestamp(ref).normalize()
    a = ref - pd.Timedelta(days=days)
    x = depository[_flag(depository, 'is_promoter') & depository['route'].eq('market') & depository['side'].isin(['BUY', 'SELL'])]
    x = x.assign(_day=pd.to_datetime(x['trade_date'], errors='coerce').dt.normalize())
    x = x[(x['_day'] > a) & (x['_day'] <= ref)]
    told = set()
    if trades is not None and len(trades):
        t = trades[trades['side'].eq('SELL') & trades['person_role'].isin(['promoter', 'promoter_group', 'director', 'kmp'])]
        told |= set(t.loc[pd.to_datetime(t['broadcast_date'], errors='coerce') > a, 'isin'])
    if deals is not None and len(deals) and 'client_is_promoter' in deals:
        d = deals[_flag(deals, 'client_is_promoter') & deals['side'].eq('SELL')]
        told |= set(d.loc[pd.to_datetime(d['date'], errors='coerce') > a, 'isin'])
    out = {}
    for i, g in x[~x['isin'].isin(told)].groupby('isin'):
        pct = float((_num(g['pct_of_company']) * g['side'].map({'SELL': 1, 'BUY': -1})).sum())
        if pct >= MIN_PCT:
            out[i] = {'value': None, 'pct': pct, 'day': g.loc[g['side'].eq('SELL'), '_day'].max(), 'names': []}
    return out


def pledge_events(events: pd.DataFrame | None) -> pd.DataFrame:
    """Pledge filings (not other undertakings), each event once: a filing sent again, or on both exchanges, has the same owner, kind, day
    and shares."""
    if events is None or events.empty or not {'isin', 'event_type', 'event_from', 'shares', 'broadcast_date', 'encumbrance_type'} <= set(events.columns):
        return pd.DataFrame()
    e = events[events['isin'].notna() & events['encumbrance_type'].astype(str).str.contains('pledge', case=False) & events['event_type'].isin(SIGN)]
    e = e.assign(_on=pd.to_datetime(e['event_from'], errors='coerce').dt.normalize(), _pub=pd.to_datetime(e['broadcast_date'], errors='coerce').dt.normalize(), _n=_num(e['shares']))
    keys = [k for k in ('isin', 'promoter_id', 'event_type', '_on', '_n', 'lender') if k in e]
    return e.dropna(subset=['_on', '_n']).sort_values('_pub').drop_duplicates(keys)


def pledges(hold: dict, events: pd.DataFrame | None, ref, sold: dict | None = None) -> dict:
    """{isin: {'pledge': % of the owners' shares pledged now, 'company': the same in % of the company, 'was': as filed for the quarter end,
    'since': points of the company pledged (+) or released (-) after it, 'day': when the last of it was made public}} for companies with a
    pledge filing of an event after their last quarter end. `hold` is one shareholding row per ISIN; `sold` = {isin: [(day, % of the company the owners
    sold (+) or bought (-))]}, so the share is of what they still hold (Mphasis, 10 Dec 2026)."""
    e = pledge_events(events)
    out: dict = {}
    if e.empty:
        return out
    ref = pd.Timestamp(ref).normalize()
    for i, g in e[e['_pub'] <= ref].groupby('isin'):
        h = hold.get(i) or {}
        q, tot, own, was = pd.to_datetime(h.get('quarter_end'), errors='coerce'), _one(h.get('total_shares')), _one(h.get('promoter_holding_pct')), _one(h.get('promoter_pledge_pct'))
        g = g[g['_on'] > q] if pd.notna(q) else g.iloc[0:0]
        if g.empty or not tot or not own:
            continue
        since = float((g['_n'] * g['event_type'].map(SIGN)).sum() / tot * 100)
        now_own = own - sum(p for d, p in (sold or {}).get(i, []) if d > q)
        now_own = now_own if now_own > 0 else own
        company = min(max((was or 0) * own / 100 + since, 0.0), now_own)
        out[i] = {'pledge': company / now_own * 100, 'company': company, 'was': was, 'since': since, 'day': g['_pub'].max()}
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
