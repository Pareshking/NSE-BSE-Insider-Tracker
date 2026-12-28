"""Filings auditor, question set 4: the raw rows behind the findings, pledge doubles, stake rows on both exchanges, sales on no page. No names printed."""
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
    sc = {i: k + 1 for k, i in enumerate(sorted(set(T['id']) | set(X['id'])))}
    P['who'] = P['id'].map(sc); X['who'] = X['id'].map(sc)
    S = pd.concat([read('clean/current/shareholding.parquet'), read('clean/current/bse_shareholding.parquet')], ignore_index=True)
    S['iss'], S['qe'], S['tot'] = S['isin'].astype(str).str[:7], D(S['quarter_end']), N(S['total_shares'])
    U = read('clean/current/universe.parquet'); sym = {}
    for d in (U, T):
        for c in ('nse_symbol', 'bse_code', 'symbol'):
            if c in d: sym.update({str(s): str(i)[:7] for s, i in zip(d[c], d['isin']) if s is not None and s == s and str(i).startswith('IN')})
    nm = {v: k for k, v in sym.items()}; nm.update({v: k for k, v in sym.items() if not k.isdigit()})
    B = pd.concat([read('clean/current/sast.parquet').assign(t='nse'), read('clean/current/bse_sast.parquet').assign(t='bse')], ignore_index=True)
    B['iss'], B['d'], B['pub'] = B['isin'].astype(str).str[:7], D(B['trade_date_to']), D(B['broadcast_ts'])
    for c in ('shares_acquired', 'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct'): B[c] = N(B[c])
    prom = P['person_role'].isin(['promoter', 'promoter_group'])
    ref = P['pub'].max(); print('latest publication', ref)

    def raw():
        print('\n=== R. raw rows as the exchanges sent them')
        fr = [read(k).assign(exchange=ex) for ex in ('nse', 'bse') for k in keys(f'archive/canonical/{ex}/') if 'insider' in k and k.endswith('.parquet')]
        A = pd.concat(fr, ignore_index=True)
        for c in ('quantity', 'value', 'holding_before', 'holding_after'): A[c + '_n'] = N(A['canonical_' + c].astype('string').str.replace(',', ''))
        A['iss'] = A['canonical_symbol'].astype(str).map(sym)
        kept = set(T['source_id']); prim = set(P['source_id'])
        A['kept'], A['counted'] = A['canonical_event_id'].isin(kept), A['canonical_event_id'].isin(prim)
        for s, q in (('JSL', 815607), ('JSL', 361328), ('NPST', 49032), ('NPST', 82313), ('FSL', 170000), ('INDOMIM', 120000), ('EUROBOND', 134492), ('504746', 50000), ('PINELABS', 55000), ('SSRETAIL', 8000), ('SBCL', 86750), ('GALLANTT', 17154), ('GENUSPOWER', 2482501), ('ONESOURCE', 200000), ('MTARTECH', 60000), ('MSPL', 578700), ('RAMCOSYS', 1020000)):
            z = A[A['iss'].eq(sym.get(s, '-')) & A['quantity_n'].eq(q)]
            print(s, q); show(z[['exchange', 'canonical_transaction_date_from', 'canonical_transaction_date_to', 'canonical_broadcast_date', 'canonical_transaction_type', 'canonical_mode', 'quantity_n', 'value_n', 'holding_before_n', 'holding_after_n', 'canonical_app_id', 'typeOfSubmission', 'kept', 'counted']].rename(columns=lambda c: c.replace('canonical_', '').replace('transaction_', '')), 6)

    def opposite():
        print('\n=== O. the large buys left out: did another insider or promoter sell the same shares?')
        for s, d in (('RAMCOSYS', '2026-02-03'), ('KPIGREEN', '2025-12-30'), ('509675', '2025-12-29'), ('PAISALO', '2026-06-01'), ('NATCOPHARM', '2026-10-13'), ('STLNETWORK', '2026-12-03'), ('AARNAV', '2026-12-15'), ('TVTODAY', '2026-11-11'), ('MAXESTATES', '2026-12-08'), ('MAHSEAMLES', '2026-06-30')):
            i = sym.get(s); z = P[P['iss'].eq(i) & ((P['b'] - pd.Timestamp(d)).abs().dt.days <= 5) & P['side'].notna()]; x = X[X['iss'].eq(i) & ((X['d'] - pd.Timestamp(d)).abs().dt.days <= 5)]
            print('--', s, d); show(z.sort_values('q', ascending=False)[['b', 'who', 'side', 'kind', 'person_role', 'q', 'cr', 'px', 'hb', 'ha']], 6); show(x.sort_values('q', ascending=False)[['d', 'who', 'is_promoter', 'side', 'route', 'q', 'shares_before', 'shares_after']], 4)

    def pledge():
        print('\n=== P. pledges counted twice')
        I = P[P['kind'].isin(['pledge_create', 'pledge_revoke', 'pledge_invoke']) & (P['q'] > 0)].copy()
        s = S[S['tot'] > 0].drop_duplicates('iss', keep='last').set_index('iss')['tot']
        I['pc'] = (I['q'] / I['iss'].map(s) * 100).round(2); I['mv'] = I['marks']
        k = ['iss', 'id', 'kind', 'q']
        z = I[I.duplicated(k, keep=False)].copy(); z['g'] = z.groupby(k).ngroup(); z['days'] = z.groupby('g')['b'].transform(lambda x: (x.max() - x.min()).days); z['n'] = z.groupby('g')['q'].transform('size')
        z = z[z['days'] <= 45]; print('same person, kind and shares within 45 days: groups', z['g'].nunique()); show(z.sort_values(['pc', 'g'], ascending=False)[['g', 'symbol', 'who', 'exchange', 'kind', 'a', 'b', 'pub', 'q', 'pc', 'cr', 'hb', 'ha', 'app_id', 'n']], 50)
        k = ['iss', 'kind', 'q', 'b']; z = I[I.duplicated(k, keep=False)].copy(); z['g'] = z.groupby(k).ngroup(); z = z[z.groupby('g')['id'].transform('nunique') > 1]
        print('same day, kind and shares under two names', z['g'].nunique()); show(z[z['pc'] >= .5].sort_values(['pc', 'g'], ascending=False)[['g', 'symbol', 'who', 'exchange', 'kind', 'b', 'pub', 'q', 'pc', 'hb', 'ha', 'app_id']], 30)
        for x in ('ESSARSHPNG', '504028', 'CURAA', 'MAGNUM', 'AFCONS', 'SICALLOG', '505712', 'STEELXIND'):
            i = sym.get(x); z = I[I['iss'].eq(i)]; print('--', x, 'list:', '; '.join(f"{a.date()} {b:.0f}" for a, b in zip(D(S.loc[S['iss'].eq(i), 'quarter_end']), N(S.loc[S['iss'].eq(i), 'promoter_encumbered_shares']))))
            show(z.sort_values('b')[['kind', 'a', 'b', 'pub', 'who', 'person_role', 'q', 'pc', 'hb', 'ha', 'exchange', 'app_id', 'mode_raw', 'transaction_type_raw']], 9)

    def stakes():
        print('\n=== S. one stake filing shown from both exchanges, or from a filing and the depository')
        L = B[B['held_back_reason'].isna() & B['d'].notna() & B['iss'].str.startswith('IN')].copy()
        L['mv'] = L['shares_acquired'].where(L['shares_acquired'] > 0, L['shares_sold']); L['pf'] = L['pct_acquired'].where(L['pct_acquired'] > 0, L['pct_sold']); L['sd'] = np.where(L['shares_acquired'] > 0, 'BUY', 'SELL')
        L = L[L['mv'] > 0]; L['src'] = L['source'].fillna('filing'); L['who'] = L['acquirer_id'].astype(str)
        on = L['on_nse'].astype('boolean').fillna(False).astype(bool); print('on_nse', L[L['t'].eq('bse')]['on_nse'].value_counts(dropna=False).to_dict())
        a, b = L[L['t'].eq('nse')].reset_index(names='k'), L[L['t'].eq('bse') & ~on].reset_index(names='j')
        m = a.merge(b, on=['iss', 'mv', 'sd'], suffixes=('', '_b')); m = m[(m['d'] - m['d_b']).abs().dt.days <= 12]
        w = lambda s: {x for x in str(s).split('-') if len(x) > 2 and x not in ('ltd', 'limited', 'private', 'pvt')}
        m['name'] = [len(w(x) & w(y)) >= 2 or x == y for x, y in zip(m['who'], m['who_b'])]
        m = m.sort_values(['name', 'pf'], ascending=False).drop_duplicates('j')
        print('BSE rows not marked as NSE\'s, with an NSE row of the same shares and side near', len(m), 'name agrees', int(m['name'].sum()), 'source', m[m['name']]['src_b'].value_counts().to_dict())
        show(m[m['name']][['symbol', 'd', 'd_b', 'pub', 'pub_b', 'sd', 'mode', 'mode_b', 'src_b', 'mv', 'pf', 'post_stake_pct', 'post_stake_pct_b', 'is_promoter', 'is_promoter_b']], 45)
        r = m[m['name'] & (m['pub_b'] >= ref - pd.Timedelta(days=30))]; print('published in the last 30 days', len(r))
        L = L[~(L['t'].eq('bse') & L['on_nse'].astype('boolean').fillna(False).astype(bool))]
        k = ['iss', 'who', 'sd', 'mv']; z = L[L['t'].eq('bse')]; z = z[z.duplicated(k, keep=False)].copy(); z['g'] = z.groupby(k).ngroup(); z = z[z.groupby('g')['d'].transform(lambda x: (x.max() - x.min()).days) <= 30]; z = z[z.duplicated('g', keep=False)]
        same = z.groupby('g')['post_stake_pct'].transform(lambda x: x.max() - x.min() < .02); print('BSE table alone, same holder and shares within 30 days', z['g'].nunique(), 'and the same stake after', z[same]['g'].nunique()); show(z[same].sort_values(['pf', 'g'], ascending=False)[['g', 'symbol', 'd', 'pub', 'sd', 'mode', 'src', 'mv', 'pf', 'post_stake_pct', 'is_promoter']], 30)
        s = S[S['tot'] > 0][['iss', 'qe', 'tot']].drop_duplicates(['iss', 'qe'], keep='last').sort_values('qe'); L = pd.merge_asof(L.sort_values('d'), s, left_on='d', right_on='qe', by='iss', direction='nearest'); L['wa'] = L['shares_after'] / L['tot'] * 100
        z = L[(L['post_stake_pct'].fillna(0) == 0) & (L['wa'] > .5) & (L['wa'] < 100)]; print('stake after filed as 0 or blank beside a holding', len(z), 'exactly 0', int(z['post_stake_pct'].eq(0).sum())); show(z[z['post_stake_pct'].eq(0)].sort_values('d', ascending=False)[['symbol', 't', 'src', 'd', 'pub', 'sd', 'mode', 'mv', 'pf', 'shares_after', 'post_stake_pct', 'wa', 'is_promoter']], 30)
        z = L[(L['post_stake_pct'] > .5) & (L['wa'] > .5) & ((L['wa'] / L['post_stake_pct'] > 1.5) | (L['wa'] / L['post_stake_pct'] < .67)) & ((L['tot'] - L['shares_after']) > 0)]
        z = z[(L['mv'] / L['tot'] * 100 / L['pf']).reindex(z.index).between(.9, 1.1)]; print('stake after is another figure than the shares say, while the move agrees', len(z)); show(z.sort_values('d', ascending=False)[['symbol', 't', 'src', 'd', 'pub', 'sd', 'mode', 'mv', 'pf', 'shares_after', 'post_stake_pct', 'wa', 'is_promoter']].round(2), 45)

    def nowhere():
        print('\n=== U. promoters\' market trades at the depository found in no table of the site')
        DL = read('clean/current/deals.parquet'); DL = DL.assign(iss=DL['isin'].astype(str).str[:7], d=D(DL['date']), q=N(DL['quantity']))
        snap = read('artifacts/company_snapshot.parquet'); last = N(snap['latest_close']).groupby(snap['isin'].astype(str).str[:7]).first(); qpx = P[P['px'] > 0].groupby('iss')['px'].median()
        d = X[X['is_promoter'].astype(bool) & X['route'].eq('market')]
        g = d.groupby(['iss', 'side', 'd']).agg(q=('q', 'sum'), n=('q', 'size'), pct=('pct_of_company', 'sum'), who=('who', 'first'), hb=('shares_before', 'max'), ha=('shares_after', 'min')).reset_index()
        g['cr'] = (g['q'] * g['iss'].map(last).fillna(g['iss'].map(qpx)) / 1e7).round(1); rec = []
        for r in g[(g['cr'] >= 1) | g['cr'].isna()].itertuples():
            f = P[P['iss'].eq(r.iss) & P['side'].eq(r.side) & ((P['b'] - r.d).abs().dt.days <= 12)]
            s = B[B['iss'].eq(r.iss) & ((B['d'] - r.d).abs().dt.days <= 15)]
            l = DL[DL['iss'].eq(r.iss) & DL['side'].eq(r.side) & ((DL['d'] - r.d).abs().dt.days <= 5)]
            if f['q'].sum() >= .3 * r.q or len(s) or l['q'].sum() >= .3 * r.q: continue
            o = d[d['iss'].eq(r.iss) & d['side'].ne(r.side) & ((d['d'] - r.d).abs().dt.days <= 7)]['q'].sum()
            rec.append({'symbol': nm.get(r.iss), 'side': r.side, 'd': r.d, 'who': r.who, 'q': r.q, 'n': r.n, 'cr': r.cr, 'pct': r.pct, 'before': r.hb, 'after': r.ha, 'filed_q': f['q'].sum(), 'group_other_side': o})
        o = pd.DataFrame(rec); print('company-days', len(g), 'nowhere', len(o)); show(o.sort_values('cr', ascending=False), 45)
        for s in ('BAJAJHFL', 'AFFLE', 'LOTUSDEV'):
            z = X[X['iss'].eq(sym.get(s)) & X['is_promoter'].astype(bool)]; print('--', s); show(z.sort_values('q', ascending=False)[['d', 'made_public', 'who', 'side', 'route', 'q', 'shares_before', 'shares_after', 'pct_after', 'regulation']], 8)

    def misc():
        print('\n=== M. others')
        M = P[P['is_market'] & (P['q'] > 0)].copy()
        G = pd.concat([read('clean/current/promoter_group.parquet'), read('clean/current/bse_promoter_group.parquet')], ignore_index=True); mem = set(zip(G['isin'].astype(str).str[:7], G['member_id'].astype(str)))
        M['listed'] = [k in mem for k in zip(M['iss'], M['id'])]; M['linked'] = M['promoter_group_id'].notna(); r = M['person_role'].isin(['promoter', 'promoter_group'])
        print('role against the promoter list', pd.crosstab([r.rename('role_promoter')], [M['listed'], M['linked']]).to_string())
        print('in the list, not read as promoter: Cr', round(M[M['listed'] & ~r & ~M['linked']]['v'].sum() / 1e7, 1)); show(M[M['listed'] & ~r & ~M['linked']].sort_values('v', ascending=False)[['symbol', 'b', 'side', 'person_role', 'q', 'cr', 'ha']], 12)
        c = M[M['hb'].notna() & M['ha'].notna()].sort_values(['iss', 'id', 'b', 'a', 'pub']); n = ok = 0; br = []
        for _, g in c.groupby(['iss', 'id']):
            if len(g) < 2: continue
            s = set(g['ha']) ; first = g['b'].min()
            for x in g[g['b'] > first].itertuples(): n += 1; ok += x.hb in s or any(abs(x.hb - y) <= 1 for y in s)
        print('chain: a later trade starts where an earlier one of the person ended', ok, 'of', n)
        z = P[P['symbol'].isin(['IBULLSLTD', 'SKMEGGPROD'])]; show(z.sort_values('v', ascending=False)[['symbol', 'isin', 'b', 'q', 'cr', 'pct_of_mcap', 'market_cap', 'market_cap_at_trade', 'market_cap_date', 'market_cap_basis']], 6)
        i = sym.get('IBULLSLTD'); show(S[S['iss'].eq(i)].sort_values('qe')[['symbol', 'isin', 'qe', 'tot', 'promoter_holding_pct']], 8)
        i = sym.get('THYROCARE'); show(S[S['iss'].eq(i)].sort_values('qe')[['symbol', 'qe', 'tot', 'promoter_shares', 'promoter_holding_pct', 'promoter_pledged_shares', 'figures_doubt']], 8)
        print('value repairs', T['value_repair'].value_counts().to_dict()); y = T[T['value_repair'].notna() & T['is_primary']]; bad = (y['px'] < N(y['day_low']) * .98) | (y['px'] > N(y['day_high']) * 1.02); print('repaired rows outside the day range', int(bad.sum()), 'of', len(y))
        for w in (30, 90, 365):
            q = M[M['pub'] >= ref - pd.Timedelta(days=w)]; print(w, 'days: market buys Cr', round(q[q['side'].eq('BUY')]['v'].sum() / 1e7), 'sells', round(q[q['side'].eq('SELL')]['v'].sum() / 1e7))

    for f in (raw, opposite, pledge, stakes, nowhere, misc):
        try:
            f()
        except Exception:
            print('ERR', f.__name__, traceback.format_exc()[-900:])
