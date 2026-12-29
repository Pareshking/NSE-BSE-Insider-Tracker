"""What a second source says about an insider trade filed as a market trade (data panel, 28 Dec 2026). The filing's own word is the
rule; it gives way only where another official record of the same trade names another route:

- the depositories' record of the same holder, side and exact shares within DAYS days, off the market or a pledge invoked by the
  lender, with no market record that fits as well and no named large deal of the same shares (530361, 10 Jun 2026: 3,11,074 shares
  at 28.10 on a day that traded from 29.10). POCL's 9,00,000 shares of 29 Jun 2026 and 513119's 7,46,000 are "off the market" to the
  depositories but are the owner's sales in the exchange's own bulk deals: they stay market sales;
- the exchange's tender table: shares bought at the exact price of an open offer over its days (Stylam, 22 Apr to 6 May 2026:
  4,66,116 shares at 2,250, the shares tendered). The acquirer had to take what was tendered: no purchase in the market.

The row stays, under its real kind and marked, and is no longer counted as buying or selling in the market."""
from __future__ import annotations

import pandas as pd

DAYS = 7
OFFER_LAG = pd.Timedelta(days=20)     # tendered shares are paid for and move this long after the offer closes, at most
OFFER_PRICE = 0.0015
KIND = {'off_market': 'off_market', 'pledge': 'pledge_invoke'}


def _day(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors='coerce').dt.normalize()


def correct_routes(trades: pd.DataFrame, depository: pd.DataFrame | None, tenders: pd.DataFrame | None,
                   deals: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    rep = {'depository_off_market': 0, 'depository_pledge_invoked': 0, 'open_offer': 0}
    if trades is None or trades.empty:
        return trades, rep
    t = trades.copy()
    m = t[t['is_market'].astype('boolean').fillna(False) & t['side'].isin(['BUY', 'SELL']) & t['isin'].notna()]
    new = {}
    if depository is not None and not depository.empty and len(m):
        a = pd.DataFrame({'isin': m['isin'], 'who': m['person_id'], 'side': m['side'], 'n': pd.to_numeric(m['quantity'], errors='coerce').astype(float),
                          'from_': _day(m['trade_date_from']).fillna(_day(m['trade_date_to'])), 'to_': _day(m['trade_date_to'])}).rename_axis('i').reset_index()
        d = depository[depository['route'].isin(['market', *KIND])]
        d = pd.DataFrame({'isin': d['isin'], 'who': d['holder_id'], 'side': d['side'], 'n': pd.to_numeric(d['shares'], errors='coerce').astype(float),
                          'at': _day(d['trade_date']), 'route': d['route']})
        x = a.dropna(subset=['who', 'n', 'to_']).merge(d.dropna(subset=['who', 'n', 'at']), on=['isin', 'who', 'side', 'n'])
        near = pd.Timedelta(days=DAYS)
        on_exchange = set()
        if deals is not None and not deals.empty:
            on_exchange = {(i, s, float(n)) for i, s, n in zip(deals['isin'], deals['side'], pd.to_numeric(deals['quantity'], errors='coerce')) if n == n}
            x = x[[(i, s, n) not in on_exchange for i, s, n in zip(x['isin'], x['side'], x['n'])]]
        x = x[(x['at'] >= x['from_'] - near) & (x['at'] <= x['to_'] + near)]
        for i, g in x.groupby('i'):
            routes = set(g['route'])
            if len(routes) == 1 and routes <= set(KIND) and not (routes == {'pledge'} and g['side'].iloc[0] == 'BUY'):
                new[i] = (KIND[routes.pop()], 'route_from_depository')
    if tenders is not None and not tenders.empty and len(m):
        o = tenders[tenders['offer_type'].eq('takeover')]
        o = pd.DataFrame({'isin': o['isin'], 'open_': _day(o['offer_open']), 'close_': _day(o['offer_close']), 'at': pd.to_numeric(o['offer_price'], errors='coerce')})
        b = m[m['side'].eq('BUY')]
        b = pd.DataFrame({'isin': b['isin'], 'px': pd.to_numeric(b['price'], errors='coerce').astype(float),
                          'from_': _day(b['trade_date_from']).fillna(_day(b['trade_date_to'])), 'to_': _day(b['trade_date_to'])}).rename_axis('i').reset_index()
        x = b.merge(o.dropna(), on='isin')
        x = x[((x['px'] / x['at'] - 1).abs() <= OFFER_PRICE) & (x['from_'] >= x['open_']) & (x['to_'] >= x['close_']) & (x['to_'] <= x['close_'] + OFFER_LAG)]
        new.update({i: ('open_offer', 'open_offer_shares') for i in x['i']})
    for i, (kind, mark) in new.items():
        t.loc[i, ['kind', 'is_market']] = [kind, False]
        marks = t.at[i, 'marks'] if 'marks' in t else ''
        t.loc[i, 'marks'] = f'{marks},{mark}' if isinstance(marks, str) and marks else mark
        rep['open_offer' if kind == 'open_offer' else 'depository_off_market' if kind == 'off_market' else 'depository_pledge_invoked'] += 1
    return t, rep
