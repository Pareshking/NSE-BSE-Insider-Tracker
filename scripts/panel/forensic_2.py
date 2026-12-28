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
    def s2():
        # change in share count vs known issues
        P = pd.concat([read(C+f'{t}.parquet').assign(t=t) for t in ('preferential','qip','rights')], ignore_index=True)
        P = P[P.stage.eq('listing')].copy(); P['ad'] = day(P.allotment_date); P['n'] = num(P.shares_allotted); P['iss'] = P['isin'].astype(str).str[:7]
        h = H.dropna(subset=['total_shares']).drop_duplicates(['iss','q'], keep='last').sort_values(['iss','q'])
        h['pt'] = h.groupby('iss').total_shares.shift(); h['pq'] = h.groupby('iss').q.shift()
        h = h[(h.q - h.pq).dt.days.between(80, 100)]
        A = pd.concat([read(C+'actions.parquet'), read(C+'bse_actions.parquet')]); A['iss'] = A['isin'].astype(str).str[:7]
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
    def s5():
        # promoters' shares by the member list vs the header, and vs the depositories' trades
        D = read(C+'depository_trades.parquet').copy(); print(D.type_filed.value_counts().head(12).to_dict(), D.route.value_counts().to_dict(), D.side.value_counts().to_dict())
        D = D[D.is_promoter.fillna(False).astype(bool)]; D['d'] = day(D.trade_date); D['iss'] = D['isin'].astype(str).str[:7]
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

    def h1():
        P = pd.concat([read(C+'public_holders.parquet').assign(src='nse'), read(C+'bse_public_holders.parquet').assign(src='bse')], ignore_index=True)
        P['q'] = day(P.quarter_end); P['shares'] = num(P.shares); P['p'] = num(P.pct_of_company)
        s = P.sort_values(['isin','holder_key','q']).groupby(['isin','holder_key','q'], as_index=False).agg(shares=('shares','sum'), p=('p','sum'), symbol=('symbol','first'), src=('src','first'), ty=('type','first'))
        s['ps'] = s.groupby(['isin','holder_key']).shares.shift(); s['pp'] = s.groupby(['isin','holder_key']).p.shift(); s['pq'] = s.groupby(['isin','holder_key']).q.shift()
        r = s.shares / s.ps; pr = s.p / s.pp
        show('holder shares x5+ or /5 while % of company moved 3x+ too (over 2% now or before)', s.assign(r=r, pr=pr), ((r > 5) | (r < .2)) & ((pr > 3) | (pr < .34)) & (s[['p','pp']].max(axis=1) > 2), ['src','symbol','pq','q','ty','ps','shares','pp','p'], s.ps.notna(), 50)
        # sum of named holders vs the category in shareholding, independently
        cat = P[P['holder_name_filed'].notna()].groupby(['event_id','type']).shares.sum().unstack()
        h = H.set_index('event_id')
        for t in cat.columns:
            c = f'{t}_shares'
            if c not in h: continue
            j = cat[[t]].dropna().join(h[['symbol','q','src',c,'total_shares']], how='inner'); j[c] = num(j[c])
            bad = j[t] > j[c] * 1.001 + 10
            print(t, 'named > category:', int(bad.sum()), 'of', len(j)); 
            if bad.any(): print(j[bad].head(6).to_string(index=False))
        # holder names same shares in two quarters though total halved etc
    tryit(h1)
    def h2():
        # odd dates: rows that are not a calendar quarter end, how they compare with neighbours
        x = H[~H.q.dt.is_quarter_end]; print('not quarter ends:', len(x), 'latest row of company:', (H.sort_values('q').groupby('isin').tail(1).q.dt.is_quarter_end == False).sum())
        g = H.sort_values(['isin','q']).copy(); g['n'] = g.groupby('isin').total_shares.shift(); r = g.total_shares / g.n
        g['pq'] = g.groupby('isin').q.shift(); g['r'] = r; g['prom0'] = g.groupby('isin').promoter_pct.shift()
        for f in (10, 100, .1, .01): print('total shares ratio', f, ((r / f - 1).abs() < .02).sum())
        show('last filing jumps against the one before it: promoters >15 points or shares x2.5', g, (~g.duplicated('isin', keep='last')) & (((g.promoter_pct - g.prom0).abs() > 15) | (r > 2.5) | (r < .4)), ['src','symbol','pq','q','submission_date','n','total_shares','prom0','promoter_pct','figures_doubt'], None, 60)
        L = H[H.src.eq('nse')].sort_values('q').groupby('symbol').tail(1)
        lm = MC[MC.d == MC.d.max()].drop_duplicates('symbol'); x = L.merge(lm[['symbol','issue_size','close']], on='symbol'); x['r'] = num(x.issue_size) / x.total_shares
        a = read(C+'actions.parquet'); a = a[a.purpose.astype(str).str.contains('split|bonus', case=False)]; rec = set(a[day(a.ex_date) > '2026-09-25'].symbol)
        show('latest filed count v NSE count today, >8% apart, no split or bonus since Sep', x.sort_values('close', ascending=False), ((x.r - 1).abs() > .08) & ~x.symbol.isin(rec), ['symbol','q','total_shares','issue_size','r','promoter_pct'], None, 60)
    tryit(h2)
    def d1():
        D = read(C+'deals.parquet').copy(); D['d'] = day(D['date']); D['q_'] = num(D.quantity); D['p_'] = num(D.price); D['iss'] = D['isin'].astype(str).str[:7]
        print(D.feeds.value_counts().to_dict(), D.side.value_counts().to_dict(), D.exchange.value_counts().to_dict(), 'primary', D.is_primary.value_counts().to_dict())
        for c in ('flags','needs_review','matched_pair','two_way_bought','same_group'): print(c, D[c].notna().sum(), D[c].astype(str).value_counts().head(6).to_dict())
        bl = D[D.feeds.astype(str).str.contains('block')]
        g = bl.assign(b=bl.q_.where(bl.side.eq('BUY'), 0), s=bl.q_.where(bl.side.eq('SELL'), 0), v=num(bl.value)).groupby(['exchange','iss','symbol','d']).agg(b=('b','sum'), s=('s','sum'), n=('b','size'), v=('v','sum'), two=('two_way_bought', lambda s: s.notna().any())).reset_index()
        g['r'] = g.b / g.s
        bad = far(g.b, g.s, .001)
        show('block day: shares bought are not shares sold', g.assign(cr=g.v/1e7).sort_values('v', ascending=False), bad.reindex(g.sort_values('v', ascending=False).index), ['exchange','symbol','d','b','s','n','cr','two'], None, 40)
        # one side bulk total vs volume
        PX = loadp(read, keys, 'prices/daily/', ['date','exchange','isin','series','high','low','close','volume','value'])
        PX['d'] = day(PX['date']); PX = PX[PX.d >= '2025-09-01']; PX['iss'] = PX['isin'].astype(str).str[:7]
        V = PX.groupby(['exchange','iss','d']).agg(vol=('volume','sum'), hi=('high','max'), lo=('low','min'), val=('value','sum')).reset_index(); V['vw'] = V.val / V.vol
        V['exchange'] = V.exchange.str.lower(); D['ex'] = D.exchange.str.lower()
        m = D.merge(V, left_on=['ex','iss','d'], right_on=['exchange','iss','d'], how='left', suffixes=('','_v'))
        k = m.groupby(['ex','iss','symbol','d','side']).agg(q=('q_','sum'), vol=('vol','first'), n=('q_','size'), feeds=('feeds', lambda s: '+'.join(sorted(set(s.astype(str))))), v=('value','sum')).reset_index()
        kb = m[m.feeds.eq('bulk')].groupby(['ex','iss','symbol','d','side']).agg(q=('q_','sum'), vol=('vol','first'), n=('q_','size'), v=('value','sum')).reset_index()
        show('bulk legs of one side add up to more than the day traded', kb.assign(cr=kb.v/1e7, r=kb.q/kb.vol).sort_values('v', ascending=False), (kb.q > kb.vol * 1.01).reindex(kb.sort_values('v', ascending=False).index), ['ex','symbol','d','side','q','vol','r','n','cr'], kb.vol.notna(), 40)
        show('deal price outside the day low-high by >3%', m.assign(cr=num(m.value)/1e7).sort_values('value', ascending=False), ((m.p_ > m.hi * 1.03) | (m.p_ < m.lo * .97)).reindex(m.sort_values('value', ascending=False).index), ['ex','symbol','d','feeds','side','q_','p_','lo','hi','cr'], m.hi.notna(), 40)
        # one print in the block feed and in the bulk feed
        a = D[D.feeds.eq('block')].merge(D[D.feeds.eq('bulk')], on=['exchange','iss','d','client_id','side'], suffixes=('','_u'))
        a['pr'] = a.p_ / a.p__u; a['qr'] = a.q_ / a.q__u; a['cr'] = num(a.value)/1e7
        print('client with a block and a bulk row the same day:', len(a), 'same shares:', ((a.qr - 1).abs() < .001).sum(), 'bulk >= block', (a.qr <= 1).sum())
        print(a.sort_values('cr', ascending=False)[['exchange','symbol','d','side','client_type','q_','q__u','p_','p__u','cr','is_primary','is_primary_u']].head(40).to_string(index=False))
        x = D[D.feeds.eq('block')].merge(D[D.feeds.eq('bulk')], on=['iss','d','client_id','side'], suffixes=('','_u')); x = x[x.exchange != x.exchange_u]
        print('block on one exchange, bulk on the other, same client:', len(x), 'same size 1%:', ((x.q_ / x.q__u - 1).abs() < .01).sum())
        nr = D.sort_values('value').merge(D, on=['iss','d','client_id','side'], suffixes=('','_u')); nr = nr[(nr.deal_id < nr.deal_id_u) & ((nr.q_ / nr.q__u - 1).abs() < .02)]
        print('two rows of one client, day, side with sizes within 2%:', len(nr)); print(nr.assign(cr=num(nr.value)/1e7).sort_values('cr', ascending=False)[['symbol','d','side','exchange','exchange_u','feeds','feeds_u','q_','q__u','p_','p__u','cr','client_type']].head(30).to_string(index=False))
        # client type vs size: retail buys etc no
        # seller sold more than it held at the last quarter end
        P = pd.concat([read(C+'public_holders.parquet'), read(C+'bse_public_holders.parquet')], ignore_index=True)
        s = num(D.pct_of_mcap); t = num(D.market_cap_at_trade); 
        L = MC[['symbol','d','market_cap']].rename(columns={'market_cap':'mm'}); y = D.merge(L.drop_duplicates(['symbol','d']), left_on=['nse_symbol','d'], right_on=['symbol','d'], how='inner', suffixes=('','_m'))
        show('market cap at trade v NSE file that day >12% off', y.assign(r=num(y.market_cap_at_trade)/num(y.mm)), far(num(y.market_cap_at_trade), num(y.mm), .12), ['symbol','d','market_cap_at_trade','mm','r','market_cap_basis','market_cap_date'], num(y.market_cap_at_trade).notna(), 20)
        z = far(num(D.value) / num(D.market_cap_at_trade) * 100, s, .05, .01); print('pct_of_mcap does not follow', z.sum())
    tryit(d1)
