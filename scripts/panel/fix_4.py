import pandas as pd
def run(read, keys):
    T, D, P = (read(k) for k in ('clean/current/insider_trades.parquet', 'clean/current/deals.parquet', 'artifacts/prices_summary_slim.parquet'))
    b = lambda s: s.astype('boolean').fillna(False).astype(bool)
    n = lambda s: pd.to_numeric(s, errors='coerce').astype(float)
    ok = b(T['is_primary']) & ~b(T['needs_review'])
    M = T[ok & b(T['is_market']) & T['side'].isin(['BUY', 'SELL'])]
    print('ROWS', len(T), 'counted', int(ok.sum()), 'market', len(M), 'review', int(b(T['needs_review']).sum()))
    print('KINDS', T[ok]['kind'].value_counts().to_dict())
    g = M.assign(k=M['nse_symbol'].fillna(M['isin']), v=n(M['value']) / 1e7).groupby(['k', 'side'])['v'].agg(['size', 'sum'])
    for (k, s), r in g.iterrows(): print(f'M|{k}|{s}|{int(r["size"])}|{r["sum"]:.2f}')
    d = D[b(D['is_primary'])]; print('DEALS', len(D), len(d), round(n(d['value']).sum() / 1e7))
    big = T[ok & (n(T['pct_of_mcap']) > 15)]
    for r in big[['nse_symbol', 'isin', 'kind', 'side', 'quantity', 'pct_of_mcap', 'trade_date_to']].itertuples(index=False): print('BIG|' + '|'.join(str(x) for x in r))
    for r in P[['symbol', 'isin', 'market_cap']].itertuples(index=False): print(f'CAP|{r[0]}|{r[1]}|{(r[2] or 0) / 1e7:.0f}')
