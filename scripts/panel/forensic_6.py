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


    def d1():
        G = pd.concat([read(C+'promoter_group.parquet').assign(src='nse'), read(C+'bse_promoter_group.parquet').assign(src='bse')], ignore_index=True); G['iss'] = G['isin'].astype(str).str[:7]; G['q'] = day(G.quarter_end); G['n'] = num(G.shares)
        P = pd.concat([read(C+'public_holders.parquet'), read(C+'bse_public_holders.parquet')], ignore_index=True); P['iss'] = P['isin'].astype(str).str[:7]; P['q'] = day(P.quarter_end); P['n'] = num(P.shares)
        T = read(C+'insider_trades.parquet').copy(); T['iss'] = T['isin'].astype(str).str[:7]; T['d'] = day(T.trade_date_to).fillna(day(T.trade_date_from)); T['n'] = num(T.quantity); X = read(C+'depository_trades.parquet').copy(); X['iss'] = X['isin'].astype(str).str[:7]; X['d'] = day(X.trade_date); X['n'] = num(X.shares)
        D = read(C+'deals.parquet').copy(); D['iss'] = D['isin'].astype(str).str[:7]; D['d'] = day(D['date']); D['n'] = num(D.quantity)
        A = pd.concat([read(C+'sast.parquet'), read(C+'bse_sast.parquet')], ignore_index=True); A['iss'] = A['isin'].astype(str).str[:7]; A['d'] = day(A.transaction_date).fillna(day(A.trade_date_to))
        h = H.dropna(subset=['ps']).drop_duplicates(['iss','q'], keep='last').sort_values(['iss','q']); h = h[h.q.dt.is_quarter_end].copy(); g = h.groupby('iss'); h['ps0'] = g.ps.shift(); h['ts0'] = g.ts.shift(); h['q0'] = g.q.shift(); h = h[(h.q - h.q0).dt.days.between(80, 100) & ((h.ts / h.ts0 - 1).abs() < .01) & (h.q >= '2025-12-31')].copy(); h['fall'] = (h.ps0 - h.ps) / h.ts * 100
        rows = []
        for r in h[h.fall > 1].itertuples():
            sold = r.ps0 - r.ps; sel = lambda F, lo, hi: F[(F.iss == r.iss) & (F.d > lo) & (F.d <= hi)]
            t = sel(T, r.q0, r.q); t = t[t.side.astype(str).str.upper().eq('SELL') & t.person_role.astype(str).str.contains('promoter')].n.sum(); dp = sel(D, r.q0, r.q); dp = dp[dp.side.eq('SELL') & dp.client_is_promoter.fillna(False).astype(bool)].n.sum(); x = sel(X, r.q0, r.q); xs = x[x.side.eq('SELL')].n.sum(); a = sel(A, r.q0, r.q); as_ = num(a.shares_sold).sum()
            if max(t, dp, xs, as_) > .2 * sold: continue
            a0, a1 = G[(G.iss == r.iss) & (G.q == r.q0)].groupby('member_id').n.sum(), G[(G.iss == r.iss) & (G.q == r.q)].groupby('member_id').n.sum(); j = pd.concat([a0.rename('a'), a1.rename('b')], axis=1); gone = j.a[j.b.isna()].sum(); cut = (j.a - j.b).clip(lower=0).sum(); up = (j.b - j.a).clip(lower=0).sum() + j.b[j.a.isna()].sum()
            p0, p1 = set(P.n[(P.iss == r.iss) & (P.q == r.q0)]), set(P.n[(P.iss == r.iss) & (P.q == r.q)]); left = set(j.a[j.b.isna() | (j.b < j.a)]); w = 60
            after = sel(T, r.q, r.q + pd.Timedelta(days=w)); wide = sel(T, r.q0 - pd.Timedelta(days=w), r.q + pd.Timedelta(days=w)); wide = wide[wide.side.astype(str).str.upper().eq('SELL')].n.sum()
            rows.append((r.src, r.symbol, r.mcap, r.q, r.fall, sold / 1e6, gone / 1e6, cut / 1e6, up / 1e6, len(left & (p1 - p0)), wide / 1e6, len(a), len(x)))
        Z = pd.DataFrame(rows, columns=['src','sym','mcap','q','fall','sold_m','members_gone_m','members_cut_m','members_up_m','now_in_public_list','insider_sells_wide_m','sast_rows','dep_rows']); Z['kind'] = np.where(Z.members_gone_m >= .8 * Z.sold_m, 'member left the group', np.where(Z.members_cut_m >= .8 * Z.sold_m, 'member still there, fewer shares', 'mixed/none')); print(Z.kind.value_counts().to_dict(), Z[Z.src.eq('nse')].kind.value_counts().to_dict()); print(Z.sort_values('mcap', ascending=False).head(60).to_string(index=False))
    tryit(d1)
    def d2():
        MC = loadp(read, keys, 'marketcap/daily/nse/2026-1', ['date','symbol','series','issue_size','close','market_cap'])
        MC['d'] = day(MC['date'])
        for s in ('NDLVENTURE','GAYAPROJ','BAJAJHIND','CCAVENUE'):
            print('\n', s, H[H.symbol.eq(s)][['q','ts','pp']].to_string(index=False)); m = MC[MC.symbol.eq(s)].sort_values('d'); print(m[m.issue_size.ne(m.issue_size.shift())][['d','series','issue_size','close','market_cap']].tail(5).to_string(index=False)); print(sec[sec.nse_symbol.eq(s)][['market_cap','nse_market_cap','bse_market_cap']].to_string(index=False))
        MR = MC[MC.d.eq(MC.d.max())].drop_duplicates('symbol').set_index('symbol').issue_size; l = V[V.pe.eq(pd.Timestamp('2026-09-30')) & V.eps.abs().gt(.3)].copy(); base = l.own.where((l.own / l.pat).between(.2, 1.5), l.pat); l['esh'] = base / l.eps; l['now'] = num(l.symbol.map(MR)) / 1e7; l['r'] = l.esh / l.now
        rec = set(act[act.purpose.isin(['split','bonus']) & (act.ex > '2026-06-01')].iss); b = l.r.gt(1.25) & ~l.iss.isin(rec); l['ts_cr'] = l.iss.map(H.drop_duplicates('iss', keep='last').set_index('iss').ts) / 1e7
        show('shares behind the Sep 2026 EPS over 25% above the shares in the market cap', l.sort_values('mcap', ascending=False), b.reindex(l.sort_values('mcap', ascending=False).index), ['symbol','cons','mcap','rev','pat','eps','esh','now','ts_cr','r'], l.r.notna(), 30)
    tryit(d2)
    def d3():
        for s in ('ASTAR','538965','HGINFRA','KAYNES','AARTIPHARM','DISAQ','BHARATRAS','TECHM','HILINFRA','ZEELEARN'):
            print('\n', R[R.symbol.eq(s)][['symbol','cons','pe','pst','ys','rev','pat','own','eps','yrev','ypat','old','broadcast_date','figures_doubt']].tail(18).to_string(index=False))
        # nine months or half year that is only the quarter
        ln = (V.pe - V.ys).dt.days; ix = V.drop_duplicates(['iss','cons','pe'], keep='last').set_index(['iss','cons','pe']).sort_index(); o = []
        for r in V[(ln > 150)].itertuples():
            p = (r.pe + pd.offsets.QuarterEnd(-1)).normalize(); k = (r.iss, r.cons, p)
            if k not in ix.index or r.pe.month == 3 and False: continue
            n = ix.loc[k]; ny = n.yrev if (n.ys == n.ys and (p - n.ys).days > 100) else n.rev; np_ = n.ypat if (n.ys == n.ys and (p - n.ys).days > 100) else n.pat
            if r.pe.month == 6 or ny != ny or np_ != np_ or r.rev != r.rev or r.pat != r.pat: continue
            br = abs(r.yrev - r.rev - ny) > .1 * abs(ny) and abs(r.yrev) > 1; bp = abs(r.ypat - r.pat - np_) > max(.25 * (abs(np_) + abs(r.pat)), 1)
            nx = (r.iss, r.cons, (r.pe + pd.offsets.QuarterEnd(1)).normalize()); c = None
            if nx in ix.index and r.pe.month in (9, 12): m = ix.loc[nx]; c = (m.yrev - m.rev, m.ypat - m.pat)
            conf = c is not None and ((br and abs(c[0] - (ny + r.rev)) < .01 * abs(c[0])) or (not br and bp and abs(c[1] - (np_ + r.pat)) < .05 * abs(c[1]) + .02))
            if (br or bp) and conf: o.append((r.symbol, r.cons, r.pe, r.mcap, r.yrev, ny + r.rev, r.ypat, np_ + r.pat, c[0], c[1]))
        Q = pd.DataFrame(o, columns=['sym','cons','pe','mcap','year_sales','should_be','year_profit','profit_should_be','next_says_sales','next_says_profit']); print('\nyear to date wrong by both neighbours:', len(Q), 'companies', Q.sym.nunique()); print(Q.sort_values('mcap', ascending=False).head(45).to_string(index=False))
    tryit(d3)
    def d4():
        # the page's own function on the live table: what it says for holders of a split or bonus company
        from insiders_clean import public_holders as ph
        P = read(C+'public_holders.parquet'); 
        for s in ('TECHM','JLHL','KIRLPNU','CONCORDBIO'):
            c = ph.changes(P[P.symbol.eq(s)]); c['pct_change'] = num(c.pct_change); print(s); print(c[['type','quarter_end','prev_quarter_end','shares','prev_shares','pct_of_company','prev_pct','change','shares_change','pct_change']].head(9).to_string(index=False))
        P2 = pd.concat([P, read(C+'bse_public_holders.parquet')], ignore_index=True); c = ph.changes(P2); c['iss'] = c['isin'].astype(str).str[:7]; c['q'] = day(c.quarter_end); c['q0'] = day(c.prev_quarter_end); t = H.drop_duplicates(['iss','q'], keep='last')[['iss','q','ts']]; c = c.merge(t, on=['iss','q'], how='left').merge(t.rename(columns={'q':'q0','ts':'t0'}), on=['iss','q0'], how='left'); k = c.ts / c.t0; pc = num(c.pct_change)
        fac = act[act.purpose.isin(['split','bonus'])].groupby('iss').ex.apply(list).to_dict(); ca = pd.Series([any(a < e <= b + pd.Timedelta(days=20) for e in fac.get(i, []) if e == e) if a == a else False for i, a, b in zip(c.iss, c.q0, c.q)], index=c.index)
        for nm, m in (('added, share of the company the same or lower, split/bonus filed', c.change.eq('added') & (pc < .02) & ca & (k > 1.2)), ('... lower by .05 points or more', c.change.eq('added') & (pc <= -.05) & ca & (k > 1.2)), ('all "added"', c.change.eq('added'))): print(nm, m.sum(), 'rows', c.isin.__self__[m]['isin'].nunique(), 'companies')
    tryit(d4)
