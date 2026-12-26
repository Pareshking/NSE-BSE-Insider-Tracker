"""Many ways to follow the disclosed buying, tested side by side (docs/FRAMEWORKS.md: the rules, written before the first run). Pure, no I/O."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import longtest as lt
from . import portfolio_test as pt
from . import track
from .signals import DECISION_ROLES

MIN_CAP = 500e7                                    # Rs 500 crore on the day, not today
FUNDS = ('dom_fund_buy', 'fpi_buy')
OUTSIDERS = (*FUNDS, 'proven_buy')
SAME_MONTH_YEARS = 3                               # Cohen, Malloy and Pomorski: the same calendar month, three years running
WITHIN = pd.Timedelta(days=90)
EXITS = {'3 months': {'hold': 63}, '6 months': {'hold': 126}, '12 months': {'hold': 252},
         'insiders sell, or 12 months': {'hold': 252, 'on_sale': True}, 'falls 25% from its peak, or 12 months': {'hold': 252, 'stop': 0.25}}


def shares_in_issue(line, day, held, pct, panel) -> np.ndarray:
    """Quarters x lines: shares in issue in today's share units (split-adjusted), the middle of the five filings nearest the quarter; blank for a
    company that never filed. Times the adjusted close it is the market cap of the day (longtest.market_caps, for every day)."""
    d = pd.DataFrame({'line': line, 'day': pd.to_datetime(day), 'held': pd.to_numeric(held, errors='coerce'), 'pct': pd.to_numeric(pct, errors='coerce')})
    d = d[d['pct'].between(0.5, 100) & (d['held'] > 0) & d['line'].isin(panel.lines)].dropna()
    p = panel.sessions.searchsorted(d['day'].to_numpy(), side='right') - 1
    d, p = d[p >= 0], p[p >= 0]
    c = panel.lines.get_indexer(d['line'])
    units = d['held'].to_numpy() / d['pct'].to_numpy() * 100 * panel.raw.to_numpy()[p, c] / panel.close[p, c]
    d = pd.DataFrame({'c': c, 'p': p, 'u': units}).dropna().drop_duplicates()
    mids = np.arange(31, len(panel.sessions) + 31, 63)
    out = np.full((len(mids), len(panel.lines)), np.nan)
    for c, g in d.groupby('c'):
        at, u = g['p'].to_numpy(), g['u'].to_numpy()
        for i, x in enumerate(mids):
            out[i, c] = np.median(u[np.argsort(np.abs(at - x), kind='stable')[:5]])
    return out


def caps(units: np.ndarray, panel) -> np.ndarray:
    """Sessions x lines: market cap in rupees."""
    return units[np.arange(len(panel.sessions)) // 63] * panel.close


def routine(buys: pd.DataFrame, ev: pd.DataFrame) -> np.ndarray:
    """True where the company's insiders also bought in the same calendar month of each of the three years before."""
    seen = set(zip(buys['isin'], buys['day'].dt.year * 12 + buys['day'].dt.month))
    now = ev['day'].dt.year * 12 + ev['day'].dt.month
    return np.array([all((i, m - 12 * k) in seen for k in range(1, SAME_MONTH_YEARS + 1)) for i, m in zip(ev['isin'], now)], dtype=bool)


def decision_buys(t: pd.DataFrame) -> pd.DataFrame:
    b = t[t['is_market'].astype('boolean').fillna(False) & t['side'].eq('BUY') & t['person_role'].isin(DECISION_ROLES)]
    return pd.DataFrame({'isin': b['isin'], 'day': pd.to_datetime(b['broadcast_date'])}).dropna()


def follows(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    """The events of `a` that have one of `b` in the same company in the 90 days up to and including their day."""
    by = {k: np.sort(g['day'].to_numpy()) for k, g in b.groupby('isin')}
    keep = []
    for i, d in zip(a['isin'], a['day'].to_numpy()):
        x = by.get(i)
        keep.append(x is not None and np.searchsorted(x, d, side='right') > np.searchsorted(x, d - WITHIN.to_timedelta64(), side='left'))
    return a[np.array(keep, dtype=bool)]


def two_funds(d: pd.DataFrame) -> pd.DataFrame:
    """The day a second fund's net buy of Rs 25 lakh or more was made public within 30 days of another's."""
    b = d[d['type'].isin((*lt.DOMESTIC, 'fpi')) & (d['value'] >= track.MIN_VALUE)].sort_values('day')
    out = []
    for i, g in b.groupby('isin'):
        day, who = g['day'].to_numpy(), g['client'].to_numpy()
        for k in range(1, len(g)):
            near = (day[:k] >= day[k] - np.timedelta64(30, 'D')) & (who[:k] != who[k])
            if near.any():
                out.append((i, day[k], g['value'].iloc[k]))
    return pd.DataFrame(out, columns=['isin', 'day', 'value'])


def entries(ev: pd.DataFrame, buys: pd.DataFrame, d: pd.DataFrame, panel) -> dict:
    """Name -> events (isin, day, value). `ev`: every insider and deal event with its `signal`."""
    c = ['isin', 'day', 'value']
    of = lambda *k: ev[ev['signal'].isin(k)]  # noqa: E731
    ins, sales = of(*pt.ANY_BUY), of(*track.SALES)
    ok = panel.sessions.searchsorted(ins['day'].to_numpy(), side='right') - 1
    avg = pd.DataFrame(panel.close).rolling(200, min_periods=150).mean().to_numpy()
    col = panel.lines.get_indexer(ins['isin'])
    with np.errstate(invalid='ignore'):
        up = (ok >= 0) & (panel.close[ok, col] > avg[ok, col])
    out = {'insiders: any buy': ins, 'insiders: promoter or 5%+ owner': of('promoter_buy'), 'insiders: director or KMP': of('officer_buy'),
           'insiders: one person, 0.15%+ of the company': of('spotlight'), 'insiders: two or more together': of('cluster'),
           'insiders: not a routine buyer': ins[~routine(buys, ins)], 'insiders: any buy, no insider sale in 90 days': ins.drop(follows(ins, sales).index),
           'insiders: any buy, above its 200-day average': ins[up], 'insiders: near the high, or two together (site today)': of(*pt.KINDS),
           'deals: Indian funds': of('dom_fund_buy'), 'deals: foreign funds (FPI/FII)': of('fpi_buy'), 'deals: two funds within 30 days': two_funds(d),
           'deals: individuals': of('person_buy'), 'deals: companies': of('company_buy'), 'deals: big investors with a good record': of('proven_buy')}
    fund, big = of(*FUNDS), of(*OUTSIDERS)
    out['both: insiders and a fund within 90 days'] = pd.concat([follows(ins, fund), follows(fund, ins)])
    out['both: insiders and a fund or proven big investor'] = pd.concat([follows(ins, big), follows(big, ins)])
    return {k: v[c].sort_values(['day', 'value'], ascending=[True, False]).drop_duplicates(['isin', 'day']).reset_index(drop=True) for k, v in out.items()}


def part(eq: pd.Series, a: str, b: str) -> dict:
    """The stats of one stretch of a run: from the last close before `a` to the last one before `b`."""
    i, j = max(eq.index.searchsorted(pd.Timestamp(a)) - 1, 0), eq.index.searchsorted(pd.Timestamp(b))
    return pt.stats(eq.iloc[i:j])
