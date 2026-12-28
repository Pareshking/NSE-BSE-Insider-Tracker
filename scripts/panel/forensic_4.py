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
    def b1():
        P = pd.concat([read(C+'public_holders.parquet'), read(C+'bse_public_holders.parquet')], ignore_index=True)
        P['iss'] = P['isin'].astype(str).str[:7]; P['q'] = day(P.quarter_end); P['n'] = num(P.shares); P['p'] = num(P.pct_of_company)
        g = P.groupby(['iss','isin','q','holder_key'], as_index=False).agg(symbol=('symbol','first'), type=('type','first'), n=('n','sum'), p=('p','sum'))
        qs = g[['isin','q']].drop_duplicates().sort_values(['isin','q']); qs['r'] = qs.groupby('isin').cumcount(ascending=False)
        a = g.merge(qs[qs.r == 0][['isin','q']]); b = g.merge(qs[qs.r == 1][['isin','q']])
        x = a.merge(b[['isin','holder_key','q','n','p']], on=['isin','holder_key'], suffixes=('','0'))
        t = H.drop_duplicates(['iss','q'], keep='last')[['iss','q','ts']]; x = x.merge(t, on=['iss','q'], how='left').merge(t.rename(columns={'q':'q0','ts':'ts0'}), on=['iss','q0'], how='left'); x['k'] = x.ts / x.ts0; x['r'] = x.n / x.n0; x['mcap'] = num(x.iss.map(ciss)) / 1e7
        print('holders on both lists', len(x), 'companies', x.iss.nunique()); print('page says Added:', (x.n > x.n0).sum(), 'Cut:', (x.n < x.n0).sum())
        sp = (x.k > 1.2) | (x.k < .8); fl = sp & ((x.p - x.p0).abs() < .15) & ((x.r / x.k - 1).abs() < .03)
        print('holder shares moved only by a split or bonus:', fl.sum(), 'rows', x[fl].iss.nunique(), 'companies, NSE', x[fl & ~x.symbol.astype(str).str.isdigit()].iss.nunique())
        z = x.assign(shown_added=x.n - x.n0)
        show('page shows Added while the share of the company is unchanged', z.sort_values('mcap', ascending=False), fl.reindex(z.sort_values('mcap', ascending=False).index), ['symbol','mcap','q0','q','type','n0','n','shown_added','p0','p','k'], sp, 45)
        w = (x.n > x.n0) & (x.p < x.p0 - .05) & sp; print('shown Added though its share of the company FELL, in a split/bonus:', w.sum()); print(z[w].sort_values('mcap', ascending=False)[['symbol','mcap','q0','q','type','n0','n','p0','p','k']].head(15).to_string(index=False))
        w2 = (x.n > x.n0 * 1.001) & (x.p < x.p0 - .05) & ~sp; print('Added in shares, fell in share of company, no split (new shares issued)', w2.sum())
    tryit(b1)
    def b2():
        h = H.copy(); g = h.groupby('iss'); h['ts0'] = g.ts.shift(); h['ps0'] = g.ps.shift(); h['pp0'] = g.pp.shift(); h['q0'] = g.q.shift(); h['k'] = h.ts / h.ts0; h['rp'] = h.ps / h.ps0
        ss = act[act.purpose.astype(str).isin(['split','bonus'])]; d = ss.groupby('iss').ex.apply(list).to_dict(); h['ca'] = [any(q0 - pd.Timedelta(days=60) <= e <= q + pd.Timedelta(days=60) for e in d.get(i, []) if e == e) if q0 == q0 else False for i, q0, q in zip(h.iss, h.q0, h.q)]
        rat = ss.groupby('iss').ratio.apply(lambda s: ';'.join(sorted(set(map(str, s))))).to_dict(); h['ratio'] = h.iss.map(rat); h['last'] = ~h.duplicated('iss', keep='last')
        bad = ((h.k > 1.4) | (h.k < .7)) & ((h.rp - 1).abs() < .02) & (h.pp0 > .5)
        show('share count x1.4+ but promoters\' shares left as they were', h.sort_values('q', ascending=False), bad.reindex(h.sort_values('q', ascending=False).index), ['src','symbol','mcap','q0','q','ts0','ts','ps0','ps','pp0','pp','ca','ratio','last'], None, 45)
        bad = h.ca & h.k.gt(1.4) & h.rp.notna() & ((h.rp / h.k) < .5)
        show('split or bonus quarter, promoters\' shares do not follow', h.sort_values('q', ascending=False), bad.reindex(h.sort_values('q', ascending=False).index), ['src','symbol','mcap','q0','q','ts0','ts','ps0','ps','pp0','pp','ratio','last'], None, 20)
        # the kinds swap in the latest quarter
        L = h[h['last']].copy(); hh = num(h.hni_pct).groupby(h.iss).diff(); rr = num(h.retail_pct).groupby(h.iss).diff(); L['dh'] = hh; L['dr'] = rr; L['hni'] = num(L.hni_pct); L['ret'] = num(L.retail_pct)
        show('latest filing: large and small individuals swap over 8 points', L.sort_values('mcap', ascending=False), ((L.dh.abs() > 8) & (L.dr.abs() > 8) & (L.dh * L.dr < 0)).reindex(L.sort_values('mcap', ascending=False).index), ['src','symbol','mcap','q0','q','dh','dr','hni','ret'], None, 30)
        L['dp'] = L.pp - L.pp0; show('latest filing: promoters move over 5 points, company over 500 Cr', L.sort_values('mcap', ascending=False), ((L.dp.abs() > 5) & (L.mcap > 500)).reindex(L.sort_values('mcap', ascending=False).index), ['src','symbol','mcap','q0','q','ts0','ts','ps0','ps','pp0','pp','promoter_holding_pct','no_promoter_group'], None, 50)
    tryit(b2)
    R = pd.concat([read(C+'results.parquet').assign(src='nse'), read(C+'bse_results.parquet').assign(src='bse')], ignore_index=True)
    R['pe'] = day(R.period_end); R['ys'] = day(R.ytd_start); R['pst'] = day(R.period_start); R['iss'] = R['isin'].astype(str).str[:7]; R['at'] = pd.to_datetime(R.broadcast_at, errors='coerce', utc=True, format='mixed')
    R['cons'] = R.consolidated.astype(str).str.lower().str.startswith('cons'); R['mcap'] = num(R.iss.map(ciss)) / 1e7; R['old'] = R.superseded.fillna(False).astype(bool)
    for c in ('quarter_revenue','quarter_profit','ytd_revenue','ytd_profit','quarter_profit_owners','quarter_eps_basic'): R[c+'_n'] = num(R[c]) / (1 if 'eps' in c else 1e7)
    R = R.rename(columns={'quarter_revenue_n':'rev','quarter_profit_n':'pat','ytd_revenue_n':'yrev','ytd_profit_n':'ypat','quarter_profit_owners_n':'own','quarter_eps_basic_n':'eps'}).sort_values(['iss','cons','pe','at'])
    V = R[~R.old]
    def b3():
        k = ['iss','cons','pe']; f = R[R.rev.notna()].drop_duplicates(k, keep='first').set_index(k); j = V[V.rev.notna()].merge(f[['rev','pat','at']].add_suffix('1').reset_index(), on=k); j['gap'] = (j['at'] - j.at1).dt.days
        d = (j.gap > 0) & ((j.rev / j.rev1 - 1).abs() > .05); print('periods filed more than once', (j.gap > 0).sum(), 'sales differ over 5% from the first filing', d.sum())
        # does the live figure belong to another period
        o = V[['iss','cons','pe','rev','pat']].rename(columns={'pe':'pe2'}); m = j.merge(o, on=['iss','cons'], suffixes=('','2')); m = m[(m.pe != m.pe2) & (m.rev > .5) & ((m.rev / m.rev2 - 1).abs() < 1e-5) & ((m.pat - m.pat2).abs() < 1e-4)]
        print('live figures are another quarter\'s:', len(m)); print(m.sort_values(['mcap'], ascending=False)[['symbol','cons','pe','pe2','mcap','rev','pat','rev1','pat1','gap','broadcast_date']].head(40).to_string(index=False))
        show('live filing differs over 5% from the first one', j.sort_values('mcap', ascending=False), d.reindex(j.sort_values('mcap', ascending=False).index), ['src','symbol','cons','pe','mcap','rev1','rev','pat1','pat','gap','yrev','revision'], j.gap > 0, 70)
        for s in ('TAJGVK','VENKEYS','RAJESHEXPO','VIKASLIFE'):
            print(R[R.symbol.eq(s)][['symbol','cons','pe','pst','ys','rev','pat','yrev','ypat','old','broadcast_date','revision']].to_string(index=False))
    tryit(b3)
    def b4():
        ln = (V.pe - V.pst).dt.days; m = (ln > 100) & V.rev.notna(); print('period over 100 days: filings', (ln > 100).sum(), 'with a quarter figure', m.sum(), 'derived', (m & V.quarter_derived.fillna(False).astype(bool)).sum())
        x = V[m & ~V.quarter_derived.fillna(False).astype(bool)].assign(days=ln); print(x.days.value_counts().head(8).to_dict()); print(x.sort_values('mcap', ascending=False)[['src','symbol','cons','pst','pe','ys','mcap','rev','yrev','pat','ypat','broadcast_date']].head(30).to_string(index=False))
        # price in years of profit two ways
        PX = loadp(read, keys, 'prices/daily/nse/2026-12', ['date','isin','series','close','value']); PX['iss'] = PX['isin'].astype(str).str[:7]; PX = PX.sort_values('value', ascending=False).drop_duplicates(['iss','date']).sort_values('date').groupby('iss').close.last()
        o = V.own / V.pat; base = V.own.where(o.between(.2, 1.5), V.pat); t = V.assign(base=base).drop_duplicates(['iss','cons','pe'], keep='last').groupby(['iss','cons']).tail(4)
        g = t.groupby(['iss','cons']).agg(symbol=('symbol','last'), n=('base','count'), p=('base','sum'), e=('eps','sum'), ne=('eps','count'), a=('pe','min'), b=('pe','max'), mcap=('mcap','first'), mn=('base','min'), mx=('base','max')).reset_index(); g = g[(g.n == 4) & (g.ne == 4) & ((g.b - g.a).dt.days < 300) & (g.p > 0) & (g.e > 0)]
        g['px'] = g.iss.map(PX); g['pe_a'] = g.mcap / g.p; g['pe_b'] = g.px / g.e; g['r'] = g.pe_a / g.pe_b; ca = act[act.purpose.isin(['split','bonus']) & (act.ex > '2025-10-01')]; g = g[g.px.notna()]; g['split'] = g.iss.isin(set(ca.iss))
        print('P/E two ways, no split', (~g.split).sum(), 'within 10%', (g.r[~g.split].between(.9, 1.11)).sum(), '25%', g.r[~g.split].between(.75, 1.33).sum())
        show('P/E by market cap / profit against price / EPS off by a third', g.sort_values('mcap', ascending=False), ((g.r < .7) | (g.r > 1.45)).where(~g.split, False).reindex(g.sort_values('mcap', ascending=False).index), ['symbol','cons','mcap','p','e','px','pe_a','pe_b','r','b'], ~g.split, 60)
    tryit(b4)
    def b5():
        D = read(C+'depository_trades.parquet'); D['iss'] = D['isin'].astype(str).str[:7]; D['d'] = day(D.trade_date); D['n'] = num(D.shares)
        for s in ('SGMART','INDOBORAX','BLISSGVS','SAMMAANCAP','KRONOX','EPL','KFINTECH','RBA','LCCINFOTEC','OSIAHYPER','GLAND','HESTERBIO','FILATFASH'):
            h = H[H.symbol.eq(s)]; i = h.iss.iloc[0]; print('\n', s, ' '.join(f'{q:%d%b%y}:{p:.2f}%/{n/1e6:.2f}m/{t/1e6:.1f}m' for q, p, n, t in zip(h.q, h.pp, h.ps, h.ts)))
            x = D[(D.iss == i)]; print(x.assign(m=x.d.dt.to_period('Q')).groupby(['m','is_promoter','side','route']).n.agg(['sum','size']).tail(14).to_string())
    tryit(b5)
    def b6():
        D = read(C+'deals.parquet').copy(); D['d'] = day(D['date']); D['q'] = num(D.quantity); D['v'] = num(D.value) / 1e7
        for ex, sy, dt, miss in (('nse','LENSKART','2026-05-08',0),('nse','CPPLUS','2026-11-11',702481),('nse','ATHERENERG','2025-11-13',0),('nse','MEESHO','2026-09-03',760000),('nse','PAYTM','2026-08-18',81428),('nse','BLACKBUCK','2025-11-18',148581),('nse','SCHAEFFLER','2026-11-26',0),('bse','500875','2026-10-08',7520885),('bse','532424','2026-09-24',852500),('bse','544603','2026-12-10',0),('bse','544600','2026-12-02',0)):
            g = D[(D.exchange == ex) & (D.symbol == sy) & (D.d == dt) & D.feeds.astype(str).str.contains('block')]; b, s = g.q[g.side.eq('BUY')].sum(), g.q[g.side.eq('SELL')].sum(); print('\n', ex, sy, dt, 'bought', b, 'sold', s, 'gap', b - s); sd = 'BUY' if b < s else 'SELL'
            print(g[g.side.eq(sd)].sort_values('q', ascending=False)[['side','client_type','trades','q','price','v','pct_of_mcap','feeds']].head(9).to_string(index=False))
        T = D[D.feeds.astype(str).str.contains('block')]; gg = T.groupby(['exchange','symbol','d']); b = T.q.where(T.side.eq('BUY'), 0).groupby([T.exchange, T.symbol, T.d]).sum(); s = T.q.where(T.side.eq('SELL'), 0).groupby([T.exchange, T.symbol, T.d]).sum(); print('days', len(b), 'balanced', ((b - s).abs() <= .001 * np.maximum(b, s)).groupby(level=0).agg(['sum','size']).to_string())
    tryit(b6)
