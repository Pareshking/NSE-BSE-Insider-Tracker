"""MF_GAP (27 Dec 2026): why a month's fund buying worked out from the portfolios differs from SEBI's figure. Read-only.

SEBI's page is "Trends in Transactions on Stock Exchanges by Mutual Funds", from custodians' reports: shares bought and sold, so the
portfolios are compared on the filed shares, hedges not taken off. Per month: the days SEBI's table has blank; the same share changes at the
month-end price and at the month's average traded price; the shares new to every house and not traded before the month (a demerger, an IPO);
those gone from every house that stopped trading (a merger); and the schemes seen at one month-end only (a file read in part)."""
from __future__ import annotations

import pandas as pd


def beyond_the_market(r2, detail) -> None:
    """What a portfolio can gain without a trade on an exchange, which SEBI's figure leaves out (28 Dec 2026): shares placed with
    institutions (QIPs whose listing falls in the month) and any share the houses' net change is over a quarter of its whole month's volume."""
    from clean_writer import read_parquet
    q = read_parquet(r2, 'clean/current/qip.parquet')
    when = pd.to_datetime(q['allotment_date'] if 'allotment_date' in q else q['listing_date'], errors='coerce')
    q = q.assign(m=when.dt.strftime('%Y-%m'), cr=pd.to_numeric(q['amount_raised'], errors='coerce') / 1e7)
    q = q.sort_values('cr').drop_duplicates(['isin', 'm'], keep='last')
    for m, _prev, x, _blank in detail:
        parts = [read_parquet(r2, f'prices/daily/{e}/{m}.parquet') for e in ('nse', 'bse')]
        vol = pd.concat([p[['isin', 'volume']] for p in parts if p is not None and len(p)]).groupby('isin')['volume'].sum()
        g = x.groupby('isin').agg(name=('name', 'first'), dsh=('dsh', 'sum'), cr=('cr_avg', 'sum'))
        g['of_volume_%'] = 100 * g['dsh'] / vol.reindex(g.index)
        qm = q[q['m'].eq(m)].set_index('isin')['cr']
        g['qip_cr'] = qm.reindex(g.index)
        placed = g['qip_cr'].notna()
        big = g['of_volume_%'].abs().gt(25) | g['of_volume_%'].isna()
        print(f'\n=== {m}: QIPs of the month {qm.sum():,.0f} Cr; funds\' net change in those shares {g.loc[placed, "cr"].sum():,.0f}; '
              f'over a quarter of the volume, bought {g.loc[big & g["cr"].gt(0), "cr"].sum():,.0f}, sold {g.loc[big & g["cr"].lt(0), "cr"].sum():,.0f}')
        print(g[(big | placed) & g['cr'].abs().gt(250)].sort_values('cr', key=abs, ascending=False).head(22).round(1).to_string(max_colwidth=34))


