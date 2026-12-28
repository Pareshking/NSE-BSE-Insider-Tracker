import pandas as pd, numpy as np, re
C = 'clean/current/'
def num(s): return pd.to_numeric(s, errors='coerce').astype(float)
def day(s):
    d = pd.to_datetime(s, errors='coerce', format='mixed', utc=True)
    return d.dt.tz_localize(None).dt.normalize()
def far(a, b, tol, least=0.0): return ((a - b).abs() > np.maximum(tol * b.abs(), least)) & a.notna() & b.notna()
def show(name, df, bad, cols, tested=None, n=12):
    bad = pd.Series(np.asarray(bad), index=df.index).fillna(False).astype(bool)
    t = len(df) if tested is None else int(pd.Series(np.asarray(tested)).fillna(False).astype(bool).sum())
    print(f'\n## {name}: {int(bad.sum())} fail of {t}')
    if bad.any():
        with pd.option_context('display.float_format', lambda v: f'{v:,.2f}', 'display.max_colwidth', 34, 'display.width', 250):
            print(df.loc[bad, list(cols)].head(n).to_string(index=False))
def loadp(read, keys, prefix, cols=None):
    o = []
    for k in keys(prefix):
        if k.endswith('.parquet'):
            d = read(k)
            o.append(d[[c for c in cols if c in d]] if cols else d)
    return pd.concat(o, ignore_index=True)
def tryit(f):
    try: f()
    except Exception as e:
        import traceback; print('ERR', f.__name__, repr(e)[:300]); print(traceback.format_exc()[-500:])
