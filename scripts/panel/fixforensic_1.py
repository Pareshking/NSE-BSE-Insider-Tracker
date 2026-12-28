import pandas as pd, numpy as np, re
C = 'clean/current/'
def num(s): return pd.to_numeric(s, errors='coerce').astype(float)
def tryit(f):
    try: f()
    except Exception as e:
        import traceback; print('ERR', f.__name__, repr(e)[:300]); print(traceback.format_exc()[-700:])
CASES = [('nse','CPPLUS','2026-11-11'),('nse','LENSKART','2026-05-08'),('nse','ATHERENERG','2025-11-13'),('bse','532424','2026-09-24'),('nse','MEESHO','2026-09-03'),('nse','PAYTM','2026-08-18'),('nse','BLACKBUCK','2025-11-18'),('nse','ANTHEM','2026-06-18'),('nse','LENSKART','2026-06-03'),('nse','SCHAEFFLER','2026-11-26'),('bse','500875','2026-10-08'),('bse','544600','2026-12-02'),('bse','544603','2026-12-10')]
def day(s):
    s = s.astype(str); d = pd.to_datetime(s, errors='coerce', format='%d-%b-%Y')
    for f in ('%d-%B-%Y','%d/%m/%Y','%Y-%m-%d','%d-%m-%Y'): d = d.fillna(pd.to_datetime(s, errors='coerce', format=f))
    return d
