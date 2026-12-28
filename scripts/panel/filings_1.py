"""Filings auditor, question set 1: insider rows against the depositories, traded volume, share counts, and themselves. No names printed."""
import traceback
import numpy as np
import pandas as pd

N = lambda s: pd.to_numeric(s, errors='coerce').astype(float)
D = lambda s: pd.to_datetime(s, errors='coerce', format='mixed').dt.tz_localize(None).dt.normalize()


def show(d, n=40):
    print(d.head(n).to_string(index=False) if len(d) else '  (none)')


def run(read, keys):
    T = read('clean/current/insider_trades.parquet').copy()
    X = read('clean/current/depository_trades.parquet').copy()
    X['iss'] = X['isin'].astype(str).str[:7]; X['d'] = D(X['trade_date']); X['q'] = N(X['shares']); X['id'] = X['holder_id'].astype(str)
    T['iss'] = T['isin'].astype(str).str[:7]; T['a'] = D(T['trade_date_from']); T['b'] = D(T['trade_date_to']); T['q'] = N(T['quantity']); T['v'] = N(T['value'])
    T['hb'], T['ha'], T['px'], T['pub'] = N(T['holding_before']), N(T['holding_after']), N(T['price']), D(T['broadcast_date'])
    T['id'] = T['person_id'].astype(str); T['a'] = T['a'].fillna(T['b']); T['cr'] = (T['v'] / 1e7).round(2)
    T['is_market'] = T['is_market'].astype(bool); T['is_primary'] = T['is_primary'].astype(bool)
    P = T[T['is_primary']].copy()
    base = ['symbol', 'a', 'b', 'pub', 'side', 'kind', 'person_role', 'q', 'cr', 'px', 'hb', 'ha', 'exchange', 'app_id']
    sc = {i: k + 1 for k, i in enumerate(sorted(set(T['id']) | set(X['id'])))}
    P['who'] = P['id'].map(sc); X['who'] = X['id'].map(sc)
    S = pd.concat([read('clean/current/shareholding.parquet'), read('clean/current/bse_shareholding.parquet')], ignore_index=True)
    S['iss'], S['qe'], S['tot'] = S['isin'].astype(str).str[:7], D(S['quarter_end']), N(S['total_shares'])
    st = S[S['tot'] > 0].sort_values('qe')
    print('tables', len(T), len(P), len(X), 'market primary', int(P['is_market'].sum()))
    print('routes x type', X.groupby('route')['type_filed'].agg(lambda s: dict(s.value_counts().head(8))).to_string())
    print('T cols dtypes ok; roles', P['person_role'].value_counts().to_dict(), 'kinds', P['kind'].value_counts().to_dict())

    def t1():
        print('\n=== 1. filed trade against the depository, same company, same holder id, same shares, within 7 days')
        E = P[P['side'].notna() & (P['q'] > 0)].reset_index(names='k')
        m = E.merge(X[['iss', 'id', 'd', 'q', 'side', 'route', 'shares_before', 'shares_after', 'pct_after', 'made_public', 'type_filed']], on=['iss', 'id'], suffixes=('', '_x'))
        m = m[((m['q'] - m['q_x']).abs() <= 1) & (m['d'] >= m['a'] - pd.Timedelta(days=7)) & (m['d'] <= m['b'] + pd.Timedelta(days=7))]
        m['same'] = m['side'].eq(m['side_x']); m['gap'] = (m['d'] - m['b']).abs().dt.days
        m = m.sort_values(['same', 'gap'], ascending=[False, True]).drop_duplicates('k')
        print('filed rows', len(E), 'matched', len(m), 'same side', int(m['same'].sum()))
        print('OPPOSITE SIDE'); show(m[~m['same']].sort_values('v', ascending=False)[base + ['who', 'd', 'side_x', 'route', 'shares_before', 'shares_after']], 40)
        ok = m[m['same']]
        print(pd.crosstab(ok['kind'], ok['route']).to_string())
        mk = ok[ok['is_market']]
        print('FILED MARKET, depository says otherwise', len(mk), int(mk['route'].ne('market').sum()))
        show(mk[mk['route'].ne('market')].sort_values('v', ascending=False)[base + ['who', 'd', 'type_filed', 'price_check']], 60)
        nm = ok[~ok['is_market'] & ok['route'].eq('market')]
        print('FILED NOT MARKET, depository says market', len(nm)); show(nm.sort_values('v', ascending=False)[base + ['who', 'd', 'mode_raw', 'marks']], 60)
        h = ok[(ok['ha'] > 0) & (N(ok['shares_after']) > 0)]
        off = (h['ha'] / N(h['shares_after']) - 1).abs() > .02
        print('holding after: filed against depository', len(h), 'off by >2%', int(off.sum()), ' 10x', int(((h['ha'] / N(h['shares_after'])).pipe(lambda r: (r > 5) | (r < .2))).sum()))
        show(h[off & h['is_market']].sort_values('v', ascending=False)[base + ['shares_before', 'shares_after']], 15)

    def t2():
        print('\n=== 2. person totals: filed market buying and selling against the depository, people the depository follows')
        ids = set(zip(X['iss'], X['id']))
        E = P[P['is_market'] & (P['q'] > 0)]
        E = E[[k in ids for k in zip(E['iss'], E['id'])]]
        last = X['d'].max()
        E = E[E['b'] <= last - pd.Timedelta(days=3)]
        f = E.groupby(['iss', 'id', 'side']).agg(filed=('q', 'sum'), cr=('v', 'sum'), n=('q', 'size'), symbol=('symbol', 'first'), first=('a', 'min'), last=('b', 'max')).reset_index()
        for w, sel in (('market', X['route'].eq('market')), ('all', X['route'].notna())):
            f = f.merge(X[sel].groupby(['iss', 'id', 'side'])['q'].sum().rename('dep_' + w).reset_index(), on=['iss', 'id', 'side'], how='left')
        f = f.fillna({'dep_market': 0, 'dep_all': 0}); f['cr'] = (f['cr'] / 1e7).round(2)
        f['r'] = f['filed'] / f['dep_market'].where(f['dep_market'] > 0)
        print('person-sides', len(f), 'within 2%', int(f['r'].between(.98, 1.02).sum()), 'filed more', int((f['r'] > 1.02).sum()), 'filed less', int((f['r'] < .98).sum()), 'none at depository', int(f['dep_market'].eq(0).sum()))
        f['xs_cr'] = ((f['filed'] - f['dep_market']) / f['filed'] * f['cr']).round(2); f['who'] = f['id'].map(sc)
        print('filed MORE than moved, by excess'); show(f[f['xs_cr'] > 0].sort_values('xs_cr', ascending=False)[['symbol', 'who', 'side', 'n', 'first', 'last', 'filed', 'dep_market', 'dep_all', 'cr', 'xs_cr', 'r']], 70)

    def t3():
        print('\n=== 3. depository market trades by promoters with no filing at all by anyone in the company, that side, near')
        px = P[P['px'] > 0].groupby('iss')['px'].median()
        d = X[X['is_promoter'].astype(bool) & X['route'].eq('market')].copy()
        pr = read('artifacts/company_snapshot.parquet')
        pc = next((c for c in ('price', 'close', 'last_close', 'ltp') if c in pr.columns), None)
        print('snapshot cols', list(pr.columns)[:40])
        last = pr.assign(iss=pr['isin'].astype(str).str[:7]).drop_duplicates('iss').set_index('iss')[pc] if pc else px
        d['est'] = d['q'] * d['iss'].map(N(last)).fillna(d['iss'].map(px)) / 1e7
        g = d.groupby(['iss', 'symbol', 'side', 'id']).agg(q=('q', 'sum'), est=('est', 'sum'), n=('q', 'size'), first=('d', 'min'), last=('d', 'max'), pct=('pct_of_company', 'sum')).reset_index()
        any_ = P[P['side'].notna()].groupby(['iss', 'side'])['q'].sum()
        g['filed_company'] = [any_.get(k, 0) for k in zip(g['iss'], g['side'])]
        z = g[g['filed_company'] < g['q'] * .1]
        print('holder-sides', len(g), 'company filed under a tenth', len(z), 'est Cr', z['est'].sum().round(0))
        show(z[z['side'].eq('BUY')].sort_values('est', ascending=False).drop(columns=['iss', 'id']).round(2), 40); print('SELL'); show(z[z['side'].eq('SELL')].sort_values('est', ascending=False).drop(columns=['iss', 'id']).round(2), 40)

    def t4():
        print('\n=== 4. a trade larger than everything the market traded those days')
        fr = []
        for k in keys('prices/daily/'):
            if k.endswith('.parquet') and k[-15:-8] >= '2025-10':
                p = read(k); p = p.assign(d=D(p['date']), vol=N(p['volume']), iss=p['isin'].astype(str).str[:7], c7=p['isin'].astype(str).str[7:9])
                fr.append(p[p['c7'].eq('01')].groupby(['iss', 'd'])['vol'].sum().reset_index())
        V = pd.concat(fr).groupby(['iss', 'd'])['vol'].sum().reset_index().sort_values(['iss', 'd'])
        V['cum'] = V.groupby('iss')['vol'].cumsum()
        by = {i: (g['d'].to_numpy(), g['cum'].to_numpy()) for i, g in V.groupby('iss')}
        print('price days to', V['d'].max())
        def vol(i, a, b):
            if i not in by or pd.isna(a) or pd.isna(b): return np.nan
            x, c = by[i]; l, r = np.searchsorted(x, np.datetime64(a), 'left'), np.searchsorted(x, np.datetime64(b), 'right')
            return (c[r - 1] if r else 0) - (c[l - 1] if l else 0)
        M = P[P['is_market'] & (P['q'] > 0) & (P['b'] <= V['d'].max())].copy()
        M['vol'] = [vol(i, a, b) for i, a, b in zip(M['iss'], M['a'], M['b'])]
        M['vol3'] = [vol(i, a - pd.Timedelta(days=4), b + pd.Timedelta(days=4)) for i, a, b in zip(M['iss'], M['a'], M['b'])]
        DL = read('clean/current/deals.parquet'); DL = DL.assign(iss=DL['isin'].astype(str).str[:7], d=D(DL['date']))
        big = set(zip(DL['iss'], DL['d']))
        M['deal'] = [any((i, x) in big for x in pd.date_range(a, min(b, a + pd.Timedelta(days=10)))) for i, a, b in zip(M['iss'], M['a'], M['b'])]
        t = M['vol'].notna(); over = M['q'] > M['vol'] * 1.001
        print('market rows tested', int(t.sum()), 'larger than the volume', int((t & over).sum()), 'also of the days around', int((M['q'] > M['vol3'] * 1.001).sum()))
        show(M[t & over].sort_values('v', ascending=False)[base + ['who', 'vol', 'vol3', 'deal', 'price_check']], 80)
        print('by price_check', M['price_check'].value_counts().to_dict())
        u = M[~M['price_check'].isin(['inside', 'below', 'above'])]
        print('unchecked prices, largest'); show(u.sort_values('v', ascending=False)[base + ['who', 'vol', 'price_check']], 40)

    def t5():
        print('\n=== 5. double counting inside one person: one row equal to the sum of others within its dates')
        M = P[(P['q'] > 0) & P['side'].notna()].copy(); out = []
        for (i, w, s), g in M.groupby(['iss', 'id', 'side']):
            if len(g) < 3: continue
            g = g.reset_index(names='k')
            for r in g.itertuples():
                o = g[(g['k'] != r.k) & (g['a'] >= r.a) & (g['b'] <= r.b)]
                if len(o) >= 2 and abs(o['q'].sum() - r.q) <= max(1, r.q * .001) and len(o) < 200:
                    out.append(r.k)
        print('rows', len(out)); show(M.loc[out].sort_values('v', ascending=False)[base + ['who']], 40)
        print('same person, side, shares, holding before and after, other dates or value')
        k = ['iss', 'id', 'side', 'q', 'hb', 'ha']
        Z = M[(M['hb'].notna()) & (M['ha'].notna()) & (M['hb'] + M['ha'] > 0)]
        z = Z[Z.duplicated(k, keep=False)].sort_values(['v'], ascending=False)
        z = z.assign(g=z.groupby(k).ngroup()).sort_values(['g', 'pub'])
        print('groups', z['g'].nunique(), 'market rows', int(z['is_market'].sum()), 'Cr', round(z['v'].sum() / 1e7))
        top = z[z['is_market']].groupby('g')['v'].max().sort_values(ascending=False).index[:35]
        show(z[z['g'].isin(top)][['g'] + base + ['who']], 90)
        print('same person, side, both holdings overlap: holding after of A within span of B (steps inside a larger row)')
        out = []
        for (i, w, s), g in M[M['is_market'] & M['hb'].notna() & M['ha'].notna()].groupby(['iss', 'id', 'side']):
            if len(g) < 2: continue
            g = g.reset_index(names='k'); lo, hi = g[['hb', 'ha']].min(axis=1).to_numpy(), g[['hb', 'ha']].max(axis=1).to_numpy()
            for j in range(len(g)):
                ins = (lo >= lo[j]) & (hi <= hi[j]) & (np.arange(len(g)) != j) & ((hi - lo) < (hi[j] - lo[j])) & (hi > lo)
                near = (g['a'] >= g.at[j, 'a'] - pd.Timedelta(days=15)).to_numpy() & (g['b'] <= g.at[j, 'b'] + pd.Timedelta(days=15)).to_numpy()
                if (ins & near).any(): out.append((g.at[j, 'k'], [g.at[x, 'k'] for x in np.flatnonzero(ins & near)]))
        print('larger rows holding smaller ones', len(out)); out.sort(key=lambda o: -M.at[o[0], 'v'])
        for a, b in out[:25]:
            show(M.loc[[a] + b[:4]][base + ['who']]); print('  --')
        print('two people, one trade: same company, side, shares, both holdings and dates')
        k = ['iss', 'side', 'q', 'hb', 'ha', 'b']
        z = M[(M['hb'] > 0) & M['is_market'] & M['ha'].notna()]; z = z[z.duplicated(k, keep=False)].sort_values(['v', 'iss', 'q'], ascending=False); print(len(z)); show(z[base + ['who']], 40)

    def t6():
        print('\n=== 6. % of company from shares in issue against pct_of_mcap')
        M = P[P['is_market'] & (P['q'] > 0) & (N(P['pct_of_mcap']) > 0)].copy().sort_values('b')
        s = st[['iss', 'qe', 'tot']].drop_duplicates(['iss', 'qe'], keep='last')
        M = pd.merge_asof(M.dropna(subset=['b']), s, left_on='b', right_on='qe', by='iss', direction='nearest')
        M['own'] = M['q'] / M['tot'] * 100; r = N(M['pct_of_mcap']) / M['own']
        M['pm'] = N(M['pct_of_mcap'])
        t = M['own'].notna(); bad = t & ~r.between(.8, 1.25)
        print('tested', int(t.sum()), 'off by over 25%', int(bad.sum())); M['r'] = r.round(3)
        show(M[bad & ((M['own'] > .05) | (M['pm'] > .05))].sort_values('v', ascending=False)[['symbol', 'b', 'side', 'q', 'cr', 'px', 'pm', 'own', 'r', 'qe', 'tot', 'market_cap_basis']], 60)
        hold = M['ha'] / M['tot'] * 100
        print('holding after over 75% of the company or more than exists', int((hold > 75).sum())); show(M.assign(h=hold)[hold > 90][['symbol', 'b', 'side', 'q', 'cr', 'hb', 'ha', 'h', 'tot']], 20)

    for f in (t1, t2, t3, t4, t5, t6):
        try:
            f()
        except Exception:
            traceback.print_exc()
            print('ERR', traceback.format_exc()[-600:])
