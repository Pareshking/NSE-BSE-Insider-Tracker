"""COPIES2: deals whose company looks wrong, market caps that disagree, price gaps between the exchanges (28 Dec 2026). Read only."""
import io, re
import numpy as np
import pandas as pd
from r2_writer import BUCKET
from copies_peek import get


def run(r2) -> int:
    pd.set_option('display.width', 330, 'display.max_columns', 60, 'display.max_colwidth', 40, 'display.max_rows', 500)
    from price_coverage import load_prefix
    from insiders_clean import adjust
    n = lambda s: pd.to_numeric(s, errors='coerce').astype(float)
    D = get(r2, 'clean/current/deals.parquet'); S = get(r2, 'clean/current/securities.parquet')
    px = adjust.regular_series(load_prefix(r2, BUCKET, 'prices/daily/'))
    px['date'] = pd.to_datetime(px['date'])
    px = px.assign(v=n(px['value']).fillna(0)).sort_values('v', ascending=False).drop_duplicates(['exchange', 'isin', 'date'])
    m = D.assign(d=pd.to_datetime(D['date']), exchange=D['exchange'].str.upper()).merge(px[['exchange', 'isin', 'date', 'low', 'high', 'volume', 'symbol', 'series']], left_on=['exchange', 'isin', 'd'], right_on=['exchange', 'isin', 'date'], how='left', suffixes=('', '_px'))
    p = n(m['price'])
    bad = (p < m['low'] * .9) | (p > m['high'] * 1.1)
    m['value_cr'] = n(m['value']) / 1e7
    g = m[bad].groupby(['symbol', 'company', 'isin', 'symbol_px', 'security_match', 'exchange'], dropna=False).agg(rows=('price', 'size'), price=('price', 'median'), low=('low', 'median'), high=('high', 'median'), cr=('value_cr', 'sum'), first=('date', 'min')).reset_index()
    print('deals priced off the day range, by company'); print(g.sort_values('cr', ascending=False).to_string(index=False))
    x = m[m['low'].isna()]
    g = x.groupby(['symbol', 'company', 'isin', 'security_match', 'exchange'], dropna=False).agg(rows=('price', 'size'), price=('price', 'median'), cr=('value_cr', 'sum'), first=('date', 'min'), last=('date', 'max')).reset_index()
    print('\ndeals with no price that day'); print(g.sort_values('cr', ascending=False).head(70).to_string(index=False))
    h = get(r2, 'clean/current/shareholding.parquet').assign(q=lambda d: pd.to_datetime(d['quarter_end'])).dropna(subset=['total_shares']).sort_values('q').drop_duplicates('isin', keep='last').set_index('isin')
    b = get(r2, 'clean/current/bse_shareholding.parquet').assign(q=lambda d: pd.to_datetime(d['quarter_end'])).dropna(subset=['total_shares']).sort_values('q').drop_duplicates('isin', keep='last').set_index('isin')
    last = px.sort_values('date').drop_duplicates('isin', keep='last').set_index('isin')
    q = S.assign(n_sh=n(S['isin'].map(h['total_shares'])), n_q=S['isin'].map(h['q']), b_sh=n(S['isin'].map(b['total_shares'])), close=n(S['isin'].map(last['close'])), on=S['isin'].map(last['date']))
    q['sh'] = q['n_sh'].fillna(q['b_sh'])
    q['by_shares'] = q['sh'] * q['close']
    q['r'] = n(q['market_cap']) / q['by_shares']
    c = ['isin', 'nse_symbol', 'display_name', 'nse_market_cap', 'bse_market_cap', 'market_cap', 'by_shares', 'r', 'sh', 'n_q', 'close', 'on']
    print('\nmarket cap off shares x close by over 15%:', int(((q['r'] > 1.15) | (q['r'] < .85)).sum()), 'of', int(q['r'].notna().sum()))
    print(q.loc[(q['r'] > 1.15) | (q['r'] < .85), c].to_string(index=False))
    print('\nno market cap but shares and a close', q.loc[q['market_cap'].isna() & q['by_shares'].notna(), c].to_string(index=False))
    a = px[px['date'] >= '2025-10-08'].pivot_table(index=['isin', 'date'], columns='exchange', values=['close', 'v'])
    a = a.dropna(); a['r'] = a[('close', 'BSE')] / a[('close', 'NSE')]
    a = a[(a['r'] - 1).abs() > .15]
    print('\nexchange closes over 15% apart: BSE value traded that day (median Rs)', a[('v', 'BSE')].median(), 'NSE', a[('v', 'NSE')].median(), 'companies', a.index.get_level_values(0).nunique())
    big = a[(a[('v', 'BSE')] > 1e6) & (a[('v', 'NSE')] > 1e6)]
    print('both sides over Rs 10 lakh traded:', len(big)); print(big.head(40).to_string())
    return 0