def run(read, keys):
    def a3():
        from collections import Counter
        for ex in ('nse','bse'):
            for cat in ('bulk_deals','block_deals'):
                for ds in (cat, cat + '_history'):
                    k = keys(f'raw_v2/{ex}/{ds}/'); print('raw_v2', ex, ds, len(k), dict(Counter(x.split('/')[3] + ':' + '.'.join(x.rsplit('/',1)[1].split('.')[1:]) for x in k)), [x for x in k if '/fetches/' in x][:1], [x for x in k if '/fetches/' in x][-1:])
                ks = [k for k in keys(f'canonical/{ex}/{cat}/') if k.endswith('.parquet')]; print('snapshots', ex, cat, len(ks), ks[:1], ks[-1:])
                A = pd.concat([read(k).assign(_f=k) for k in keys(f'archive/canonical/{ex}/{cat}/') if k.endswith('.parquet')], ignore_index=True)
                A['d'] = day(A['canonical_event_date']); print('archive rows', len(A), 'ids unique', A.canonical_event_id.is_unique, 'cols', [c for c in A.columns if c not in ('d','_f')])
                print('undated', A.d.isna().sum(), 'source', A['source'].fillna('none').value_counts().to_dict() if 'source' in A else None, 'dates', A.d.min(), A.d.max())
                seen = {}   # (id) -> max copies in one snapshot
                per = []
                for k in ks:
                    s = read(k); n = s.canonical_event_id.value_counts(); per.append((k.split('/')[3], len(s), int((n - 1).sum())))
                    for i, v in n[n > 1].items(): seen.setdefault(i, []).append((k.split('/')[3], int(v)))
                print('per snapshot (date, rows, lines beyond the first)', per[:3], per[-12:])
                R = A[A.canonical_event_id.isin(seen)].copy(); R['copies'] = R.canonical_event_id.map(lambda i: max(v for _, v in seen[i])); R['steady'] = R.canonical_event_id.map(lambda i: len({v for _, v in seen[i]}) == 1)
                print('repeated ids', len(R), 'extra lines', int((R.copies - 1).sum()), 'same count in every snapshot', int(R.steady.sum()))
                R['cr'] = num(R.canonical_quantity) * num(R.canonical_price) / 1e7
                print(R.assign(m=R.d.dt.to_period('M')).groupby('m').agg(lines=('copies', lambda v: int((v - 1).sum())), cr=('cr','sum')).to_string())
                print(R.sort_values('cr', ascending=False)[['canonical_symbol','d','canonical_side','canonical_quantity','canonical_price','cr','copies','steady','intraday_round_trip']].head(25).to_string(index=False))
                if cat == 'block_deals':
                    src = A['source'].fillna('none') if 'source' in A else pd.Series('none', index=A.index)
                    A['copies'] = A.canonical_event_id.map({i: max(x for _, x in v) for i, v in seen.items()}).fillna(1); A['q'] = num(A.canonical_quantity); A['b'] = A.q.where(A.canonical_side.eq('BUY'), 0); A['s'] = A.q.where(A.canonical_side.eq('SELL'), 0); A['b2'] = A.b * A.copies; A['s2'] = A.s * A.copies; A['src'] = src
                    U = A.drop_duplicates(['canonical_symbol','d','canonical_client','canonical_side','canonical_quantity','canonical_price'])
                    g = U.groupby(['canonical_symbol','d']).agg(b=('b','sum'), s=('s','sum'), b2=('b2','sum'), s2=('s2','sum'), n=('q','size'), src=('src','first')).reset_index(); bad = (g.b - g.s).abs() > 1; bad2 = (g.b2 - g.s2).abs() > 1
                    print('block days', len(g), 'unbalanced stored once', bad.sum(), 'unbalanced with every line', bad2.sum()); print(g[bad | bad2].to_string(index=False))
                for e, s, dt in CASES:
                    if e == ex:
                        x = A[A.canonical_symbol.astype(str).eq(s) & A.d.eq(dt)].copy(); x['n'] = x.canonical_event_id.map(lambda i: seen.get(i, [('', 1)])[-1][1])
                        if len(x): print(cat, s, dt); print(x.groupby(['canonical_side','canonical_quantity','canonical_price']).n.agg(['size','sum']).to_string())
    tryit(a3)
    def a1():
        from insiders_clean import public_holders as ph, slim
        px = read('artifacts/prices_summary_slim.parquet'); P = pd.concat([read(C+'public_holders.parquet'), read(C+'bse_public_holders.parquet')], ignore_index=True)
        c = ph.changes(P); print('steps in summary', 'share_steps' in px, 'changes', c.change.value_counts().to_dict())
        f0, f1 = (slim.split_since(c.assign(isin=c['isin']), px, k, of='shares') for k in ('prev_quarter_end','quarter_end')); k = f1 / f0   # shares now / shares then per old share is f0/f1... shown below
        c['k'] = f0 / f1; print('holders in a split between', (c.k.ne(1) & c.k.notna()).sum(), 'companies', c[c.k.ne(1) & c.k.notna()]['isin'].nunique(), 'blank', c.k.isna().sum())
        st = c[c.change.isin(['added','cut','same'])].copy(); st['adj'] = st.shares - st.prev_shares / st.k; T = pd.concat([read(C+'shareholding.parquet'), read(C+'bse_shareholding.parquet')], ignore_index=True); T['q'] = pd.to_datetime(T.quarter_end, errors='coerce'); T = T.drop_duplicates(['isin','q'], keep='last').set_index(['isin','q'])['total_shares']
        st['ts'] = num(pd.Series(T.reindex(pd.MultiIndex.from_arrays([st['isin'], pd.to_datetime(st.quarter_end)])).to_numpy(), index=st.index)); st['ts0'] = num(pd.Series(T.reindex(pd.MultiIndex.from_arrays([st['isin'], pd.to_datetime(st.prev_quarter_end)])).to_numpy(), index=st.index)); st['tk'] = st.ts / st.ts0
        print('sign by shares after split vs by points'); print(pd.crosstab(np.sign(st.adj.where(st.adj.abs() > st.shares * 1e-4, 0)), np.sign(st.pct_change.where(st.pct_change.abs() >= .005, 0)))); print('now', pd.crosstab(st.change, np.sign(st.pct_change.where(st.pct_change.abs() >= .005, 0))))
        x = st[(st.tk.gt(1.15) | st.tk.lt(.85) | st.k.ne(1))]; print('companies whose count or steps moved'); print(x.groupby('symbol').agg(n=('k','size'), q0=('prev_quarter_end','first'), q=('quarter_end','first'), step=('k','first'), count=('tk','first'), added=('change', lambda v: (v == 'added').sum()), up=('adj', lambda v: (v > 0).sum())).to_string())
        print(px[px.symbol.isin(['TECHM','JLHL','CONCORDBIO','KIRLPNU','RELIANCE'])][['symbol','share_steps','price_steps','last_split_date','last_split_factor']].to_string())
        z = st[st.symbol.isin(['TECHM','JLHL','CONCORDBIO','KIRLPNU']) & st.type.ne('hni')]; print(z[['symbol','type','prev_shares','shares','prev_pct','pct_of_company','change','k','tk','adj']].to_string(index=False))
    tryit(a1)
    def dump():
        T = pd.concat([read(C+'results.parquet').assign(src='n'), read(C+'bse_results.parquet').assign(src='b')], ignore_index=True)
        L = lambda s: num(s).map(lambda v: '' if v != v else f'{v/1e5:.6g}' if abs(v) < 1e10 else f'{v/1e5:.8g}')
        q = lambda a: num(T[f'quarter_{a}']).where(~T.quarter_derived.fillna(False).astype(bool))
        pf = num(T.quarter_profit_filed).where(~T.quarter_derived.fillna(False).astype(bool))
        D = pd.DataFrame({'src':T.src,'id':T.event_id.astype(str).str.split(':').str[-1].str[-14:],'sym':T.symbol,'isin':T['isin'],'c':T.consolidated.astype(str).str[:1],'pe':T.period_end.astype(str).str[:10],'pex':T.period_end_xbrl.astype(str).str[:10],'ps':T.period_start.astype(str).str[:10],'ys':T.ytd_start.astype(str).str[:10],'bm':T.board_meeting.astype(str).str[:10],'at':T.broadcast_at.astype(str).str[:19],'rq':T.reporting_quarter,'k':T.kind,'rv':T.revision.astype(str).str[:1],'qr':L(num(T.quarter_revenue_filed).where(~T.quarter_derived.fillna(False).astype(bool))),'qp':L(pf),'qo':L(q('profit_owners')),'e':num(T.quarter_eps_basic),'yr':L(T.ytd_revenue),'yp':L(T.ytd_profit_filed),'qt':L(q('total_income')),'s':T.superseded.fillna(False).astype(int),'d':T.quarter_derived.fillna(False).astype(int),'u':num(T.quarter_unit_factor)})
        print('RESULTS_CSV'); print(D.to_csv(index=False)); print('RESULTS_END')
        S = read(C+'securities.parquet')[['isin','nse_symbol','bse_code','market_cap']]; H = pd.concat([read(C+'shareholding.parquet'), read(C+'bse_shareholding.parquet')], ignore_index=True); H = H.sort_values('quarter_end').drop_duplicates('isin', keep='last')[['isin','quarter_end','total_shares']]; px = read('artifacts/prices_summary_slim.parquet')[['isin','latest_close','last_split_date']]
        print('SHARES_CSV'); print(S.merge(H, on='isin', how='left').merge(px, on='isin', how='left').to_csv(index=False)); print('SHARES_END')
    tryit(dump)