def traded(r2, months: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(month, isin) -> average traded price, both exchanges; isin -> first and last day traded in the price files."""
    from clean_writer import read_parquet
    vw, seen = [], []
    for m in months:
        parts = [read_parquet(r2, f'prices/daily/{x}/{m}.parquet') for x in ('nse', 'bse')]
        parts = [p[['date', 'isin', 'volume', 'value']] for p in parts if p is not None and len(p)]
        if not parts:
            continue
        p = pd.concat(parts, ignore_index=True)
        p = p[p['isin'].notna() & p['volume'].gt(0)]
        g = p.groupby('isin').agg(v=('value', 'sum'), q=('volume', 'sum'), first=('date', 'min'), last=('date', 'max'))
        vw.append((g['v'] / g['q']).rename('avg').reset_index().assign(month=m))
        seen.append(g[['first', 'last']].reset_index())
    s = pd.concat(seen, ignore_index=True).groupby('isin').agg(first=('first', 'min'), last=('last', 'max'))
    return pd.concat(vw, ignore_index=True).set_index(['month', 'isin'])['avg'], s


def split_gap(x: pd.DataFrame, avg: pd.Series, seen: pd.DataFrame, held_before: set, held_now: set, month: str) -> pd.DataFrame:
    """One month's change rows (`dsh` filed shares changed, `px` month-end price, `factor`) with the rupees both ways and `why`."""
    start, end = pd.Period(month, 'M').start_time, pd.Period(month, 'M').end_time
    x = x.assign(avg=avg.reindex(pd.MultiIndex.from_arrays([[month] * len(x), x['isin']])).to_numpy())
    x['use'] = x['avg'].where(x['avg'].notna() & x['factor'].eq(1.0), x['px'])   # a split inside the month mixes two price bases
    x['cr_end'], x['cr_avg'] = x['dsh'] * x['px'] / 1e7, x['dsh'] * x['use'] / 1e7
    first = pd.to_datetime(x['isin'].map(seen['first']))
    last = pd.to_datetime(x['isin'].map(seen['last']))
    x['why'] = 'bought or sold'
    x.loc[~x['isin'].isin(held_before) & (first.isna() | first.ge(start)), 'why'] = 'new share, not traded before'
    x.loc[~x['isin'].isin(held_now) & last.le(end), 'why'] = 'share stopped trading'
    return x


def run(r2) -> int:
    import clean_peek
    import mf_portfolios
    import clean_writer
    real = clean_writer.read_parquet
    made: dict = {}
    clean_writer.put_parquet = lambda _r2, key, df, *a, **k: made.__setitem__(key, df)
    mf_portfolios.rebuild(r2)
    H, ch, sc = (made[mf_portfolios.CLEAN[k]] for k in ('holdings', 'changes', 'scheme_changes'))
    H, ch, sc = H[H['kind'].eq('mf')], ch[ch['house_kind'].eq('mf')], sc[sc['house_kind'].eq('mf')]
    f = real(r2, 'clean/current/market_flows.parquet')
    f = f[(f['source'] == 'sebi') & (f['segment'] == 'equity')].assign(date=lambda d: pd.to_datetime(d['date']))
    f['m'] = f['date'].dt.strftime('%Y-%m')
    months = sorted(H['month'].unique())
    avg, seen = traded(r2, months)
    px = H.groupby(['month', 'isin']).agg(v=('value_lakh', 'sum'), s=('shares_gross', 'sum'))
    px = px['v'] * 1e5 / px['s'].where(px['s'].gt(0))
    g0 = H.set_index(['month', 'amc', 'isin'])['shares_gross']
    rows, detail = [], []
    for prev, m in zip(months, months[1:]):
        x = ch[ch['month'] == m].copy()
        was_isin = x['isin_before'].fillna(x['isin'])
        x['px'] = px.reindex(pd.MultiIndex.from_arrays([[m] * len(x), x['isin']])).to_numpy()
        old = px.reindex(pd.MultiIndex.from_arrays([[prev] * len(x), was_isin])).to_numpy()
        x['px'] = x['px'].fillna(pd.Series(old, index=x.index) / x['factor'])
        now = g0.reindex(pd.MultiIndex.from_arrays([x['month'], x['amc'], x['isin']])).fillna(0).to_numpy()
        # a house that already filed the new ISIN a month early, or still files the old one, is matched on either
        was = g0.reindex(pd.MultiIndex.from_arrays([[prev] * len(x), x['amc'], was_isin])).fillna(0).to_numpy()
        x['dsh'] = now - was * x['factor']
        hb = set(H.loc[H['month'] == prev, 'isin']) | set(x.loc[x['isin_before'].notna(), 'isin'])
        x = split_gap(x, avg, seen, hb, set(H.loc[H['month'] == m, 'isin']), m)
        s = f[f['m'] == m]
        blank = [d.strftime('%d %a') for d in s.loc[s['net_cr'].isna(), 'date'].sort_values()]
        w = x.groupby('why')['cr_avg'].sum()
        z = sc[sc['month'] == m].groupby('scheme_seen')['change_cr'].sum()
        rows.append({'month': m, 'sebi': s['net_cr'].sum(), 'month_end_price': x['cr_end'].sum(), 'average_price': x['cr_avg'].sum(),
                     'new_share': w.get('new share, not traded before', 0.0), 'stopped': w.get('share stopped trading', 0.0),
                     'schemes_new': z.get('end_only', 0.0), 'schemes_gone': z.get('start_only', 0.0),
                     'houses_not_compared': sorted(set(H.loc[H['month'].eq(m), 'amc']) ^ set(H.loc[H['month'].eq(prev), 'amc']))})
        detail.append((m, prev, x, blank))
    t = pd.DataFrame(rows).set_index('month')
    t.insert(3, 'gap', t['average_price'] - t['sebi'])
    print('--- fund buying from the portfolios (filed shares) against SEBI, Rs Cr')
    print(t.drop(columns='houses_not_compared').round(0).to_string())
    print(t['houses_not_compared'].to_string())
    val = H.pivot_table(index='amc', columns='month', values='value_lakh', aggfunc='sum') / 100
    n = made.get(mf_portfolios.CLEAN['scheme_coverage'])
    print('scheme count columns:', list(n.columns) if n is not None else None)
    beyond_the_market(r2, detail)
    for m, prev, x, blank in detail:
        print(f'\n=== {m}: SEBI blank days {blank}')
        a = x.groupby(['why', 'isin']).agg(name=('name', 'first'), cr=('cr_avg', 'sum'), houses=('amc', 'nunique')).reset_index()
        for why in ('new share, not traded before', 'share stopped trading'):
            b = a[a['why'] == why].sort_values('cr', key=abs, ascending=False).head(14)
            print(f'-- {why}: ' + '; '.join(f'{r.name_} {r.cr:,.0f}' for r in b.rename(columns={'name': 'name_'}).itertuples()))
        h = x.groupby('amc')['cr_avg'].sum().to_frame('net')
        h['before'], h['after'] = val[prev].reindex(h.index), val[m].reindex(h.index)
        h['net_%'] = 100 * h['net'] / h['before']
        y = sc[sc['month'] == m].pivot_table(index='amc', columns='scheme_seen', values='change_cr', aggfunc='sum')
        k = sc[sc['month'] == m].groupby(['amc', 'scheme_seen'])['scheme_key'].nunique().unstack()
        h = h.join(y.add_prefix('cr_')).join(k.add_prefix('n_'))
        odd = h[h['net_%'].abs().gt(5) & h['net'].abs().gt(300) | h.filter(like='cr_end_only').abs().gt(1500).any(axis=1) |
                h.filter(like='cr_start_only').abs().gt(1500).any(axis=1) | h['net'].abs().gt(5000)]
        print('-- houses to look at\n' + odd.round(1).to_string())
        q = sc[(sc['month'] == m) & sc['scheme_seen'].ne('both')].groupby(['amc', 'scheme', 'scheme_seen'])['change_cr'].sum()
        print('-- largest schemes at one end only: ' + '; '.join(f'{i[0]}/{i[1][:45]}/{i[2]} {v:,.0f}' for i, v in q.sort_values(key=abs, ascending=False).head(10).items()))
    return 0
