"""A portfolio that buys the site's signals as they were made public, against the Nifty 500 (docs/PORTFOLIO_TEST.md: the rules, written before
the first run). Pure functions, no I/O."""
from __future__ import annotations

import numpy as np
import pandas as pd

KINDS = ('promoter_buy_near_high', 'cluster')
SLOTS, HOLD, COST = 25, 126, 0.0025        # each side: 0.5 points for the round trip, as in the ten-year test
ANY_BUY = ('promoter_buy', 'officer_buy', 'spotlight', 'cluster')   # insiders buying, whatever the price has done
TAX_CHANGE = pd.Timestamp('2024-07-23')    # short-term gains 15% before, 20% from; long-term (over a year) 10%, then 12.5%


def entries(m: pd.DataFrame, panel, kinds=KINDS, strong_first: bool = True) -> pd.DataFrame:
    """What could be bought, in the order it is taken when slots are short: the stronger kind first (unless not), then the larger buy."""
    e = m[m['signal'].isin(kinds) & (m['p'] >= 0)].copy()
    e['c'], e['o'] = [panel.col[i] for i in e['isin']], e['signal'].map({k: i if strong_first else 0 for i, k in enumerate(kinds)})
    return e.sort_values(['p', 'o', 'value'], ascending=[True, True, False], na_position='last')[['p', 'c', 'signal', 'size']].reset_index(drop=True)


def simulate(e: pd.DataFrame, close: np.ndarray, sessions: pd.DatetimeIndex, start: int, slots: int = SLOTS, hold: int = HOLD, cost: float = COST,
             idle: np.ndarray | None = None, tax: bool = False, sold: set = frozenset(),
             stop: float | None = None) -> dict:
    """Buys at the close of the entry session, 1/slots of the portfolio each while a slot is free; sells at the close `hold` sessions
    later, or at the last price if it no longer trades. A company already held is not bought again. Idle money earns nothing,
    or `idle` (a daily growth factor per session). `tax`: each year's net gains taxed on 31 March, losses carried forward.
    `sold`: (session, line) at which insiders' selling was public; the holding is sold then. `stop`: sold at the close after
    the first one this far below the highest close since it was bought."""
    n, cash, held, trades, full = len(sessions), 1.0, {}, [], 0
    by = {p: g for p, g in e[e['p'] >= start].groupby('p')}
    eq, inside = np.full(n, np.nan), np.zeros(n)
    gain, year = 0.0, None
    for p in range(start, n):
        if idle is not None and p > start:
            cash *= idle[p]
        day = sessions[p]
        fy = day.year + (day.month > 3)
        if tax and year is not None and fy != year and gain > 0:
            cash, gain = cash - gain, 0.0
        year = fy
        if stop is not None:
            for c, h in held.items():
                h['peak'] = max(h['peak'], close[p - 1, c])
                h['fell'] = p - 1 > h['p'] and close[p - 1, c] < h['peak'] * (1 - stop)
        for c in [c for c, h in held.items() if h.get('fell') or p >= h['p'] + hold or (p > h['p'] and (p, c) in sold)]:
            h = held.pop(c)
            got = h['units'] * close[p, c] * (1 - cost)
            cash += got
            long = (day - sessions[h['p']]).days > 365
            gain += (got - h['paid']) * ((0.125 if long else 0.20) if day >= TAX_CHANGE else (0.10 if long else 0.15))
            trades.append({'c': c, 'p': h['p'], 'out': p, 'signal': h['signal'], 'ret': got / h['paid'] - 1, 'made': got - h['paid']})
        if p in by:
            worth = cash + sum(h['units'] * close[p, c] for c, h in held.items())
            for r in by[p].itertuples():
                if r.c in held:
                    continue
                pay = min(cash, worth / slots)
                if len(held) >= slots or pay <= worth / slots / 2:
                    full += 1
                    continue
                held[r.c] = {'units': pay * (1 - cost) / close[p, r.c], 'paid': pay, 'p': p, 'signal': r.signal, 'peak': close[p, r.c]}
                cash -= pay
        eq[p], inside[p] = cash + sum(h['units'] * close[p, c] for c, h in held.items()), len(held)
    return {'eq': pd.Series(eq[start:], index=sessions[start:]), 'held': pd.Series(inside[start:], index=sessions[start:]),
            'trades': pd.DataFrame(trades), 'no_slot': full}


def follow_all(e: pd.DataFrame, close: np.ndarray, sessions: pd.DatetimeIndex, start: int, hold: int = HOLD, cost: float = COST) -> dict:
    """No slots: on the first session of each month the money is spread equally over every company with a buy in the last `hold` sessions."""
    n, month = len(sessions), sessions.year * 12 + sessions.month
    w, eq, inside = {}, np.full(n, np.nan), np.zeros(n)
    v = 1.0
    p0, c0 = e['p'].to_numpy(), e['c'].to_numpy()
    for p in range(start, n):
        if p > start and w:
            grown = {c: x * close[p, c] / close[p - 1, c] for c, x in w.items()}
            v = v - sum(w.values()) + sum(grown.values())
            w = grown
        if p == start or month[p] != month[p - 1]:
            now = np.unique(c0[(p0 <= p) & (p0 > p - hold) & (p0 >= start)])
            new = {int(c): v / len(now) for c in now}
            v2 = v - cost * sum(abs(new.get(c, 0) - w.get(c, 0)) for c in new.keys() | w.keys())
            w, v = {c: x * v2 / v for c, x in new.items()}, v2
        eq[p], inside[p] = v, len(w)
    return {'eq': pd.Series(eq[start:], index=sessions[start:]), 'held': pd.Series(inside[start:], index=sessions[start:])}


def stats(eq: pd.Series) -> dict:
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    d = eq.pct_change().dropna()
    return {'total': (eq.iloc[-1] / eq.iloc[0] - 1) * 100, 'a_year': ((eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1) * 100,
            'worst_fall': (eq / eq.cummax() - 1).min() * 100, 'swing': d.std() * np.sqrt(252) * 100}


def by_year(eq: pd.Series) -> dict:
    ends = eq.groupby(eq.index.year).last()
    return ((ends / ends.shift().fillna(eq.iloc[0]) - 1) * 100).round(1).to_dict()


def look_alikes(e: pd.DataFrame, pool: np.ndarray, panel, rng) -> pd.DataFrame:
    """Each buy replaced by a random company of `pool` (sessions x lines, bool) that traded about as much that day."""
    out = e.copy()
    pick = []
    for p, c, s in zip(e['p'], e['c'], e['size']):
        j = np.flatnonzero(pool[p] & (panel.groups(p)[0] == s))
        pick.append(rng.choice(j) if len(j) else c)
    return out.assign(c=pick)
