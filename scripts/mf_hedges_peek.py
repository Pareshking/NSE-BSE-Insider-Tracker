"""MF_HEDGES (27 Dec 2026): the stock futures read but matched to no company, house by house, and how much of an arbitrage scheme's shares
its futures cover in the months where the quantity is filed. From the archives; read-only."""
from __future__ import annotations

import pandas as pd


def run(r2) -> int:
    import mf_portfolios as mp
    hg, sc = mp._concat(r2, mp.HEDGE_ARCHIVE), mp._concat(r2, mp.SCHEME_ARCHIVE)
    print('hedge rows', len(hg), list(hg.columns))
    bad = hg[hg['isin'].isna()]
    t = bad.groupby(['amc', 'month']).size().unstack(fill_value=0)
    print('--- futures matched to no company, rows\n' + t.to_string())
    for a, g in bad.groupby('amc'):
        print(f'-- {a}: ' + '; '.join(f'{n} x{k}' for n, k in g['name'].astype(str).str[:48].value_counts().head(14).items()))
    s = sc.assign(arb=sc['scheme'].astype(str).str.contains('arbitrage', case=False))
    s = s[s['arb']].groupby(['amc', 'month', 'scheme_key', 'isin']).agg(shares=('shares', 'sum'), v=('value_lakh', 'sum')).reset_index()
    h = hg[hg['isin'].notna()].groupby(['amc', 'month', 'scheme_key', 'isin'])['futures_qty'].sum().reset_index()
    x = s.merge(h, how='left', on=['amc', 'month', 'scheme_key', 'isin'])
    x['q'] = -x['futures_qty'].fillna(0)
    x['cov'] = (x['q'] / x['shares']).clip(0, 1) * x['v'] / 100
    x['cr'], x['none'], x['exact'] = x['v'] / 100, x['v'].where(x['q'].le(0), 0) / 100, (x['q'] / x['shares']).between(0.99, 1.01) * x['v'] / 100
    g = x.groupby(['amc', 'month'])[['cr', 'cov', 'exact', 'none']].sum()
    g['covered_%'], g['exact_%'], g['no_future_%'] = 100 * g['cov'] / g['cr'], 100 * g['exact'] / g['cr'], 100 * g['none'] / g['cr']
    print('--- arbitrage schemes: % of the shares\' value covered by the short futures read\n' + g['covered_%'].unstack().round(0).to_string())
    print('--- within 1% of the shares held\n' + g['exact_%'].unstack().round(0).to_string())
    print('--- value of arbitrage schemes\' shares, Rs Cr\n' + g['cr'].unstack().round(0).to_string())
    return 0
