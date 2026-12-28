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
    H['ts'] = num(H.total_shares); H['ps'] = num(H.promoter_shares); H['pp'] = num(H.promoter_pct); H = H.dropna(subset=['ts']).sort_values(['iss','q'])
    sec = read(C+'securities.parquet'); sec['iss'] = sec['isin'].astype(str).str[:7]; ciss = sec.groupby('iss').market_cap.max(); H['mcap'] = num(H.iss.map(ciss)) / 1e7
    act = pd.concat([read(C+'actions.parquet'), read(C+'bse_actions.parquet')], ignore_index=True); act['iss'] = act['isin'].astype(str).str[:7]; act['ex'] = day(act.ex_date)
    R = pd.concat([read(C+'results.parquet').assign(src='nse'), read(C+'bse_results.parquet').assign(src='bse')], ignore_index=True)
    R['pe'] = day(R.period_end); R['ys'] = day(R.ytd_start); R['pst'] = day(R.period_start); R['iss'] = R['isin'].astype(str).str[:7]; R['at'] = pd.to_datetime(R.broadcast_at, errors='coerce', utc=True, format='mixed')
    R['cons'] = R.consolidated.astype(str).str.lower().str.startswith('cons'); R['mcap'] = num(R.iss.map(ciss)) / 1e7; R['old'] = R.superseded.fillna(False).astype(bool)
    for c in ('quarter_revenue','quarter_profit','ytd_revenue','ytd_profit','quarter_profit_owners','quarter_eps_basic'): R[c+'_n'] = num(R[c]) / (1 if 'eps' in c else 1e7)
    R = R.rename(columns={'quarter_revenue_n':'rev','quarter_profit_n':'pat','ytd_revenue_n':'yrev','ytd_profit_n':'ypat','quarter_profit_owners_n':'own','quarter_eps_basic_n':'eps'}).sort_values(['iss','cons','pe','at'])
    V = R[~R.old]

    def c2():
        # price in years of profit two ways
        PX = loadp(read, keys, 'prices/daily/nse/2026-12', ['date','isin','series','close','value']); PX['iss'] = PX['isin'].astype(str).str[:7]; PX = PX.sort_values('value', ascending=False).drop_duplicates(['iss','date']).sort_values('date').groupby('iss').close.last()
        o = V.own / V.pat; base = V.own.where(o.between(.2, 1.5), V.pat); t = V.assign(base=base).drop_duplicates(['iss','cons','pe'], keep='last').groupby(['iss','cons']).tail(4)
        g = t.groupby(['iss','cons']).agg(symbol=('symbol','last'), n=('base','count'), p=('base','sum'), e=('eps','sum'), cnt=('eps','count'), a=('pe','min'), b=('pe','max'), mcap=('mcap','first'), mn=('base','min'), mx=('base','max')).reset_index(); g = g[(g.n == 4) & (g.cnt == 4) & ((g.b - g.a).dt.days < 300) & (g.p > 0) & (g.e > 0)]
        g['px'] = g.iss.map(PX); g['pe_a'] = g.mcap / g.p; g['pe_b'] = g.px / g.e; g['r'] = g.pe_a / g.pe_b; ca = act[act.purpose.isin(['split','bonus']) & (act.ex > '2025-10-01')]; g = g[g.px.notna()]; g['split'] = g.iss.isin(set(ca.iss))
        print('P/E two ways, no split', (~g.split).sum(), 'within 10%', (g.r[~g.split].between(.9, 1.11)).sum(), '25%', g.r[~g.split].between(.75, 1.33).sum())
        show('P/E by market cap / profit against price / EPS off by a third', g.sort_values('mcap', ascending=False), ((g.r < .7) | (g.r > 1.45)).where(~g.split, False).reindex(g.sort_values('mcap', ascending=False).index), ['symbol','cons','mcap','p','e','px','pe_a','pe_b','r','b'], ~g.split, 60)
    tryit(b4)

    def c1():
        k = ['iss','cons','pe']; first = R.ys.isna() | ((R.pe - R.ys).dt.days < 100); R['Y'] = R.yrev.where(~first, R.rev); R['YP'] = R.ypat.where(~first, R.pat); R['fy'] = (R.pe - pd.Timedelta(days=89)).dt.year.where((R.pe.dt.month > 3), R.pe.dt.year - 1)
        L = R[~R.old & R.rev.notna()]; O = R[R.old & R.rev.notna()]
        ix = L.drop_duplicates(k, keep='last').set_index(k)
        def score(r):   # does the row follow from its neighbours' own totals
            ok = bad = 0
            for d, late in ((-1, True), (1, False)):
                p = (r.pe + pd.offsets.QuarterEnd(d)).normalize(); key = (r.iss, r.cons, p)
                if key not in ix.index: continue
                n = ix.loc[key]
                if n.fy != r.fy: continue
                a = (r.Y - r.rev - n.Y) if late else (n.Y - n.rev - r.Y); b = abs(n.Y) + 1
                if abs(a) < .01 * b: ok += 1
                elif abs(a) > .05 * b: bad += 1
            return ok, bad
        out = []
        for r in O.itertuples():
            key = (r.iss, r.cons, r.pe)
            if key not in ix.index: continue
            n = ix.loc[key]
            if abs(n.rev / r.rev - 1) < .02 and abs(n.pat - r.pat) <= .05 * abs(r.pat) + .05 if r.rev else True: continue
            v = n.copy(); v['iss'], v['cons'], v['pe'] = key; so, sl = score(r), score(v); y = (r.iss, r.cons, r.pe + pd.DateOffset(years=1)); nx = ix.loc[y].rev if y in ix.index else np.nan
            out.append((r.symbol, r.cons, r.pe, r.mcap, r.rev, n.rev, r.pat, n.pat, so, sl, str(r.broadcast_date)[:10], str(n.broadcast_date)[:10], nx))
        T = pd.DataFrame(out, columns=['sym','cons','pe','mcap','rev_old','rev_live','pat_old','pat_live','old_ok_bad','live_ok_bad','old_on','live_on','rev_year_later']); T['gap'] = (pd.to_datetime(T.live_on) - pd.to_datetime(T.old_on)).dt.days
        print('replaced filings with other figures', len(T)); m = T.live_ok_bad.map(lambda t: t[1] > 0) & T.old_ok_bad.map(lambda t: t[0] > 0 and t[1] == 0)
        print('the replaced one follows from the year, the live one does not:', m.sum()); print(T[m].sort_values('mcap', ascending=False).to_string(index=False))
        m2 = T.gap > 200; print('replaced over 200 days later with other figures:', m2.sum()); print(T[m2].sort_values('mcap', ascending=False).to_string(index=False))
        # a filing broadcast nearly a year late whose own quarter a year on is missing
        late = L[((L['at'].dt.tz_localize(None) - L.pe).dt.days > 330) & (L.pe >= '2025-03-01')]; print('live rows broadcast 330+ days after the quarter:', len(late))
        late = late.assign(next_there=[(i, c, (p + pd.offsets.QuarterEnd(4)).normalize()) in ix.index for i, c, p in zip(late.iss, late.cons, late.pe)]); print(late.sort_values('mcap', ascending=False)[['src','symbol','cons','pe','mcap','rev','pat','broadcast_date','revision','next_there']].head(40).to_string(index=False))
        # Q1 profit against the half year less Q2
        j = []
        for r in L.itertuples():
            if r.pe.month in (9,) and r.pe.day == 30:
                kq = (r.iss, r.cons, pd.Timestamp(r.pe.year, 6, 30))
                if kq in ix.index:
                    n = ix.loc[kq]; d = r.ypat - r.pat
                    if d == d and n.pat == n.pat and abs(d - n.pat) > max(.25 * abs(d), .03 * abs(n.rev), 1) and abs(r.yrev - r.rev - n.rev) < .05 * abs(n.rev): j.append((r.symbol, r.cons, kq[2], r.mcap, n.rev, n.pat, d, n.own, n.eps, num(pd.Series([n.quarter_profit_before_tax]))[0] / 1e7, num(pd.Series([n.quarter_tax]))[0] / 1e7, r.pat, r.ypat, r.eps))
        J = pd.DataFrame(j, columns=['sym','cons','q1','mcap','rev','pat','pat_by_half','own','eps','pbt','tax','q2_pat','half_pat','q2_eps']); print('June profit against half year less September: off', len(J)); print(J.sort_values('mcap', ascending=False).head(45).to_string(index=False))
    tryit(c1)
    def c3():
        h = H.dropna(subset=['ps']).drop_duplicates(['iss','q'], keep='last').sort_values(['iss','q']); h = h[h.q.dt.is_quarter_end]; g = h.groupby('iss'); h['ps0'] = g.ps.shift(); h['ts0'] = g.ts.shift(); h['q0'] = g.q.shift(); h['pp0'] = g.pp.shift()
        h = h[(h.q - h.q0).dt.days.between(80, 100) & ((h.ts / h.ts0 - 1).abs() < .01) & (h.q >= '2025-12-31')]; h['drop'] = (h.ps0 - h.ps) / h.ts * 100
        T = read(C+'insider_trades.parquet').copy(); T['iss'] = T['isin'].astype(str).str[:7]; T['d'] = day(T.trade_date_to).fillna(day(T.trade_date_from)); T['n'] = num(T.quantity); T = T[T.side.astype(str).str.upper().eq('SELL') & T.is_primary.fillna(True).astype(bool) & T.person_role.astype(str).str.contains('promoter')]
        D = read(C+'deals.parquet').copy(); D['iss'] = D['isin'].astype(str).str[:7]; D['d'] = day(D['date']); D['n'] = num(D.quantity); Dp = D[D.side.eq('SELL') & D.client_is_promoter.fillna(False).astype(bool)]
        A = pd.concat([read(C+'sast.parquet'), read(C+'bse_sast.parquet')], ignore_index=True); A['iss'] = A['isin'].astype(str).str[:7]; A['d'] = day(A.transaction_date).fillna(day(A.trade_date_to)); A['n'] = num(A.shares_sold)
        X = read(C+'depository_trades.parquet').copy(); X['iss'] = X['isin'].astype(str).str[:7]; X['d'] = day(X.trade_date); X['n'] = num(X.shares); X = X[X.side.eq('SELL')]
        def tot(F, i, a, b): 
            f = F[(F.iss == i) & (F.d > a) & (F.d <= b)]; return f.n.sum()
        rows = []
        for r in h[h['drop'] > 1].itertuples():
            sold = r.ps0 - r.ps; a, b, c, d, e = tot(T, r.iss, r.q0, r.q), tot(Dp, r.iss, r.q0, r.q), tot(A[A.n > 0], r.iss, r.q0, r.q), tot(X, r.iss, r.q0, r.q), tot(D[D.side.eq('SELL') & ~D.client_is_market_maker.fillna(False).astype(bool)], r.iss, r.q0, r.q)
            rows.append((r.src, r.symbol, r.mcap, r.q, r.pp0, r.pp, r.drop, sold / 1e6, a / 1e6, b / 1e6, c / 1e6, d / 1e6, e / 1e6))
        Z = pd.DataFrame(rows, columns=['src','sym','mcap','q','before','after','drop','sold_m','insider_m','deals_promoter_m','sast_m','depository_m','deals_all_m']); mx = Z[['insider_m','deals_promoter_m','sast_m','depository_m']].max(axis=1); Z['cover'] = mx / Z.sold_m
        print('promoter falls over 1 point, flat share count:', len(Z), 'found at least 80% in one of our tables', (Z.cover > .8).sum(), 'under 20%', (Z.cover < .2).sum()); n = Z.src.eq('nse'); print('NSE', n.sum(), (Z.cover[n] > .8).sum(), (Z.cover[n] < .2).sum()); print(Z.groupby('q').cover.agg(['size', lambda s: (s < .2).sum()]).to_string())
        print(Z[(Z.cover < .5) & (Z.mcap > 300)].sort_values('mcap', ascending=False).head(60).to_string(index=False))
    tryit(c3)
    def c4():
        P = pd.concat([read(C+'public_holders.parquet'), read(C+'bse_public_holders.parquet')], ignore_index=True); P['iss'] = P['isin'].astype(str).str[:7]; P['q'] = day(P.quarter_end); P = P[P.q.dt.is_quarter_end]; P['n'] = num(P.shares); nz = lambda s: s.astype(str).str.lower().str.replace('limited|ltd|private|pvt|[^a-z0-9]', '', regex=True)
        P['k'] = nz(P.holder_name_filed); g = P.groupby(['iss','k','q']).agg(n=('n','sum'), ty=('type','first'), symbol=('symbol','first')).reset_index(); g['q1'] = g.q + pd.offsets.QuarterEnd(1); m = g.merge(g[['iss','k','q','n']].rename(columns={'q':'q1','n':'n1'}), on=['iss','k','q1'])
        t = H.drop_duplicates(['iss','q'])[['iss','q','ts']]; m = m.merge(t, on=['iss','q']).merge(t.rename(columns={'q':'q1','ts':'ts1'}), on=['iss','q1']); m = m[(m.ts1 / m.ts - 1).abs() < .1]
        D = read(C+'deals.parquet').copy(); D['iss'] = D['isin'].astype(str).str[:7]; D['d'] = day(D['date']); D['k'] = nz(D.client_name); D['s'] = num(D.quantity) * D.side.map({'BUY': 1, 'SELL': -1}); D['q1'] = (D.d + pd.offsets.QuarterEnd(0)).dt.normalize(); s = D[D.is_primary].groupby(['iss','k','q1']).agg(net=('s','sum'), legs=('s','size'), first=('d','min')).reset_index()
        x = m.merge(s, on=['iss','k','q1']); x['chg'] = x.n1 - x.n; x['gap'] = (x.chg - x.net) / x.ts1 * 100; big = (x.net.abs() / x.ts1 > .005)
        print('named holders with a big deal in the quarter', big.sum(), 'change equals the deals within .1% of the company', (big & (x.gap.abs() < .1)).sum(), 'opposite sign', (big & (x.chg * x.net < 0)).sum()); y = x[big & ((x.gap.abs() > .5) & (x.chg * x.net <= 0))]; print(y.assign(net_pc=y.net / y.ts1 * 100, chg_pc=y.chg / y.ts1 * 100).sort_values('gap', key=lambda v: -v.abs())[['symbol','ty','q1','n','n1','chg_pc','net_pc','gap','legs','first']].head(40).to_string(index=False))
    tryit(c4)
    tryit(c2)
