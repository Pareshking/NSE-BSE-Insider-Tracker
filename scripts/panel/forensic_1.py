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
    S = read(C+'shareholding.parquet').copy(); B = read(C+'bse_shareholding.parquet').copy()
    S['src'] = 'nse'; B['src'] = 'bse'
    H = pd.concat([S, B], ignore_index=True); H['q'] = day(H['quarter_end'])
    H = H.sort_values(['isin', 'q'])
    H['iss'] = H['isin'].astype(str).str[:7]
    for c in ('total_shares','promoter_shares','mf_shares','fpi_shares','pct_base_shares','promoter_pct','mf_pct','fpi_pct','promoter_holding_pct','retail_pct','insurance_pct','aif_pct','corporate_pct','hni_pct','govt_pct','other_foreign_pct','other_dii_pct','banks_fi_pct','promoter_pledge_pct'): H[c] = num(H[c])
    MC = loadp(read, keys, 'marketcap/daily/nse/', ['date','symbol','series','face_value','issue_size','close','market_cap'])
    MC['d'] = day(MC['date']); MC = MC[MC.series.isin(['EQ','BE','BZ','SM','ST','SZ'])]
    print('mcap days', MC.d.min(), MC.d.max(), len(MC))
    def s1():
        qs = sorted(H.q.dropna().unique()); f = []
        days = np.array(sorted(MC.d.unique()))
        for q in qs:
            u = days[days <= q]
            if len(u) == 0: continue
            f.append(MC[MC.d == u[-1]].drop_duplicates('symbol').assign(q=q))
        M = pd.concat(f)
        x = H[H.src == 'nse'].merge(M[['symbol','q','issue_size','face_value','close']], on=['symbol','q'], how='inner')
        x['issue_size'] = num(x.issue_size); x['r'] = x.issue_size / x.total_shares
        t = x.r.notna()
        print('share count vs NSE mcap file: within .1%', (x.r.sub(1).abs() < .001).sum(), '1%', (x.r.sub(1).abs() < .01).sum(), '5%', (x.r.sub(1).abs() < .05).sum(), 'of', t.sum())
        b = x.r.sub(1).abs() > .05
        x['mism'] = b
        print(x.groupby('q').mism.agg(['sum','size']))
        x['quarters_off'] = x.groupby('symbol').mism.transform('sum')
        show('shares filed vs NSE issue size off by >5%', x.sort_values('close', ascending=False), b.reindex(x.sort_values('close', ascending=False).index), ['symbol','q','total_shares','issue_size','r','dr_shares','quarters_off','submission_date'], t, 60)
    tryit(s1)
    def s2():
        # change in share count vs known issues
        P = pd.concat([read(C+f'{t}.parquet').assign(t=t) for t in ('preferential','qip','rights')], ignore_index=True)
        P = P[P.stage.eq('listing')].copy(); P['ad'] = day(P.allotment_date); P['n'] = num(P.shares_allotted); P['iss'] = P.isin.astype(str).str[:7]
        h = H.dropna(subset=['total_shares']).drop_duplicates(['iss','q'], keep='last').sort_values(['iss','q'])
        h['pt'] = h.groupby('iss').total_shares.shift(); h['pq'] = h.groupby('iss').q.shift()
        h = h[(h.q - h.pq).dt.days.between(80, 100)]
        A = pd.concat([read(C+'actions.parquet'), read(C+'bse_actions.parquet')]); A['iss'] = A.isin.astype(str).str[:7]
        A = A[A.purpose.astype(str).str.contains('bonus|split|rights|consol|demerg|amalg|reduc|scheme', case=False)]; print(A.purpose.value_counts().head(12))
        cs = A.assign(d=day(A.ex_date)).groupby('iss').d.apply(list).to_dict()
        h['corp'] = [any(pq - pd.Timedelta(days=45) <= d <= q + pd.Timedelta(days=10) for d in cs.get(i, []) if d == d) for i, pq, q in zip(h.iss, h.pq, h.q)]
        # issue bigger than total rise
        g = P.dropna(subset=['ad','n'])
        m = g.merge(h[['iss','symbol','q','pq','pt','total_shares','corp']], on='iss', suffixes=('','_h')); m = m[(m.ad > m.pq) & (m.ad <= m.q)]
        k = m.groupby(['iss','symbol_h','q','pq','pt','total_shares','corp']).agg(n=('n','sum'), rows=('n','size'), kinds=('t', lambda s: ','.join(sorted(set(s)))), first=('ad','min'), last=('ad','max')).reset_index()
        k['rise'] = k.total_shares - k.pt; k['r'] = k.n / k.rise
        print('issues in a quarter vs rise in shares: tested', (~k.corp).sum(), 'n<=1.05 rise', ((k.n <= k.rise * 1.05) & ~k.corp).sum(), 'exact 1%', ((k.r - 1).abs().lt(.01) & ~k.corp).sum())
        late = (k.q - k['last']).dt.days
        show('issue shares >5% more than the rise in the count, no corporate action', k.assign(gap=late).sort_values('n', ascending=False), ((k.n > k.rise * 1.05 + 1000) & ~k.corp).reindex(k.sort_values('n', ascending=False).index), ['symbol_h','kinds','q','rows','pt','total_shares','rise','n','first','last','gap'], ~k.corp, 45)
        # rise with no known issue
        kk = {(a, b): c for a, b, c in zip(k.iss, k.q, k.n)}
        h['known'] = [kk.get((a, b), 0) for a, b in zip(h.iss, h.q)]
        h['r'] = h.total_shares / h.pt
        bad = ((h.total_shares - h.pt - h.known) / h.pt).abs() > .1
        for s in ('nse','bse'):
            y = h[(h.src == s)]
            show(f'{s}: share count moves >10% unexplained by issue/bonus/split', y.assign(chg=y.r).sort_values('q', ascending=False), (bad & ~h.corp).reindex(y.sort_values('q', ascending=False).index), ['symbol','q','pt','total_shares','chg','known','promoter_pct'], None, 45)
    tryit(s2)
    def s3():
        P = pd.concat([read(C+'public_holders.parquet'), read(C+'bse_public_holders.parquet')], ignore_index=True)
        P['q'] = day(P.quarter_end); P['shares'] = num(P.shares); P['p'] = num(P.pct_of_company)
        nm = P.holder_name_filed.astype(str)
        rules = {'mutual fund|\\bmf\\b': 'mf', 'life insurance|general insurance|insurance co': 'insurance'}
        for r, t in rules.items():
            m = nm.str.contains(r, case=False, regex=True)
            print(f'name says {t}:', m.sum(), P[m].type.value_counts().to_dict())
            y = P[m & P.type.ne(t) & P.p.gt(1)]
            print(y.groupby(['symbol','q','type','section']).agg(n=('p','size'), pct=('p','sum')).reset_index().sort_values('pct', ascending=False).head(25).to_string(index=False))
        # a category misfiled: same holder_key typed two ways across quarters of one company
        x = P[P.p.gt(1)].groupby(['isin','holder_key']).agg(nt=('type','nunique'), sym=('symbol','first'), types=('type', lambda s: '>'.join(s.astype(str))), pct=('p','max')).reset_index()
        show('same holder filed under two kinds in one company', x.sort_values('pct', ascending=False), (x.nt > 1).reindex(x.sort_values('pct', ascending=False).index), ['sym','types','pct'], None, 35)
        s = P.sort_values(['isin','holder_key','q']).drop_duplicates(['isin','holder_key','q','type'], keep='last')
        s = s.groupby(['isin','holder_key','q'], as_index=False).agg(shares=('shares','sum'), p=('p','sum'), symbol=('symbol','first'))
        s['ps'] = s.groupby(['isin','holder_key']).shares.shift(); s['pp'] = s.groupby(['isin','holder_key']).p.shift()
        r = s.shares / s.ps
        for f in (10, 100, 1000): print('holder shares jump x', f, 'exactly', ((r / f - 1).abs() < .001).sum(), 'or /', ((r * f - 1).abs() < .001).sum())
        # type jumps in mf vs insurance for company
    tryit(s3)
    def s4():
        for a, b, lim in (('mf_pct','insurance_pct',3),('mf_pct','aif_pct',3),('mf_pct','fpi_pct',3),('fpi_pct','other_foreign_pct',3),('mf_pct','corporate_pct',3),('fpi_pct','corporate_pct',3),('hni_pct','retail_pct',5),('mf_pct','other_dii_pct',3),('promoter_pct','corporate_pct',3),('promoter_pct','hni_pct',3),('promoter_pct','fpi_pct',3),('promoter_pct','other_foreign_pct',3)):
            da = H.groupby('isin')[a].diff(); db = H.groupby('isin')[b].diff()
            m = (da.abs() > lim) & (db.abs() > lim) & ((da + db).abs() < .15 * da.abs())
            print(f'{a} and {b} swap >{lim} points:', m.sum(), 'NSE', (m & H.src.eq('nse')).sum())
            print(H.assign(da=da, db=db)[m].sort_values('da', key=lambda s: -s.abs())[['src','symbol','q','da','db',a,b]].head(12).to_string(index=False))
    tryit(s4)
    def s5():
        # promoters' shares by the member list vs the header, and vs the depositories' trades
        D = read(C+'depository_trades.parquet').copy(); print(D.type_filed.value_counts().head(12).to_dict(), D.route.value_counts().to_dict(), D.side.value_counts().to_dict())
        D = D[D.is_promoter.fillna(False).astype(bool)]; D['d'] = day(D.trade_date); D['iss'] = D.isin.astype(str).str[:7]
        D['s'] = num(D.shares) * D.side.astype(str).str.upper().map(lambda x: 1 if x.startswith(('B','A','C')) else -1)
        D = D.drop_duplicates('event_id')
        h = H.dropna(subset=['promoter_shares']).drop_duplicates(['iss','q'], keep='last').sort_values(['iss','q'])
        h['pp'] = h.groupby('iss').promoter_shares.shift(); h['ppc'] = h.groupby('iss').promoter_pct.shift(); h['pt'] = h.groupby('iss').total_shares.shift(); h['pq'] = h.groupby('iss').q.shift()
        h = h[(h.q - h.pq).dt.days.between(80,100)]
        m = D.merge(h[['iss','q','pq']], on='iss'); m = m[(m.d > m.pq) & (m.d <= m.q)]
        net = m.groupby(['iss','q']).s.sum().rename('dep')
        h = h.join(net, on=['iss','q']); h['chg'] = h.promoter_shares - h.pp; h['dp'] = h.promoter_pct - h.ppc
        h['same'] = (h.total_shares / h.pt - 1).abs() < .005
        y = h[h.same & h.src.eq('nse')]
        print('promoter share moves with a flat share count: >2pt', (y.dp.abs() > 2).sum(), ' of', len(y), 'with depository figure', y.dep.notna().sum())
        z = y[y.dep.notna()]; e = (z.chg - z.dep).abs() / z.total_shares * 100
        print('gap depository v quarter change, points: <.1', (e < .1).sum(), '<1', (e < 1).sum(), '>1', (e >= 1).sum())
        show('NSE promoter change >2 points, depository trades say otherwise by >2 points (or none)', y.assign(gap=(y.chg - y.dep.fillna(0)) / y.total_shares * 100).sort_values('dp', key=lambda s: -s.abs()), ((y.dp.abs() > 2) & (((y.chg - y.dep.fillna(0)) / y.total_shares * 100).abs() > 2)).reindex(y.sort_values('dp', key=lambda s: -s.abs()).index), ['symbol','q','ppc','promoter_pct','dp','chg','dep','gap'], None, 60)
    tryit(s5)
