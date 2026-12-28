"""Filings auditor, question set 3: transfers read as buys, held rows and their proof, unfiled promoter trades, pledges, takeover filings. No names printed."""
import traceback
import numpy as np
import pandas as pd

N = lambda s: pd.to_numeric(s, errors='coerce').astype(float)
D = lambda s: pd.to_datetime(s, errors='coerce', format='mixed').dt.tz_localize(None).dt.normalize()


def show(d, n=40):
    print(d.head(n).to_string(index=False) if len(d) else '  (none)')


def run(read, keys):
    T = read('clean/current/insider_trades.parquet').copy(); X = read('clean/current/depository_trades.parquet').copy()
    X['iss'] = X['isin_filed'].astype(str).str[:7]; X['iss'] = X['isin'].astype(str).str[:7]; X['d'] = D(X['trade_date']); X['q'] = N(X['shares']); X['id'] = X['holder_id'].astype(str)
    T['iss'] = T['isin'].astype(str).str[:7]; T['a'] = D(T['trade_date_from']); T['b'] = D(T['trade_date_to']); T['q'] = N(T['quantity']); T['v'] = N(T['value'])
    T['hb'], T['ha'], T['px'], T['pub'] = N(T['holding_before']), N(T['holding_after']), N(T['price']), D(T['broadcast_date'])
    T['id'] = T['person_id'].astype(str); T['a'] = T['a'].fillna(T['b']); T['cr'] = (T['v'] / 1e7).round(2)
    T['is_market'] = T['is_market'].astype(bool); T['is_primary'] = T['is_primary'].astype(bool)
    P = T[T['is_primary']].copy()
    sc = {i: k + 1 for k, i in enumerate(sorted(set(T['id']) | set(X['id'])))}
    P['who'] = P['id'].map(sc); X['who'] = X['id'].map(sc)
    S = pd.concat([read('clean/current/shareholding.parquet').assign(t='nse'), read('clean/current/bse_shareholding.parquet').assign(t='bse')], ignore_index=True)
    S['iss'], S['qe'], S['tot'] = S['isin'].astype(str).str[:7], D(S['quarter_end']), N(S['total_shares'])
    U = read('clean/current/universe.parquet'); sym = {}
    for d in (U, T):
        for c in ('nse_symbol', 'bse_code', 'symbol'):
            if c in d:
                sym.update({str(s): str(i)[:7] for s, i in zip(d[c], d['isin']) if s is not None and s == s and str(i).startswith('IN')})
    nm = {v: k for k, v in sym.items()}; nm.update({v: k for k, v in sym.items() if not k.isdigit()})
    prom = P['person_role'].isin(['promoter', 'promoter_group'])
    snap = read('artifacts/company_snapshot.parquet'); last = N(snap['latest_close']).groupby(snap['isin'].astype(str).str[:7]).first()
    B = pd.concat([read('clean/current/sast.parquet').assign(t='nse'), read('clean/current/bse_sast.parquet').assign(t='bse')], ignore_index=True)
    B['iss'], B['d'], B['pub'] = B['isin'].astype(str).str[:7], D(B['trade_date_to']), D(B['broadcast_ts'])
    for c in ('shares_acquired', 'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct'):
        B[c] = N(B[c])
    G = pd.concat([read('clean/current/promoter_group.parquet'), read('clean/current/bse_promoter_group.parquet')], ignore_index=True)
    G['iss'], G['qe'], G['n'], G['id'] = G['isin'].astype(str).str[:7], D(G['quarter_end']), N(G['shares']), G['member_id'].astype(str)
    G = G.sort_values('submission_date'); G['nn'] = G.groupby(['iss', 'qe', 'id', 'event_id'])['n'].transform('sum')
    W = G.drop_duplicates(['iss', 'qe', 'id'], keep='last').pivot_table(index=['iss', 'id'], columns='qe', values='nn', aggfunc='last')

    def transfers():
        print('\n=== T. promoters buying from promoters: the day\'s market buys of the group against its market sales, several to one')
        m = P[P['is_market'] & prom & (P['q'] > 0) & P['side'].notna()]
        out = []
        for i, g in m.groupby('iss'):
            b, s = g[g['side'].eq('BUY')], g[g['side'].eq('SELL')]
            if b.empty or s.empty: continue
            for d in sorted(set(b['b'])):
                x, y = b[b['b'].eq(d)], s[(s['b'] - d).abs().dt.days <= 3]
                y0 = y[y['b'].eq(d)] if y['b'].eq(d).any() else y
                for yy in (y0, y):
                    if yy.empty: continue
                    qb, qs = x['q'].sum(), yy['q'].sum(); pb, ps = x['v'].sum() / qb, yy['v'].sum() / qs
                    if abs(qb - qs) <= .02 * max(qb, qs) and abs(pb - ps) <= .03 * ps:
                        out.append({'symbol': nm.get(i), 'day': d, 'buyers': len(x), 'sellers': len(yy), 'bought': qb, 'sold': qs, 'pb': round(pb, 2), 'ps': round(ps, 2), 'cr': round(x['v'].sum() / 1e7, 2), 'pub': x['pub'].max(), 'mode': '/'.join(sorted(set(x['mode_raw'].astype(str).str[:15])))}); break
        o = pd.DataFrame(out); print(len(o), 'Cr', o['cr'].sum() if len(o) else 0); show(o.sort_values('cr', ascending=False), 40)
        for s in ('GENUSPOWER', 'JINDALSTEL', 'MARATHON'):
            i = sym.get(s); print(s); show(P[P['iss'].eq(i) & (P['b'] >= '2026-01-01') & P['side'].notna()].sort_values('v', ascending=False)[['a', 'b', 'pub', 'who', 'side', 'kind', 'person_role', 'q', 'cr', 'px', 'hb', 'ha', 'mode_raw', 'marks']], 14)

    def offers():
        print('\n=== O. buys during an open offer at the offer price: shares tendered, filed as a market purchase')
        O = read('clean/current/tenders.parquet').copy(); print(O['offer_type'].value_counts().to_dict())
        O['iss'], O['o'], O['c'], O['p'] = O['isin'].astype(str).str[:7], D(O['offer_open']), D(O['offer_close']), N(O['offer_price'])
        m = P[P['is_market'] & (P['q'] > 0)].merge(O[['iss', 'offer_type', 'o', 'c', 'p', 'shares_sought', 'shares_tendered']], on='iss')
        m = m[(m['b'] >= m['o'] - pd.Timedelta(days=150)) & (m['b'] <= m['c'] + pd.Timedelta(days=60)) & ((m['px'] / m['p'] - 1).abs() < .0015)]
        print(len(m)); show(m.sort_values('v', ascending=False)[['symbol', 'a', 'b', 'pub', 'side', 'person_role', 'q', 'cr', 'px', 'offer_type', 'o', 'c', 'p', 'shares_tendered', 'mode_raw']], 40)
        z = P[P['is_market'] & P['side'].eq('BUY') & ((P['b'] - P['a']).dt.days >= 3) & (P['v'] > 1e7)]
        z = z[(z['px'].round(2) % 1 == 0)]; print('large buys over 3+ days at one whole-rupee price'); show(z.sort_values('v', ascending=False)[['symbol', 'a', 'b', 'pub', 'person_role', 'q', 'cr', 'px', 'day_low', 'day_high', 'mode_raw']], 25)

    def held():
        print('\n=== H. market trades left out: the reason, and the proof from the promoter lists and the depository')
        fr = [read(k).assign(exchange=ex) for ex in ('nse', 'bse') for k in keys(f'archive/canonical/{ex}/') if 'insider' in k and k.endswith('.parquet')]
        A = pd.concat(fr, ignore_index=True)
        def first(*cs):
            o = pd.Series(None, index=A.index, dtype=object)
            for c in cs:
                if c in A: o = o.where(o.notna() & o.astype(str).ne(''), A[c])
            return o
        dd = lambda s, **k: pd.to_datetime(s, errors='coerce', format='mixed', **k).dt.tz_localize(None).dt.normalize()
        A['b'], A['a'] = dd(first('canonical_transaction_date_to', 'acqtoDt', 'canonical_transaction_date')), dd(first('canonical_transaction_date_from', 'acqfromDt', 'canonical_transaction_date'))
        A['pub'] = dd(first('canonical_broadcast_date', 'broadcastDt'), dayfirst=True)
        for c, k in (('q', 'quantity'), ('v', 'value'), ('hb', 'holding_before'), ('ha', 'holding_after')):
            A[c] = N(A['canonical_' + k].astype('string').str.replace(',', ''))
        A['mode'], A['tt'], A['sec'] = first('canonical_mode').astype(str), first('canonical_transaction_type').astype(str), first('secType', 'security_type').astype(str)
        A['s'], A['cat'] = first('canonical_symbol', 'symbol', 'security_code').astype(str), first('canonical_person_category').astype(str)
        A['iss'] = A['s'].map(sym); A['side'] = np.where(A['tt'].str.contains('BUY|ACQ|PURCH', case=False), 'BUY', np.where(A['tt'].str.contains('SELL|DISP|SALE', case=False), 'SELL', ''))
        from insiders_clean.entities import entity_key
        m = A[(A['b'] >= '2025-10-08') & ~A['canonical_event_id'].isin(set(T['source_id'])) & A['mode'].str.contains('market|block|bulk', case=False) & ~A['mode'].str.contains('off', case=False) & A['iss'].notna() & (A['q'] > 0)
              & A['side'].ne('') & ~A['sec'].str.contains('debent|warrant|futur|option|deriv|unit|adr|gdr|prefer', case=False)].copy()
        idx = {k: (g['q'].to_numpy(), g['b'].to_numpy()) for k, g in T[T['side'].notna() & (T['q'] > 0)].groupby(['iss', 'side'])}
        xd = {k: (g['q'].to_numpy(), g['d'].to_numpy()) for k, g in X.groupby(['iss', 'side'])}
        def near(ix, r, n):
            t = ix.get((r.iss, r.side))
            return t is not None and bool(((np.abs(t[0] - r.q) <= max(1, r.q * .001)) & (np.abs((t[1] - np.datetime64(r.b)).astype('timedelta64[D]').astype(int)) <= n)).any())
        m = m[[not near(idx, r, 10) for r in m.itertuples()]].copy()
        m['id'] = m['canonical_person'].map(lambda v: entity_key(v)); m['dep'] = [near(xd, r, 7) for r in m.itertuples()]
        fr = []
        for k in keys('prices/daily/'):
            if k.endswith('.parquet') and k[-15:-8] >= '2025-10':
                p = read(k); p = p.assign(d=D(p['date']), lo=N(p['low']), hi=N(p['high']), vol=N(p['volume']), iss=p['isin'].astype(str).str[:7], c7=p['isin'].astype(str).str[7:9])
                fr.append(p[p['c7'].eq('01') & p['iss'].isin(set(m['iss'])) & (p['vol'] > 0)].groupby(['iss', 'd']).agg(lo=('lo', 'min'), hi=('hi', 'max'), vol=('vol', 'sum')).reset_index())
        V = pd.concat(fr); V = {i: g.set_index('d').sort_index() for i, g in V.groupby('iss')}
        rows = []
        for r in m.itertuples():
            g = V.get(r.iss); g = g[(g.index >= (r.a if pd.notna(r.a) else r.b)) & (g.index <= r.b)] if g is not None else None
            lo, hi, vo = (g['lo'].min(), g['hi'].max(), g['vol'].sum()) if g is not None and len(g) else (np.nan, np.nan, np.nan)
            px = r.v / r.q; why = []
            if r.hb > 0 and r.ha / r.hb > 20: why.append('jump')
            if not px > 0: why.append('novalue')
            elif lo == lo and not lo * .8 <= px <= hi * 1.2: why.append('price')
            if (('sale' in r.mode.lower() or 'sell' in r.mode.lower()) and r.side == 'BUY') or ('purch' in r.mode.lower() and r.side == 'SELL'): why.append('mode')
            if r.b > r.pub: why.append('date')
            hc = abs((r.ha - r.hb) * (1 if r.side == 'BUY' else -1) - r.q) <= max(1, .01 * r.q); why += [] if hc else ['holding']
            mid = (lo + hi) / 2; cr = r.q * mid / 1e7
            key = (r.iss, r.id); lst = ''
            if key in W.index:
                w = W.loc[key].dropna(); aft = w[w.index >= r.b]; bef = w[w.index < r.b]
                lst = f"{bef.iloc[-1] if len(bef) else np.nan:.0f}>{aft.iloc[0] if len(aft) else np.nan:.0f}"
                if (len(aft) and abs(aft.iloc[0] - r.ha) <= 1) or (len(bef) and abs(bef.iloc[-1] - r.hb) <= 1): lst += ' ok'
            rows.append({'s': r.s, 'ex': r.exchange, 'a': r.a, 'b': r.b, 'pub': r.pub, 'side': r.side, 'cat': r.cat[:14], 'q': r.q, 'px': round(px, 2), 'lo': lo, 'hi': hi, 'vol': vo, 'true_cr': round(cr, 2), 'hb': r.hb, 'ha': r.ha, 'why': '+'.join(why) or '?', 'dep': r.dep, 'list': lst})
        R = pd.DataFrame(rows); R['iss'] = R['s'].map(sym)
        R = R.sort_values('ex', ascending=False).drop_duplicates(['iss', 'side', 'q', 'hb']).drop(columns='iss')
        print('distinct trades left out', len(R)); print(R.groupby(['side', 'why'])['true_cr'].agg(['size', 'sum']).round(1).to_string())
        print('proved by a promoter list', int(R['list'].str.contains('ok').sum()), 'Cr', R[R['list'].str.contains('ok')].groupby('side')['true_cr'].sum().round(1).to_dict())
        print('BUY'); show(R[R['side'].eq('BUY')].sort_values('true_cr', ascending=False), 60); print('SELL'); show(R[R['side'].eq('SELL')].sort_values('true_cr', ascending=False), 40)

    def unfiled():
        print('\n=== U. promoters\' market trades at the depository in companies with no insider row that side: do the site\'s other tables have them?')
        DL = read('clean/current/deals.parquet'); DL = DL.assign(iss=DL['isin'].astype(str).str[:7], d=D(DL['date']), q=N(DL['quantity']))
        d = X[X['is_promoter'].astype(bool) & X['route'].eq('market')]
        g = d.groupby(['iss', 'side', 'd']).agg(q=('q', 'sum'), n=('q', 'size'), pct=('pct_of_company', 'sum'), reg=('regulation', lambda s: s.notna().any())).reset_index()
        g['cr'] = (g['q'] * g['iss'].map(last) / 1e7).round(1); g['symbol'] = g['iss'].map(nm)
        g = g[g['cr'] >= 5]; rec = []
        for r in g.itertuples():
            f = P[P['iss'].eq(r.iss) & P['side'].eq(r.side) & ((P['b'] - r.d).abs().dt.days <= 10)]
            if f['q'].sum() >= .5 * r.q: continue
            s = B[B['iss'].eq(r.iss) & ((B['d'] - r.d).abs().dt.days <= 10) & (B['shares_acquired'] if r.side == 'BUY' else B['shares_sold']).gt(0)]
            l = DL[DL['iss'].eq(r.iss) & DL['side'].eq(r.side) & ((DL['d'] - r.d).abs().dt.days <= 4)]
            opp = X[X['iss'].eq(r.iss) & X['is_promoter'].astype(bool) & X['side'].ne(r.side) & ((X['d'] - r.d).abs().dt.days <= 7)]
            w = W[W.index.get_level_values(0) == r.iss].sum()
            rec.append({'symbol': r.symbol, 'side': r.side, 'd': r.d, 'q': r.q, 'cr': r.cr, 'pct': r.pct, 'filed_q': f['q'].sum(), 'stake_rows': len(s), 'stake_kind': '/'.join(sorted(set(s['mode'].astype(str).str[:12])))[:40], 'deal_q': l['q'].sum(), 'other_side_group': opp['q'].sum(), 'reg29': r.reg, 'group_by_q': ' '.join(f'{v / 1e7:.2f}' for v in w[w.index >= '2025-09-30'])})
        o = pd.DataFrame(rec); print(len(o)); show(o.sort_values('cr', ascending=False), 70)

    def pledges():
        print('\n=== P. pledges: events against the quarter-end pledge in the shareholding filing')
        E = pd.concat([read('clean/current/encumbrances.parquet').assign(t='nse'), read('clean/current/bse_encumbrances.parquet').assign(t='bse')], ignore_index=True)
        E['iss'], E['d'], E['q'] = E['isin'].astype(str).str[:7], D(E['event_from']), N(E['shares'])
        print('types', E.groupby(['t', 'event_type', 'encumbrance_type']).size().to_string())
        for c in ('encumbered_shares', 'pre_event_holding', 'post_event_holding'): E[c] = N(E[c])
        s = S[S['tot'] > 0].sort_values(['qe', 'submission_date']).drop_duplicates(['iss', 'qe'], keep='last').copy()
        s['pl'], s['en'], s['ps'], s['pp'] = N(s['promoter_pledged_shares']), N(s['promoter_encumbered_shares']), N(s['promoter_shares']), N(s['promoter_pledge_pct'])
        I = P[P['kind'].isin(['pledge_create', 'pledge_revoke', 'pledge_invoke']) & (P['q'] > 0)].copy(); I['d'] = I['b']
        I['sq'] = I['q'] * np.where(I['kind'].eq('pledge_create'), 1, -1)
        E['sq'] = E['q'] * np.where(E['event_type'].astype(str).str.startswith('Cre'), 1, -1)
        qs = [pd.Timestamp(x) for x in ('2025-09-30', '2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30')]; rec = []
        for i in set(E['iss']) | set(I['iss']):
            z = s[s['iss'].eq(i)].set_index('qe')
            for a, b in zip(qs[:-1], qs[1:]):
                if a not in z.index or b not in z.index: continue
                A_, B_ = z.loc[a], z.loc[b]
                if not .98 < B_['tot'] / A_['tot'] < 1.02: continue
                e, f = E[E['iss'].eq(i) & (E['d'] > a) & (E['d'] <= b)], I[I['iss'].eq(i) & (I['d'] > a) & (I['d'] <= b)]
                if e.empty and f.empty: continue
                rec.append({'symbol': nm.get(i), 'q': str(b.date()), 'tot': B_['tot'], 'pl0': A_['pl'], 'pl1': B_['pl'], 'en0': A_['en'], 'en1': B_['en'], 'chg_en': B_['en'] - A_['en'], 'reg31': e['sq'].sum() if len(e) else np.nan, 'pit': f['sq'].sum() if len(f) else np.nan, 'inv': f.loc[f['kind'].eq('pledge_invoke'), 'q'].sum(), 'pp': B_['pp']})
        R = pd.DataFrame(rec); tol = (R['tot'] * .001)
        for c in ('reg31', 'pit'):
            t = R[c].notna() & R['chg_en'].notna(); ok = ((R[c] - R['chg_en']).abs() <= tol); print(c, 'company-quarters', int(t.sum()), 'agree within 0.1% of the company', int((t & ok).sum()))
        R['gap'] = ((R['pit'].fillna(R['reg31']) - R['chg_en']) / R['tot'] * 100).round(2); R['pit_pct'], R['chg_pct'] = (R['pit'] / R['tot'] * 100).round(2), (R['chg_en'] / R['tot'] * 100).round(2)
        bad = R[(((R['reg31'] - R['chg_en']).abs() > tol) | R['reg31'].isna()) & (((R['pit'] - R['chg_en']).abs() > tol) | R['pit'].isna())]
        show(bad[bad['gap'].abs() > 1].reindex(bad['gap'].abs().sort_values(ascending=False).index).dropna(subset=['gap']), 45)
        print('pledges filed created this quarter, list says none pledged'); show(R[(R['q'].eq('2026-09-30')) & (R['en1'].fillna(0) == 0) & (R['pit'].fillna(0) + R['reg31'].fillna(0) > 0)].sort_values('pit', ascending=False), 25)
        E['post'] = E['encumbered_shares']; same = E[E['iss'].notna()].sort_values('d')
        t = E.dropna(subset=['q', 'encumbered_shares']); print('Reg 31: release leaves more encumbered than held', int((t['encumbered_shares'] > t['post_event_holding'] * 1.01).sum()), 'of', len(t))
        c = t[t['event_type'].astype(str).str.startswith('Cre') & (t['encumbered_shares'] < t['q'] * .99)]; print('created but less encumbered after than created', len(c)); show(c.assign(pc=N(c['pct_of_company'])).sort_values('pc', ascending=False)[['symbol', 'bse_code', 't', 'd', 'q', 'pc', 'encumbered_shares', 'post_event_holding']], 15)
        z = s[(s['pl'] > s['ps'] * 1.001)]; print('more pledged than held in shareholding', len(z)); show(z[['symbol', 'qe', 'pl', 'ps', 'pp', 't']], 10)
        s['w'] = s['pl'] / s['ps'] * 100; z = s[(s['w'] - s['pp']).abs() > .1]; print('pledge % does not follow from shares', len(z), 'of', int(s['pp'].notna().sum())); show(z[['symbol', 'qe', 'pl', 'ps', 'w', 'pp', 't']], 10)
        l = s[s['pl'] > 0].copy(); g = G.assign(pg=N(G['pledged_shares'])).groupby(['iss', 'qe', 'event_id'])['pg'].sum().groupby(level=[0, 1]).last(); l['mem'] = [g.get((i, q), np.nan) for i, q in zip(l['iss'], l['qe'])]
        z = l[l['mem'].notna() & ((l['mem'] - l['pl']).abs() > l['pl'] * .01)]; print('pledge total against the sum of the members', int(l['mem'].notna().sum()), 'differ', len(z)); show(z[z['qe'] >= '2026-06-30'].sort_values('pp', ascending=False)[['symbol', 'qe', 'pl', 'mem', 'en', 'ps', 'pp', 't']], 20)

    def stakes():
        print('\n=== S. takeover filings against shares in issue and the depository')
        L = B[B['held_back_reason'].isna() & B['d'].notna()].copy()
        s = S[S['tot'] > 0][['iss', 'qe', 'tot']].drop_duplicates(['iss', 'qe'], keep='last').sort_values('qe')
        L = pd.merge_asof(L.sort_values('d'), s, left_on='d', right_on='qe', by='iss', direction='nearest')
        src = L['source'].fillna('filing') if 'source' in L else 'filing'; L['src'] = src
        L['mv'] = L['shares_acquired'].where(L['shares_acquired'] > 0, L['shares_sold']); L['pf'] = L['pct_acquired'].where(L['pct_acquired'] > 0, L['pct_sold'])
        L['w_after'], L['w_mv'] = L['shares_after'] / L['tot'] * 100, L['mv'] / L['tot'] * 100
        c = ['symbol', 't', 'src', 'd', 'pub', 'action_type', 'mode', 'mv', 'pf', 'w_mv', 'shares_after', 'post_stake_pct', 'w_after', 'tot']
        L['mode'] = L['mode'].astype(str).str[:18]
        t = L['w_after'].notna() & (L['post_stake_pct'] > 0); bad = t & ((L['w_after'] - L['post_stake_pct']).abs() > 1) & ((L['w_after'] / L['post_stake_pct'] - 1).abs() > .1)
        print('stake after tested', int(t.sum()), 'off over a point and 10%', int(bad.sum())); show(L[bad].assign(g=(L['w_after'] - L['post_stake_pct']).abs()).sort_values('g', ascending=False)[c].round(2), 50)
        t = L['w_mv'].notna() & (L['pf'] > 0); bad2 = t & ~bad & ((L['w_mv'] - L['pf']).abs() > .5) & ((L['w_mv'] / L['pf'] - 1).abs() > .15)
        print('% moved tested', int(t.sum()), 'off', int(bad2.sum())); show(L[bad2].assign(g=(L['w_mv'] - L['pf']).abs()).sort_values('g', ascending=False)[c].round(2), 45)
        F = L[L['src'].ne('depository') & (L['mv'] > 0)].reset_index(names='k'); F['id'] = F['acquirer_id'].astype(str); F['sd'] = np.where(F['shares_acquired'] > 0, 'BUY', 'SELL')
        m = F.merge(X[['iss', 'id', 'd', 'q', 'side', 'route', 'shares_after', 'pct_after']], on=['iss', 'id'], suffixes=('', '_x')); m = m[((m['mv'] - m['q']).abs() <= 1) & ((m['d'] - m['d_x']).abs().dt.days <= 7)]
        m['same'] = m['sd'].eq(m['side']); m = m.sort_values('same', ascending=False).drop_duplicates('k')
        print('matched to one depository trade', len(m), 'opposite side', int((~m['same']).sum())); show(m[~m['same']][c + ['side', 'route']], 20)
        z = m[m['same'] & ((m['post_stake_pct'] - N(m['pct_after'])).abs() > 1)]; print('stake after differs by over a point from the depository', len(z)); show(z[c + ['shares_after_x', 'pct_after', 'route']].round(2), 25)
        print(pd.crosstab(m['mode'].str.lower().str[:14], m['route']).to_string())
        k = ['iss', 'mv', 'action_type']; z = L[(L['mv'] > 0)]; z = z[z.duplicated(k, keep=False)].copy()
        z['g'] = z.groupby(k).ngroup(); near = z.groupby('g')['d'].transform(lambda x: (x.max() - x.min()).days <= 20) & z.groupby('g')['t'].transform('nunique').ge(1)
        dup = z[near]; on = dup['on_nse'].astype('boolean').fillna(False) if 'on_nse' in dup else False
        print('same company, shares and side within 20 days: groups', dup['g'].nunique()); dd = dup[~on]; dd = dd[dd.duplicated('g', keep=False)]; print('of them both rows shown', dd['g'].nunique()); dd = dd.assign(who=dd['acquirer_id'].map(lambda v: abs(hash(str(v))) % 10000))
        show(dd.assign(o=dd.groupby('g')['pf'].transform('max')).sort_values(['o', 'g'], ascending=False)[['g', 'symbol', 'who', 't', 'src', 'd', 'pub', 'action_type', 'mode', 'mv', 'pf', 'post_stake_pct', 'is_promoter']], 60)

    def gaps():
        print('\n=== G. all rows of the companies whose lists moved more than filed')
        for s, a, b in (('STYLEBAAZA', '2026-07-01', '2026-09-30'), ('HCLTECH', '2025-12-20', '2026-03-31'), ('GATEWAY', '2025-10-08', '2026-01-10'), ('VPRPL', '2025-12-15', '2026-03-31'), ('ONESOURCE', '2025-12-20', '2026-03-31'), ('THYROCARE', '2026-06-25', '2026-09-30'), ('CSLFINANCE', '2026-06-20', '2026-09-30')):
            z = P[P['iss'].eq(sym.get(s)) & P['b'].between(a, b) & P['person_role'].isin(['promoter', 'promoter_group'])]
            print('---', s, len(z)); show(z.sort_values(['who', 'b'])[['a', 'b', 'pub', 'who', 'side', 'kind', 'q', 'cr', 'px', 'hb', 'ha', 'exchange', 'app_id']], 30)

    for f in (transfers, offers, held, unfiled, pledges, stakes, gaps):
        try:
            f()
        except Exception:
            print('ERR', f.__name__, traceback.format_exc()[-900:])