def run(read, keys):
    S = read(C+'shareholding.parquet').assign(src='nse'); B = read(C+'bse_shareholding.parquet').assign(src='bse')
    H = pd.concat([S, B], ignore_index=True); H['q'] = day(H['quarter_end']); H['iss'] = H['isin'].astype(str).str[:7]
    H['ts'] = num(H.total_shares); H = H.dropna(subset=['ts']).sort_values(['iss','q'])
    sec = read(C+'securities.parquet'); cap = sec.set_index('isin').market_cap; ciss = sec.assign(i=sec['isin'].astype(str).str[:7]).groupby('i').market_cap.max()
    PX = loadp(read, keys, 'prices/daily/', ['date','exchange','isin','series','high','low','close','volume','value'])
    PX['d'] = day(PX['date']); PX = PX[PX.d >= '2025-04-01']; PX['iss'] = PX['isin'].astype(str).str[:7]; PX['exchange'] = PX.exchange.str.lower()
    PX = PX[~PX.series.astype(str).isin(['BL','IL','RE','RE1','X1','W1'])]
    PB = PX.sort_values('value', ascending=False).drop_duplicates(['iss','d']).sort_values('d')
    def a1():
        for ex in ('nse','bse'):
            K = [k for k in keys(f'archive/canonical/{ex}/') if 'block' in k and k.endswith('.parquet')]; print(ex, len(K), K[:2])
            A = pd.concat([read(k) for k in K], ignore_index=True); print(len(A), 'cols', list(A.columns)[:60])
            A['d'] = day(A['canonical_event_date']); A['q'] = num(A.canonical_quantity); A['p'] = num(A.canonical_price); A = A[A.d >= '2025-10-08']
            if 'source' in A: print(A['source'].value_counts().to_dict())
            A['cl'] = A.canonical_client.astype(str).str.upper().str.replace('[^A-Z0-9]', '', regex=True); A = A.drop_duplicates(['canonical_symbol','d','cl','canonical_side','q','p'])
            A['s'] = A.canonical_side.astype(str).str.upper().str[0]
            out = []
            for (sy, d), g in A.groupby(['canonical_symbol','d']):
                b, s = g.q[g.s == 'B'].sum(), g.q[g.s == 'S'].sum()
                if abs(b - s) <= .0005 * max(b, s): out.append((sy, d, b, s, len(g), 'ok', 0, 0, 0)); continue
                side, gap = ('B', s - b) if b < s else ('S', b - s)
                y = g[g.s == side]; why, k = 'unexplained', 0
                for q in y.q.unique():
                    if q > 0 and abs(gap / q - round(gap / q)) < .0006 * max(1, gap / q) and 1 <= round(gap / q) <= 12: why, k = 'one row again', round(gap / q); break
                if why == 'unexplained':
                    u = list(y.q.unique())
                    for i in range(len(u)):
                        for j in range(i + 1, len(u)):
                            if abs(u[i] + u[j] - gap) < 3: why = 'two rows again'
                out.append((sy, d, b, s, len(g), why, k, gap, (gap * g.p.median()) / 1e7))
            O = pd.DataFrame(out, columns=['sym','d','bought','sold','rows','why','times','gap','gap_cr'])
            print(ex, 'block days', len(O), O.why.value_counts().to_dict()); print(O[O.why.ne('ok')].sort_values('gap_cr', ascending=False).head(40).to_string(index=False))
            pick = O[O.why.eq('one row again')].sort_values('gap_cr', ascending=False).head(5)
            for r in pick.itertuples():
                g = A[(A.canonical_symbol == r.sym) & (A.d == r.d)].copy(); m = {c: f'C{i+1}' for i, c in enumerate(g.cl.unique())}; g['client'] = g.cl.map(m)
                print(r.sym, r.d.date()); print(g[['client','s','q','p','times_seen'] if 'times_seen' in g else ['client','s','q','p']].sort_values(['s','q']).head(20).to_string(index=False))
            # the bulk row of a client against its block rows
            K = [k for k in keys(f'archive/canonical/{ex}/') if 'bulk' in k and k.endswith('.parquet')]
            U = pd.concat([read(k)[['canonical_symbol','canonical_event_date','canonical_client','canonical_side','canonical_quantity','canonical_price']] for k in K], ignore_index=True)
            U['d'] = day(U['canonical_event_date']); U = U[U.d >= '2025-10-08']; U['q'] = num(U.canonical_quantity); U['cl'] = U.canonical_client.astype(str).str.upper().str.replace('[^A-Z0-9]', '', regex=True); U['s'] = U.canonical_side.astype(str).str.upper().str[0]
            U = U.drop_duplicates(['canonical_symbol','d','cl','s','q','canonical_price']); ky = ['canonical_symbol','d','cl','s']
            z = U.groupby(ky).agg(bulk=('q','sum'), nu=('q','size')).join(A.groupby(ky).agg(block=('q','sum'), nb=('q','size'), p=('p','median')), how='inner').reset_index()
            z['r'] = z.bulk / z.block; z['gap_cr'] = (z.bulk - z.block) * z.p / 1e7
            print(ex, 'client-days in both feeds', len(z), 'equal', ((z.r - 1).abs() < .001).sum(), 'bulk larger', (z.r > 1.001).sum(), 'block larger', (z.r < .999).sum())
            print(z[(z.r - 1).abs() > .001].drop(columns='cl').sort_values('gap_cr', key=lambda s: -s.abs()).head(25).to_string(index=False))
    tryit(a1)
    def a2():
        D = read(C+'deals.parquet').copy(); D['d'] = day(D['date'])
        for ex, sy, dt in (('nse','CPPLUS','2026-11-11'),('nse','CAPINVIT','2025-12-24'),('nse','VIYASH','2026-08-26'),('bse','500227','2026-03-20'),('nse','BIOCON','2026-07-14'),('bse','532523','2026-07-14')):
            g = D[(D.exchange == ex) & (D.symbol == sy) & (D.d == dt)]; print(ex, sy, dt); print(g[['side','client_type','feeds','trades','quantity','price','value','pct_of_mcap','is_primary']].to_string(index=False))
            v = PX[(PX.exchange == ex) & (PX.iss == (g['isin'].iloc[0][:7] if len(g) else 'x')) & (PX.d == dt)]; print(v[['series','low','high','close','volume','value']].to_string(index=False))
    tryit(a2)
    R = pd.concat([read(C+'results.parquet').assign(src='nse'), read(C+'bse_results.parquet').assign(src='bse')], ignore_index=True)
    R = R[~R.superseded.fillna(False).astype(bool)].copy(); R['pe'] = day(R.period_end); R['ys'] = day(R.ytd_start); R['ps'] = day(R.period_start); R['iss'] = R['isin'].astype(str).str[:7]
    R['cons'] = R.consolidated.astype(str).str.lower().str.startswith('cons'); R['mcap'] = num(R.iss.map(ciss)) / 1e7
    for c in R.columns:
        if c.startswith(('quarter_','ytd_')) and c not in ('ytd_start','ytd_disagrees','quarter_derived'): R[c] = num(R[c])
    R = R.sort_values(['iss','cons','pe'])
    def cr(d, cs):
        d = d.copy()
        for c in cs: d[c] = d[c] / 1e7
        return d
    def r1():
        x = R[['src','iss','symbol','cons','pe','ys','ps','mcap','kind','quarter_revenue','ytd_revenue','quarter_profit','ytd_profit','quarter_derived','ytd_disagrees','figures_doubt','broadcast_date']]
        first = x.ys.isna() | ((x.pe - x.ys).dt.days < 100)
        x = x.assign(yr=x.ytd_revenue.where(~first, x.quarter_revenue), yp=x.ytd_profit.where(~first, x.quarter_profit), st=x.ys.where(~first, x.ps))
        y = x.merge(x[['iss','cons','pe','st','yr','yp']].rename(columns={'pe':'pe0','yr':'yr0','yp':'yp0'}), on=['iss','cons','st'])
        y = y[(y.pe - y.pe0).dt.days.between(80, 100)]
        y = y.sort_values('mcap', ascending=False)
        e1 = y.yr0 + y.quarter_revenue - y.yr; e2 = y.yp0 + y.quarter_profit - y.yp
        print('year sums tested', len(y), 'revenue off >5%', (e1.abs() > .05 * y.yr.abs()).sum(), 'profit off >10% of the year and >1% of revenue', ((e2.abs() > .1 * y.yp.abs()) & (e2.abs() > .01 * y.yr.abs())).sum())
        cs = ['quarter_revenue','yr','yr0','quarter_profit','yp','yp0']; z = cr(y, cs)
        show('revenue: year to date before + quarter is not year to date (15%)', z, (e1.abs() > .15 * y.yr.abs()) & (y.yr > 1e8), ['symbol','cons','pe','mcap']+cs+['broadcast_date'], None, 60)
        show('profit: same, gap over 25% of the year and 3% of revenue, mcap over 300 Cr, revenue adds up', z, (e2.abs() > .25 * y.yp.abs()) & (e2.abs() > .03 * y.yr.abs()) & (y.mcap > 300) & (e1.abs() < .05 * y.yr.abs()), ['symbol','cons','pe','mcap']+cs+['figures_doubt'], None, 60)
    tryit(r1)
    def r2():
        x = R[R.pe.notna()].sort_values('pe'); h = H[['iss','q','ts']].rename(columns={'q':'pe'}).sort_values('pe')
        x = pd.merge_asof(x, h, on='pe', by='iss', direction='nearest', tolerance=pd.Timedelta(days=100))
        base = x.quarter_profit_owners.where(x.quarter_profit_owners.notna() & x.quarter_profit_owners.ne(0), x.quarter_profit); x['base'] = base
        x['sh'] = base / x.quarter_eps_basic.where(x.quarter_eps_basic.abs() >= .3); x['r'] = x.sh / x.ts; t = x.r.notna() & x.r.gt(0)
        print('EPS shares v shareholding: tested', t.sum(), 'within 10%', x.r[t].between(.9, 1.1).sum(), '25%', x.r[t].between(.75, 1.33).sum())
        for f in (1e-7, 1e-5, 1e-3, .01, .1, 10, 100, 1000, 1e5, 1e7): print('  around x', f, (x.r[t] / f).between(.8, 1.25).sum())
        x = x.sort_values('mcap', ascending=False); z = cr(x, ['quarter_revenue','base']); z['shares_cr'] = z.ts / 1e7
        x['n_off'] = ((x.r > 5) | (x.r < .2)).groupby([x.iss, x.cons]).transform('sum')
        z['n_off'] = x.n_off
        show('profit / EPS is 5x away from the shares filed (EPS over 0.3)', z, x.r.gt(0) & ((x.r > 5) | (x.r < .2)), ['src','symbol','cons','pe','mcap','rounding','quarter_revenue','base','quarter_eps_basic','shares_cr','r','n_off','figures_doubt'], t, 70)
    tryit(r2)
    def r3():
        p = R.pivot_table(index=['iss','pe'], columns='cons', values=['quarter_revenue','quarter_profit','mcap'], aggfunc='first'); p.columns = [f'{a}_{"c" if b else "s"}' for a, b in p.columns]; p = p.reset_index().dropna(subset=['quarter_revenue_c','quarter_revenue_s'])
        sy = R.drop_duplicates('iss').set_index('iss').symbol; p['symbol'] = p.iss.map(sy); r = p.quarter_revenue_c / p.quarter_revenue_s
        z = cr(p, [c for c in p if c.startswith('quarter')]).sort_values('mcap_c', ascending=False); r = r.reindex(z.index)
        show('group sales under 60% of the company alone', z, (r < .6) & (z.quarter_revenue_s > 5), ['symbol','pe','mcap_c','quarter_revenue_c','quarter_revenue_s','quarter_profit_c','quarter_profit_s'], None, 40)
        show('group sales 50x the company alone or more', z, (r > 50) & (z.quarter_revenue_s > 1), ['symbol','pe','mcap_c','quarter_revenue_c','quarter_revenue_s','quarter_profit_c','quarter_profit_s'], None, 15)
    tryit(r3)
    def r4():
        k = ['iss','cons','quarter_revenue','quarter_profit']; x = R[(R.quarter_revenue > 1e7) & R.quarter_profit.notna()]
        g = x[x.duplicated(k, keep=False)].sort_values(['mcap','iss','cons','pe'], ascending=[False, True, True, True])
        print('one quarter\'s figures filed for two quarters:', len(g)); print(cr(g, ['quarter_revenue','quarter_profit'])[['symbol','cons','pe','mcap','quarter_revenue','quarter_profit','broadcast_date']].head(40).to_string(index=False))
        ln = (R.pe - R.ys).dt.days; m = (ln > 150) & (R.quarter_revenue > 1e7) & ((R.quarter_revenue / R.ytd_revenue - 1).abs() < .0005)
        show('quarter column equals the longer year to date', cr(R, ['quarter_revenue','ytd_revenue','quarter_profit','ytd_profit']).sort_values('mcap', ascending=False), m.reindex(R.sort_values('mcap', ascending=False).index), ['symbol','cons','pe','ys','mcap','quarter_revenue','ytd_revenue','quarter_profit','ytd_profit'], ln > 150, 40)
        ql = (R.pe - R.ps).dt.days; show('quarter column not three months long', R, (ql < 80) | (ql > 100), ['symbol','cons','ps','pe','ys','mcap'], ql.notna(), 12)
        q = R.quarter_revenue; g_ = q.groupby([R.iss, R.cons]); pr, nx = g_.shift(), g_.shift(-1); z = cr(R.assign(prev=pr, next=nx), ['quarter_revenue','prev','next','quarter_profit'])
        z = z.sort_values('mcap', ascending=False); a = (q / pr); b = (q / nx); bad = ((a > 6) & (b > 6) | (a < 1/6) & (b < 1/6)) & (pd.concat([q, pr], axis=1).max(axis=1) > 2e8)
        show('quarter sales leave 6x and come back', z, bad.reindex(z.index), ['src','symbol','cons','pe','mcap','prev','quarter_revenue','next','quarter_profit'], pr.notna() & nx.notna(), 50)
        l = R.groupby(['iss','cons']).tail(1); show('latest quarter sales 6x off the quarter before, over 20 Cr, mcap over 300', z.reindex(l.index).sort_values('mcap', ascending=False), (((a > 6) | (a < 1/6)) & (pd.concat([q, pr], axis=1).max(axis=1) > 2e8) & (R.mcap > 300)).reindex(z.reindex(l.index).sort_values('mcap', ascending=False).index), ['src','symbol','cons','pe','mcap','prev','quarter_revenue','quarter_profit'], None, 40)
        pt = R.quarter_profit_before_tax - R.quarter_tax; e = (pt - R.quarter_profit).abs(); z = cr(R, ['quarter_revenue','quarter_profit_before_tax','quarter_tax','quarter_profit','quarter_profit_owners']).sort_values('mcap', ascending=False)
        show('profit is not profit before tax less tax (over 20% and 2% of sales)', z, ((e > .2 * R.quarter_profit.abs()) & (e > .02 * R.quarter_revenue)).reindex(z.index), ['symbol','cons','pe','mcap','quarter_revenue','quarter_profit_before_tax','quarter_tax','quarter_profit','quarter_profit_owners','figures_doubt'], pt.notna(), 40)
        o = R.quarter_profit_owners / R.quarter_profit; z['o'] = o; show('owners share over 1.5x or under a fifth of the profit', z, (((o > 1.5) | (o < .2)) & (R.quarter_profit.abs() > 5e7)).reindex(z.index), ['symbol','cons','pe','mcap','quarter_profit','quarter_profit_owners','o'], o.notna(), 30)
        l = R[R.pe.eq(pd.Timestamp('2026-09-30'))].copy(); y = l.quarter_profit * 4 / 1e7 / l.mcap; z = cr(l, ['quarter_revenue','quarter_profit']); z['yield'] = y
        show('Sep 2026 profit x4 over 60% of market cap', z.sort_values('mcap', ascending=False), (y > .6).reindex(z.sort_values('mcap', ascending=False).index), ['src','symbol','cons','mcap','quarter_revenue','quarter_profit','yield','quarter_eps_basic'], None, 40)
    tryit(r4)
    def i1():
        P = read(C+'preferential.parquet'); P = P[P.stage.eq('listing')].copy(); P['ad'] = day(P.allotment_date); P['op'] = num(P.offer_price); P['n'] = num(P.shares_allotted); P['iss'] = P['isin'].astype(str).str[:7]
        x = pd.merge_asof(P.dropna(subset=['ad']).sort_values('ad'), PB[['iss','d','close']].rename(columns={'d':'ad'}), on='ad', by='iss', tolerance=pd.Timedelta(days=10)); x['r'] = x.op / x.close
        show('issue price against the close at allotment, under .35 or over 2', x.sort_values('ad', ascending=False), ((x.r < .35) | (x.r > 2)).reindex(x.sort_values('ad', ascending=False).index), ['symbol','app_id','ad','op','close','r','n','instruments','amount_raised'], x.r.notna(), 40)
        y = P.merge(P, on=['iss','n'], suffixes=('','_u')); y = y[(y.app_id.astype(str) < y.app_id_u.astype(str)) & ((y.ad - y.ad_u).abs().dt.days < 120)]
        print('two listing records, same shares, allotted within 120 days:', len(y)); print(y[['symbol','app_id','app_id_u','ad','ad_u','n','op','op_u','posted_on','posted_on_u','listing_date','listing_date_u']].head(30).to_string(index=False))
        A = read(C+'preferential_allottees.parquet'); I = read(C+'preferential.parquet'); I = I[I.stage.eq('in_principle')]
        s = A.assign(n=num(A.securities)).groupby('app_id').n.sum().rename('names'); j = I.set_index('app_id').join(s, how='inner').reset_index(); j['sp'] = num(j.securities_proposed)
        show('allottees\' securities v proposed (2%)', j, far(j.names, j.sp, .02), ['symbol','app_id','posted_on','sp','names','instruments'], None, 25)
        tot = H.groupby('iss').ts.last(); L = read(C+'preferential_lockins.parquet').copy(); L['iss'] = L['isin'].astype(str).str[:7]; L['n'] = num(L.shares); L['tot'] = L.iss.map(tot); L['e'] = day(L.expires); L['ta'] = day(L.trading_approval_date); L['ad'] = day(L.allotment_date); L['m'] = num(L.months)
        print('lock-in months', L.groupby(['basis','m']).size().to_dict(), 'no expiry', L.e.isna().sum())
        show('lock-in shares above the whole company', L, L.n > L.tot, ['symbol','app_id','ad','n','tot','m','e','period_filed'], None, 20)
        q = L.groupby(['app_id','basis']).agg(sy=('symbol','first'), n=('n','sum'), e=('e','max'), ad=('ad','first')).reset_index().merge(P[['app_id','n']].rename(columns={'n':'allotted'}), on='app_id'); q['r'] = q.n / q.allotted
        print('filed lock-in shares against shares allotted: equal', (q.r.sub(1).abs() < .01).sum(), 'more', (q.r > 1.01).sum(), 'less', (q.r < .99).sum()); print(q[q.r > 3].sort_values('r', ascending=False).head(20).to_string(index=False))
        fut = L[(L.e > '2026-12-28') & (L.e < '2027-02-28')]; print('unlocks in the next 60 days', len(fut)); print(fut.assign(pc=fut.n / fut.tot * 100).sort_values('pc', ascending=False)[['symbol','basis','ad','ta','m','n','tot','pc','e','period_filed']].head(25).to_string(index=False))
    tryit(i1)
    def i2():
        Q = read(C+'qip.parquet'); Q = Q[Q.stage.eq('listing')].copy(); Q['iss'] = Q['isin'].astype(str).str[:7]; o = []
        for r in Q.itertuples():
            rd = pd.to_datetime(r.relevant_date, errors='coerce'); g = PB[(PB.iss == r.iss)]
            if pd.isna(rd): continue
            rd = rd.tz_localize(None) if rd.tzinfo else rd; w = g[(g.d < rd) & (g.d >= rd - pd.Timedelta(days=14))]
            if len(w) < 5: continue
            a, b = w[w.d >= rd - pd.Timedelta(days=7)], w[w.d < rd - pd.Timedelta(days=7)]
            f = np.mean([np.mean([k.close.max(), k.close.min()]) for k in (a, b) if len(k)])
            t = H[(H.iss == r.iss)]; pre = t[t.q < pd.Timestamp(r.allotment_date)].ts.tail(1); post = t[t.q >= pd.Timestamp(r.allotment_date)].ts.head(1)
            o.append((r.symbol, r.app_id, rd, r.floor_price, f, num(pd.Series([r.floor_price]))[0] / f, r.issue_price, r.shares_allotted, (post.iloc[0] - pre.iloc[0]) if len(pre) and len(post) else np.nan, r.amount_raised))
        X = pd.DataFrame(o, columns=['sym','app','relevant','floor','ours','r','issue','allotted','rise','raised']); print('QIP floors rebuilt from closes', len(X), 'within 2%', (X.r.sub(1).abs() < .02).sum(), '5%', (X.r.sub(1).abs() < .05).sum())
        show('QIP floor off our own by over 5%', X, X.r.sub(1).abs() > .05, X.columns); rr = num(X.allotted) / num(X.rise); print('QIP shares against rise in count', rr.describe().to_dict()); show('QIP shares not the rise', X, (rr.sub(1).abs() > .05), X.columns, None, 40)
        B = read(C+'buybacks.parquet').copy(); B['iss'] = B['isin'].astype(str).str[:7]; B['od'] = day(B.offer_open); T = read(C+'tenders.parquet').copy(); T['iss'] = T['isin'].astype(str).str[:7]; T['od'] = day(T.offer_open)
        for n, D in (('buybacks', B), ('tenders', T)):
            x = pd.merge_asof(D.dropna(subset=['od']).sort_values('od'), PB[['iss','d','close']].rename(columns={'d':'od'}), on='od', by='iss', tolerance=pd.Timedelta(days=10)); x['tot'] = x.iss.map(H.groupby('iss').ts.last()); x['pc'] = num(x.shares_sought) / x.tot * 100; x['r'] = num(x.offer_price) / x.close; x['tt'] = num(x.shares_tendered) / num(x.shares_sought)
            c = [k for k in ('symbol','offer_type','route','od','offer_price','close','r','shares_sought','pc','tt','times_tendered') if k in x]
            show(f'{n}: price under .7 or over 1.6 of market, or over 30% of the company', x, (x.r < .7) | (x.r > 1.6) | (x.pc > (30 if n == 'tenders' else 25)) , c, x.close.notna(), 40)
            show(f'{n}: times tendered', x, far(x.tt, num(x.times_tendered), .05, .02), c)
        x = B[B.od.notna()].copy(); r = []
        for b in x.itertuples():
            t = H[H.iss == b.iss]; pre = t[t.q <= b.od].tail(1); post = t[t.q >= b.od + pd.Timedelta(days=30)].head(1)
            if len(pre) and len(post): r.append((b.symbol, b.od, b.offer_price, b.shares_sought, b.shares_tendered, pre.ts.iloc[0] - post.ts.iloc[0], pre.q.iloc[0], post.q.iloc[0]))
        X = pd.DataFrame(r, columns=['sym','open','price','sought','tendered','fall','q0','q1']); X['r'] = num(X.fall) / num(X.sought); print('buybacks v fall in share count'); print(X[(X.r - 1).abs() > .02].to_string(index=False)); print('agree', (X.r.sub(1).abs() <= .02).sum(), 'of', len(X))
        print(B[B.od.isna()][['symbol','route','offer_price','max_price','shares_sought','shares_bought','record_date','first_report','last_report','source']].to_string(index=False))
    tryit(i2)
    def f1():
        M = read(C+'market_flows.parquet').copy(); M['d'] = day(M['date']); M['net'] = num(M.net_cr); print(M.groupby(['source','segment','category']).agg(n=('d','size'), first=('d','min'), last=('d','max'), net=('net','sum')).to_string())
        F = read(C+'fpi_sector_flows.parquet').copy(); G = F[F.sector.eq('Grand Total')].copy(); G['a'] = day(G.period_start); G['b'] = day(G.fortnight_end); e = M[(M.source == 'nsdl') & (M.segment == 'equity')]
        G['nsdl'] = [e.net[(e.d >= a) & (e.d <= b)].sum() for a, b in zip(G.a, G.b)]; print(G[['a','b','net_equity_cr','nsdl','prev_net_equity_cr','auc_equity_cr']].sort_values('b').to_string(index=False))
        n = M[(M.source == 'nse') & (M.category == 'fpi')].pivot_table(index='d', columns='segment', values='net'); x = M[(M.source == 'nsdl') & (M.segment == 'equity_exchange')].set_index('d').net; ds = sorted(x.index)
        n['nsdl_next'] = [next((x[k] for k in ds if k > d), np.nan) for d in n.index]; print(n.to_string())
        for s, g in M.groupby(['source','segment','category']):
            z = g.sort_values('d'); u = (num(z.buy_cr).diff() == 0) & (num(z.sell_cr).diff() == 0) & (num(z.buy_cr) > 100)
            if u.any(): print('same figures two days running', s, u.sum(), z.d[u].dt.date.astype(str).tolist()[:8])
        sm = M[(M.source == 'sebi') & (M.segment == 'equity')]; print(sm.groupby(sm.d.dt.strftime('%Y-%m')).net.agg(['sum','count']).to_string())
    tryit(f1)
