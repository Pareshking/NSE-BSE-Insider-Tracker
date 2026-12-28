"""Filings auditor, question set 2: duplicates that survive, promoter members against quarter-end lists, rows left out, cases. No names printed."""
import traceback
import numpy as np
import pandas as pd

N = lambda s: pd.to_numeric(s, errors='coerce').astype(float)
D = lambda s: pd.to_datetime(s, errors='coerce', format='mixed').dt.tz_localize(None).dt.normalize()


def show(d, n=40):
    print(d.head(n).to_string(index=False) if len(d) else '  (none)')


def run(read, keys):
    T = read('clean/current/insider_trades.parquet').copy(); X = read('clean/current/depository_trades.parquet').copy()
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
    sec = read('clean/current/securities.parquet'); U = read('clean/current/universe.parquet')
    sym = {}
    for d in (U, sec, T):
        for c in ('nse_symbol', 'bse_code', 'symbol'):
            if c in d:
                sym.update({str(s): str(i)[:7] for s, i in zip(d[c], d['isin']) if s is not None and s == s and str(i).startswith('IN')})
    snap = read('artifacts/company_snapshot.parquet'); last = N(snap['latest_close']).groupby(snap['isin'].astype(str).str[:7]).first()

    def dup():
        print('\n=== D. one trade counted twice: same company, person, side, shares, holding before and after, value within 1%, days within 45')
        M = P[(P['q'] > 0) & P['side'].notna() & (P['v'] > 0) & P['hb'].notna() & P['ha'].notna() & (P['hb'] + P['ha'] > 0)].copy()
        k = ['iss', 'id', 'side', 'q', 'hb', 'ha']
        out = []
        for _, g in M[M.duplicated(k, keep=False)].groupby(k):
            g = g.sort_values('pub')
            for i in range(1, len(g)):
                r, o = g.iloc[i], g.iloc[i - 1]
                if abs(r['v'] - o['v']) <= .01 * o['v'] and abs((r['b'] - o['b']).days) <= 45:
                    out.append({'symbol': o['symbol'], 'sym2': r['symbol'], 'side': r['side'], 'kinds': o['kind'] + '/' + r['kind'], 'mk': bool(o['is_market'] and r['is_market']), 'q': r['q'], 'cr': r['cr'],
                                'b1': o['b'], 'b2': r['b'], 'pub1': o['pub'], 'pub2': r['pub'], 'ex': o['exchange'] + '/' + r['exchange'], 'rep1': o['value_repair'], 'who': r['who'], 'role': r['person_role']})
        o = pd.DataFrame(out); m = o[o['mk']]
        print('extra rows', len(o), 'market', len(m), 'Cr', m.groupby('side')['cr'].agg(['size', 'sum']).to_string(), 'ex', m['ex'].value_counts().to_dict(), 'published since 1 Sep 2026', int((m['pub2'] >= '2026-09-01').sum()))
        show(m.sort_values('cr', ascending=False), 80)
        print('not market'); show(o[~o['mk']].sort_values('cr', ascending=False), 25)
        print('--- across exchanges: same company, side, shares, value within 0.5%, days within 5, not caught above (holdings or name typed differently)')
        A = P[P['is_market'] & (P['q'] > 0) & (P['v'] > 0)]
        n, b = A[A['exchange'].eq('nse') & A['listed_on'].eq('nse')], A[A['exchange'].eq('bse')]
        z = n.merge(b[['iss', 'side', 'q', 'v', 'b', 'hb', 'ha', 'who', 'id', 'pub', 'person_role']], on=['iss', 'side', 'q'], suffixes=('', '_2'))
        z = z[((z['v'] - z['v_2']).abs() <= .005 * z['v']) & ((z['b'] - z['b_2']).abs().dt.days <= 5) & ~(z['id'].eq(z['id_2']) & z['hb'].eq(z['hb_2']) & z['ha'].eq(z['ha_2']))]
        print(len(z)); show(z.sort_values('v', ascending=False)[['symbol', 'side', 'q', 'cr', 'b', 'b_2', 'pub', 'pub_2', 'hb', 'hb_2', 'ha', 'ha_2', 'who', 'who_2', 'person_role', 'person_role_2']], 50)
        print('--- one exchange has one row, the other has it in parts')
        out = []
        for (i, w, s), g in A.groupby(['iss', 'id', 'side']):
            if g['exchange'].nunique() < 2: continue
            for r in g.itertuples():
                o = g[(g['exchange'] != r.exchange) & (g['a'] >= r.a - pd.Timedelta(days=3)) & (g['b'] <= r.b + pd.Timedelta(days=3)) & (g['q'] < r.q)]
                if len(o) > 1 and abs(o['q'].sum() - r.q) <= r.q * .001:
                    out.append({'symbol': r.symbol, 'side': s, 'a': r.a, 'b': r.b, 'q': r.q, 'cr': r.cr, 'parts': len(o), 'ex_whole': r.exchange, 'hb': r.hb, 'ha': r.ha, 'parts_hb': o[['hb', 'ha']].min().min(), 'parts_ha': o[['hb', 'ha']].max().max()})
        o = pd.DataFrame(out); print(len(o)); show(o.sort_values('cr', ascending=False) if len(o) else o, 30)

    def member():
        print('\n=== M. each promoter: change in shares between two quarter-end lists against its filed trades')
        G = pd.concat([read('clean/current/promoter_group.parquet'), read('clean/current/bse_promoter_group.parquet')], ignore_index=True)
        G['iss'], G['qe'], G['n'], G['id'] = G['isin'].astype(str).str[:7], D(G['quarter_end']), N(G['shares']), G['member_id'].astype(str)
        G = G[G['qe'].isin(pd.to_datetime(['2025-09-30', '2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30']))]
        G = G.sort_values('submission_date')
        G['nn'] = G.groupby(['iss', 'qe', 'id', 'event_id'])['n'].transform('sum')
        G = G.drop_duplicates(['iss', 'qe', 'id'], keep='last')
        w = G.pivot_table(index=['iss', 'id'], columns='qe', values='nn', aggfunc='last')
        q = list(w.columns); recs = []
        E = P[(P['q'] > 0) & P['side'].notna()].copy(); E['sq'] = E['q'] * E['side'].map({'BUY': 1, 'SELL': -1})
        XX = X.copy(); XX['sq'] = XX['q'] * XX['side'].map({'BUY': 1, 'SELL': -1})
        have = E.groupby(['iss', 'id']); xh = XX.groupby(['iss', 'id'])
        tot = S[S['tot'] > 0].drop_duplicates(['iss', 'qe'], keep='last').set_index(['iss', 'qe'])['tot']
        for key, g in have:
            if key not in w.index: continue
            row = w.loc[key]
            for a, b in zip(q[:-1], q[1:]):
                if pd.isna(row[a]) or pd.isna(row[b]): continue
                h = g[(g['b'] > a) & (g['b'] <= b)]
                mk = h[h['is_market']]
                if mk.empty: continue
                t0, t1 = tot.get((key[0], a)), tot.get((key[0], b))
                if t0 is None or t1 is None or not .95 < t1 / t0 < 1.05: continue
                xs = xh.get_group(key) if key in xh.groups else None
                xn = xs[(xs['d'] > a) & (xs['d'] <= b)]['sq'].sum() if xs is not None else np.nan
                recs.append({'iss': key[0], 'symbol': mk['symbol'].iloc[0], 'who': sc[key[1]], 'quarter': str(b.date()), 'start': row[a], 'end': row[b], 'change': row[b] - row[a], 'filed_net': h['sq'].sum(), 'filed_mkt': mk['sq'].sum(),
                             'dep_net': xn, 'mk_buy': mk.loc[mk['side'].eq('BUY'), 'q'].sum(), 'cr': mk['v'].sum() / 1e7, 'edge': bool(((b - mk['b']).dt.days <= 3).any() or ((mk['a'] - a).dt.days <= 3).any()), 'n': len(h)})
        R = pd.DataFrame(recs); R['gap'] = R['filed_net'] - R['change']
        ok = (R['gap'].abs() <= (R['change'].abs().clip(lower=1) * .02).clip(lower=10))
        print('member-quarters with market trades', len(R), 'filed net equals the change', int(ok.sum()), 'edge excluded fails', int((~ok & ~R['edge']).sum()))
        R['gap_cr'] = (R['gap'].abs() / R['filed_mkt'].abs().where(lambda v: v > 0) * R['cr']).round(2)
        bad = R[~ok].copy()
        dbl = bad[((bad['filed_net'] / bad['change'].where(bad['change'] != 0)).between(1.9, 2.1))]
        print('filed exactly twice the change', len(dbl)); show(dbl.sort_values('cr', ascending=False).drop(columns=['iss']).round(2), 40)
        opp = bad[(np.sign(bad['filed_mkt']) != np.sign(bad['change'])) & (bad['mk_buy'] > 0)]
        print('bought on the market by filings, list says not more', len(opp)); show(opp.sort_values('cr', ascending=False).drop(columns=['iss']).round(2), 45)
        print('other gaps, by size, not at the edge'); show(bad[~bad.index.isin(dbl.index) & ~bad.index.isin(opp.index) & ~bad['edge']].sort_values('cr', ascending=False).drop(columns=['iss']).round(2), 60)

    def held():
        print('\n=== H. rows of the archive that are not in the clean table: market trades of size')
        fr = []
        for ex in ('nse', 'bse'):
            for k in keys(f'archive/canonical/{ex}/'):
                if 'insider' in k and k.endswith('.parquet'):
                    d = read(k); d = d.assign(exchange=ex, part=k.split('/')[-2] + k.split('/')[-1][:9]); fr.append(d)
        A = pd.concat(fr, ignore_index=True); print(len(A), list(A.columns))
        g = lambda *cs: next((A[c] for c in cs if c in A), pd.Series(None, index=A.index, dtype=object))
        def first(*cs):
            o = pd.Series(None, index=A.index, dtype=object)
            for c in cs:
                if c in A: o = o.where(o.notna() & o.astype(str).ne(''), A[c])
            return o
        A['b'] = pd.to_datetime(first('canonical_transaction_date_to', 'acqtoDt', 'canonical_transaction_date'), errors='coerce', format='mixed').dt.tz_localize(None).dt.normalize()
        A['a'] = pd.to_datetime(first('canonical_transaction_date_from', 'acqfromDt', 'canonical_transaction_date'), errors='coerce', format='mixed').dt.tz_localize(None).dt.normalize()
        A['pub'] = pd.to_datetime(first('canonical_broadcast_date', 'broadcastDt'), errors='coerce', format='mixed', dayfirst=True).dt.tz_localize(None).dt.normalize()
        A['q'], A['v'], A['hb'], A['ha'] = (N(g(c).astype('string').str.replace(',', '')) for c in ('canonical_quantity', 'canonical_value', 'canonical_holding_before', 'canonical_holding_after'))
        A['mode'], A['tt'] = first('canonical_mode').astype(str), first('canonical_transaction_type', 'transactionType').astype(str)
        A['sec'] = first('secType', 'security_type').astype(str); A['s'] = first('canonical_symbol', 'symbol', 'security_code').astype(str)
        A['cat'] = first('canonical_person_category').astype(str)
        A['iss'] = A['s'].map(sym); A['kept'] = A['canonical_event_id'].isin(set(T['source_id']))
        A['side'] = np.where(A['tt'].str.contains('BUY|ACQ|PURCH', case=False), 'BUY', np.where(A['tt'].str.contains('SELL|DISP|SALE', case=False), 'SELL', ''))
        W = A[(A['b'] >= '2025-10-08') & ~A['kept']]
        print('window rows', int((A['b'] >= '2025-10-08').sum()), 'not kept', len(W))
        m = W[W['mode'].str.contains('market|block|bulk', case=False) & ~W['mode'].str.contains('off', case=False)].copy()
        tk = T[T['side'].notna() & (T['q'] > 0)].groupby(['iss', 'side'])
        idx = {k: (g['q'].to_numpy(), g['b'].to_numpy(), g['ha'].to_numpy()) for k, g in tk}
        xd = {k: (g['q'].to_numpy(), g['d'].to_numpy()) for k, g in X.groupby(['iss', 'side'])}
        def near(ix, r, n, tol=.001):
            t = ix.get((r.iss, r.side))
            if t is None or not r.q > 0: return False
            return bool(((np.abs(t[0] - r.q) <= max(1, r.q * tol)) & (np.abs((t[1] - np.datetime64(r.b)).astype('timedelta64[D]').astype(int)) <= n)).any())
        m['in_table'] = [near(idx, r, 10) for r in m.itertuples()]; m['dep'] = [near(xd, r, 7) for r in m.itertuples()]
        m['est'] = (m['q'] * m['iss'].map(last) / 1e7).round(2); m['v_cr'] = (m['v'] / 1e7).round(2)
        left = m[~m['in_table']].copy()
        mv = (left['ha'] - left['hb']) * np.where(left['side'].eq('BUY'), 1, -1)
        left['why'] = np.where(left['iss'].isna(), 'no company', np.where(~left['q'].gt(0), 'no shares', np.where((mv - left['q']).abs() > left['q'] * .01, 'holding', np.where(~left['v'].gt(0), 'no value', np.where(left['b'] > left['pub'], 'date', 'price/other')))))
        print('market rows not kept', len(m), 'the trade is in the table under another row', int(m['in_table'].sum()), 'not at all', len(left)); print(left.groupby(['why', 'side'])['est'].agg(['size', 'sum']).round(0).to_string())
        # copies between exchanges once
        left = left.sort_values('exchange', ascending=False).drop_duplicates(['iss', 'side', 'q', 'b'])
        cols = ['s', 'exchange', 'a', 'b', 'pub', 'side', 'cat', 'q', 'est', 'v_cr', 'hb', 'ha', 'why', 'dep', 'sec', 'mode']
        left['sec'] = left['sec'].str[:16]; left['cat'] = left['cat'].str[:14]; left['mode'] = left['mode'].str[:16]
        print('BUY'); show(left[left['side'].eq('BUY')].sort_values('est', ascending=False)[cols], 75); print('SELL'); show(left[left['side'].eq('SELL')].sort_values('est', ascending=False)[cols], 60)
        print('confirmed by the depository', left.groupby(['side', 'dep'])['est'].agg(['size', 'sum']).round(1).to_string())
        print('left in the archive for companies whose promoters traded with no filing in the table')
        for s, b in (('BHARTIARTL', '2026-03-23'), ('IRFC', '2026-02-27'), ('ICICIPRULI', '2026-09-03'), ('GRANULES', '2026-09-15'), ('NAZARA', '2026-05-18'), ('LLOYDSENGG', '2026-02-10'), ('AFFLE', '2026-12-22'), ('OLAELEC', '2025-12-19'), ('ICICIAMC', '2026-08-28'), ('TEXINFRA', '2026-09-24'), ('AKZOINDIA', '2025-12-01'), ('JSWDULUX', '2025-12-01')):
            z = A[(A['s'].eq(s) | A['iss'].eq(sym.get(s, '-'))) & ((A['b'] - pd.Timestamp(b)).abs().dt.days <= 25)]
            print(s, b, len(z)); show(z.sort_values('q', ascending=False)[['s', 'exchange', 'kept', 'a', 'b', 'pub', 'tt', 'mode', 'cat', 'sec', 'q', 'v', 'hb', 'ha']].assign(mode=lambda d: d['mode'].str[:20], sec=lambda d: d['sec'].str[:12]), 6)

    def cases():
        print('\n=== C. cases side by side')
        for s, side in (('GENUSPOWER', 'BUY'), ('CONFIPET', 'BUY'), ('DIAMONDYD', 'BUY'), ('EUROPRATIK', 'BUY'), ('JARO', 'BUY'), ('STYLAMIND', 'BUY'), ('513119', 'BUY'), ('523323', 'BUY'), ('HEGAM', 'BUY'), ('IMAGICAA', 'BUY'), ('PNCINFRA', 'BUY'), ('539598', 'BUY'),
                        ('EBGNG', 'SELL'), ('GALLANTT', 'SELL'), ('USHAMART', 'SELL'), ('INDOTECH', 'SELL'), ('532141', 'SELL'), ('AQYLON', 'SELL'), ('BHARTIARTL', 'BUY'), ('BOSCH-HCIL', 'SELL'), ('SWANDEF', 'SELL'), ('LOTUSDEV', 'SELL')):
            i = P.loc[P['symbol'].eq(s), 'iss']
            if i.empty: print(s, 'none'); continue
            i = i.iloc[0]
            f = P[P['iss'].eq(i) & P['side'].eq(side) & P['is_market']].sort_values('v', ascending=False).head(9)
            print('---', s, side); show(f.assign(mode=f['mode_raw'].astype(str).str[:18])[['a', 'b', 'pub', 'who', 'person_role', 'q', 'cr', 'px', 'hb', 'ha', 'exchange', 'app_id', 'mode', 'cross_with']].assign(cross_with=lambda d: d['cross_with'].notna()))
            x = X[X['iss'].eq(i) & X['side'].eq(side) & (X['d'] >= f['a'].min() - pd.Timedelta(days=15))].sort_values('q', ascending=False).head(10)
            show(x[['d', 'who', 'is_promoter', 'route', 'q', 'shares_before', 'shares_after', 'pct_after']])

    for f in (dup, member, held, cases):
        try:
            f()
        except Exception:
            print('ERR', f.__name__, traceback.format_exc()[-900:])
