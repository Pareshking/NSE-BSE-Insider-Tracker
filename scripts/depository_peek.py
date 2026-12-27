"""DEPOSITORY: the insider and SAST tables checked against the depositories' own trade reports (28 Dec 2026).
Read only; prints companies, dates and figures, never a person's name."""
import io

import pandas as pd
from r2_writer import BUCKET


def get(r2, t):
    return pd.read_parquet(io.BytesIO(r2.get_object(Bucket=BUCKET, Key=f'clean/current/{t}.parquet')['Body'].read()))


def num(s):
    return pd.to_numeric(s, errors='coerce')


def day(s):
    return pd.to_datetime(s, errors='coerce', format='mixed').dt.normalize()


def pairs(a, b, near):
    """Rows of `a` with a row of `b`: same issuer and side, shares within 1%, days within `near`."""
    m = a.reset_index().merge(b, on=['iss', 'side'], suffixes=('', '_b'))
    m = m[((m['d'] - m['d_b']).abs().dt.days <= near) & ((m['q'] - m['q_b']).abs() <= (m['q'].abs() * .01).clip(lower=1))]
    return a.index.isin(m['index'])


def run(r2) -> int:
    pd.set_option('display.width', 250, 'display.max_columns', 40, 'display.max_colwidth', 30, 'display.max_rows', 200)
    D, T, S, B = (get(r2, t) for t in ('depository_trades', 'insider_trades', 'sast', 'bse_sast'))
    D['iss'], D['d'], D['q'] = D['isin'].astype(str).str[:7], day(D['trade_date']), num(D['shares'])
    print('depository trades', len(D), 'companies', D['iss'].nunique(), 'to', D['d'].max().date())
    print('bse_sast by source', B['source'].value_counts().to_dict() if 'source' in B else 'no source column')
    pm = D[D['is_promoter'].astype(bool) & D['route'].eq('market')].copy()
    T['iss'], T['d'], T['q'], T['a'] = T['isin'].astype(str).str[:7], day(T['trade_date_to']), num(T['quantity']), day(T['trade_date_from'])
    I = T[T['is_primary'].astype(bool) & T['is_market'].astype(bool) & T['person_role'].isin(['promoter', 'promoter_group']) & T['q'].gt(0)
          & T['d'].between('2025-10-08', pm['d'].max())].copy()
    I['found'] = pairs(I, pm, 4)
    print('\npromoter market rows in insider_trades:', len(I), 'found as one depository trade:', int(I['found'].sum()))
    I['month'] = I['d'].dt.to_period('M')
    print(I.groupby('month')['found'].agg(['size', 'mean']).round(2).T.to_string())
    # over the whole window, company by company and side by side
    x = pd.concat([I.groupby(['iss', 'side'])['q'].sum().rename('filed'), pm.groupby(['iss', 'side'])['q'].sum().rename('moved')], axis=1).fillna(0)
    name = pd.concat([D.drop_duplicates('iss').set_index('iss')['symbol'], I.drop_duplicates('iss').set_index('iss')['symbol']]).groupby(level=0).first()
    pct = D.assign(per=num(D['pct_after']) / num(D['shares_after'])).query('pct_after >= 1').groupby('iss')['per'].median()
    x['symbol'] = x.index.get_level_values(0).map(name)
    x['filed_pct'], x['moved_pct'] = (x[c] * x.index.get_level_values(0).map(pct) for c in ('filed', 'moved'))
    r = x['filed'] / x['moved'].where(x['moved'] > 0)
    print('\ncompany and side: totals within 5%:', int(r.between(.95, 1.05).sum()), 'filed more:', int((r > 1.05).sum()), 'filed less:', int((r < .95).sum()),
          'depository only:', int(x['filed'].eq(0).sum()), 'filed only:', int(x['moved'].eq(0).sum()))
    gap = (x['moved_pct'] - x['filed_pct'])
    print('\ndepository shows much more than the filings (points of the company):'); print(x.assign(gap=gap)[gap > .5].sort_values('gap', ascending=False).head(45).round(2).reset_index(level=0, drop=True).to_string())
    print('\nfilings show much more than the depository:'); print(x.assign(gap=gap)[(gap < -.5)].sort_values('gap').head(45).round(2).reset_index(level=0, drop=True).to_string())
    # why the filings show more: each filed row beside the depository's trades (people are numbered, never named)
    worst = x.assign(gap=gap)[gap < -4].sort_values('gap').head(22).index
    for iss, side in worst:
        a, b = I[I['iss'].eq(iss) & I['side'].eq(side)].copy(), D[D['iss'].eq(iss) & D['side'].eq(side)]
        ids = {v: k + 1 for k, v in enumerate(pd.unique(pd.concat([a['person_id'], b['holder_id']]).dropna()))}
        a['who'], a['exchange'] = a['person_id'].map(ids), a['exchange'] if 'exchange' in a else ''
        print(f'\n--- {name.get(iss)} {side}: filed rows'); cols = ['a', 'd', 'who', 'person_role', 'q', 'price', 'holding_before', 'holding_after', 'intimation_date', 'exchange', 'found']
        print(a.sort_values('q', ascending=False).reindex(columns=cols).head(10).to_string(index=False))
        print('depository:'); print(b.assign(who=b['holder_id'].map(ids)).sort_values('q', ascending=False)[['d', 'who', 'is_promoter', 'route', 'q', 'pct_before', 'pct_after']].head(8).to_string(index=False))
    # Reg 29 rows against the depository's flags
    for t, f in (('sast', S), ('bse_sast filings', B[B['source'].ne('depository')] if 'source' in B else B)):
        buy = f['action_type'].astype(str).str.lower().str.startswith('acq')
        g = pd.DataFrame({'iss': f['isin'].astype(str).str[:7], 'd': day(f['trade_date_to']), 'side': buy.map({True: 'BUY', False: 'SELL'}),
                          'q': num(f['shares_acquired']).where(buy, num(f['shares_sold']))})
        g = g[g['q'].gt(0) & g['d'].between('2025-10-08', D['d'].max())]
        print(f'\n{t}: sized rows', len(g), 'found as one depository trade:', int(pairs(g, D[['iss', 'd', 'side', 'q']], 10).sum()))
    return 0
