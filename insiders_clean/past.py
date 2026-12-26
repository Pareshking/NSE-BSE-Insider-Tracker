"""What insiders and big investors did in a company before the live tables begin (8 Oct 2025), for the company pages.

Built from the ten-year history (scripts/research_test.py), keyed by `line` (the first nine characters of the ISIN), so a
split or a new symbol does not cut a company's past. The live tables carry on from pipeline.PRODUCT_START: no trade is in both.

  artifacts/past_moves.parquet   one row per person or client, company, day and side, Rs 25 lakh or more
  artifacts/past_years.parquet   rupees owners and directors bought and sold on the market, by year
  artifacts/past_prices.parquet  month-end closes, adjusted for splits, bonuses and demergers to the build's last session
"""
from __future__ import annotations

import pandas as pd

from . import signals, track
from .panel import Panel, measure
from .pipeline import PRODUCT_START

KEYS = {k: f'artifacts/past_{k}.parquet' for k in ('moves', 'years', 'prices')}
AFTER = {'6M': 126, '12M': 252}


def _decisions(trades: pd.DataFrame) -> pd.DataFrame:
    """Open-market trades of owners, directors and KMP before the live tables begin (the same rows a signal is read from)."""
    t = signals.eligible(trades)
    t = t[t['person_role'].isin(signals.DECISION_ROLES) & ~t['is_token'] & t['isin'].notna() & t['side'].isin(['BUY', 'SELL'])
          & (t['date'] < pd.Timestamp(PRODUCT_START)) & t['seen'].notna() & (t['value'] > 0)]
    return t.assign(day=t['seen'].dt.normalize(), owner=signals.is_owner(t).to_numpy())


def moves(trades: pd.DataFrame, deals: pd.DataFrame, panel: Panel) -> pd.DataFrame:
    """`deals`: longtest.deal_events (outside clients, market makers out). after_* is the share's own return from the first
    close after the day, peer_* that less the shares that traded about as much; blank where it could not have been bought or
    the time is not up. No costs: this is what happened, not a rule to trade."""
    t = _decisions(trades)
    ins = t.groupby(['isin', 'day', 'person_id', 'side'], as_index=False).agg(
        who=('person_name', 'first'), role=('person_role', 'first'), value=('value', 'sum'), pct=('pct_of_mcap', lambda v: v.sum(min_count=1)))
    ins = ins.assign(kind='insider')
    d = deals[deals['day'] < pd.Timestamp(PRODUCT_START)]
    dl = pd.DataFrame({'isin': d['isin'], 'day': d['day'], 'side': d['value'].gt(0).map({True: 'BUY', False: 'SELL'}), 'who': d['name'],
                       'role': d['type'], 'value': d['value'].abs(), 'pct': float('nan'), 'kind': 'deal'})
    m = pd.concat([ins.drop(columns='person_id'), dl], ignore_index=True)
    m = measure(m[m['value'] >= track.MIN_VALUE], panel, AFTER)
    at = panel.sessions.searchsorted(m['day'].to_numpy(), side='right') - 1
    m['price'] = [panel.close[i, panel.col[k]] if i >= 0 and k in panel.col else float('nan') for i, k in zip(at, m['isin'])]
    m = m.rename(columns={'isin': 'line', **{f'ret_{h}': f'after_{h}' for h in AFTER}, **{f'gross_{h}': f'peer_{h}' for h in AFTER}})
    for c in ('value', 'pct', 'price', *(f'{k}_{h}' for k in ('after', 'peer') for h in AFTER)):
        m[c] = pd.to_numeric(m[c]).astype('float32')
    return m[['line', 'day', 'kind', 'who', 'role', 'side', 'value', 'pct', 'price', 'after_6M', 'peer_6M', 'after_12M', 'peer_12M']] \
        .sort_values(['line', 'day']).reset_index(drop=True)


def years(trades: pd.DataFrame) -> pd.DataFrame:
    """line, year, owner (True: promoters and 5%+ holders; False: directors and KMP), bought, sold."""
    t = _decisions(trades)
    t = t.assign(year=t['date'].dt.year, bought=t['value'].where(t['side'] == 'BUY', 0), sold=t['value'].where(t['side'] == 'SELL', 0))
    return t.groupby(['isin', 'year', 'owner'], as_index=False)[['bought', 'sold']].sum().rename(columns={'isin': 'line'})


def prices(panel: Panel) -> pd.DataFrame:
    """line, date, close: the last close of each month the share traded in."""
    c = pd.DataFrame(panel.exact, index=panel.sessions, columns=panel.lines).stack()
    c = c[c.notna()].rename('close').reset_index().set_axis(['date', 'line', 'close'], axis=1)
    c = c.groupby(['line', c['date'].dt.to_period('M')], sort=True).tail(1)
    return c.assign(close=c['close'].astype('float32'))[['line', 'date', 'close']].sort_values(['line', 'date']).reset_index(drop=True)
