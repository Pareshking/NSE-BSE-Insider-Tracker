"""Sceptic 1: the filings findings and their suggested rules. No person named (numbers only)."""
import traceback
import numpy as np
import pandas as pd
N = lambda s: pd.to_numeric(s, errors='coerce').astype(float)
D = lambda s: pd.to_datetime(s, errors='coerce', format='mixed').dt.tz_localize(None).dt.normalize()


def show(d, n=40):
    with pd.option_context('display.width', 250, 'display.max_columns', 60, 'display.max_colwidth', 30, 'display.float_format', lambda v: f'{v:,.2f}'):
        print(d.head(n).to_string(index=False) if len(d) else '  (none)')


def run(read, keys):
    T = read('clean/current/insider_trades.parquet').copy(); X = read('clean/current/depository_trades.parquet').copy()
    X['iss'] = X['isin'].astype(str).str[:7]; X['d'] = D(X['trade_date']); X['q'] = N(X['shares']); X['id'] = X['holder_id'].astype(str)
    T['iss'] = T['isin'].astype(str).str[:7]; T['a'] = D(T['trade_date_from']); T['b'] = D(T['trade_date_to']); T['a'] = T['a'].fillna(T['b'])
    for a, b in (('q', 'quantity'), ('v', 'value'), ('hb', 'holding_before'), ('ha', 'holding_after'), ('px', 'price'), ('lo', 'day_low'), ('hi', 'day_high')): T[a] = N(T[b])
    T['pub'] = D(T['broadcast_date']); T['id'] = T['person_id'].astype(str); T['cr'] = T['v'] / 1e7
    for c in ('is_market', 'is_primary'): T[c] = T[c].astype(bool)
    P = T[T['is_primary']].copy(); DL = read('clean/current/deals.parquet').copy()
    DL['iss'] = DL['isin'].astype(str).str[:7]; DL['d'] = D(DL['date']); DL['q'] = N(DL['quantity']); DL['px'] = N(DL['price'])
    sc = {i: k + 1 for k, i in enumerate(sorted(set(T['id']) | set(X['id'])))}
    P['who'] = P['id'].map(sc); X['who'] = X['id'].map(sc)
    U = read('clean/current/universe.parquet'); sym = {}
    for d in (U, T):
        for c in ('nse_symbol', 'bse_code', 'symbol'):
            if c in d: sym.update({str(s): str(i)[:7] for s, i in zip(d[c], d['isin']) if s is not None and s == s and str(i).startswith('IN')})
    nm = {v: k for k, v in sym.items()}; nm.update({v: k for k, v in sym.items() if not k.isdigit()})
    fr = [read(k).assign(exchange=ex) for ex in ('nse', 'bse') for k in keys(f'archive/canonical/{ex}/') if 'insider' in k and k.endswith('.parquet')]
    A = pd.concat(fr, ignore_index=True)
    def first(*cs):
        o = pd.Series(None, index=A.index, dtype=object)
        for c in cs:
            if c in A: o = o.where(o.notna() & o.astype(str).ne(''), A[c])
        return o
    A['b'], A['a'] = D(first('canonical_transaction_date_to', 'acqtoDt', 'canonical_transaction_date')), D(first('canonical_transaction_date_from', 'acqfromDt', 'canonical_transaction_date'))
    A['pub'] = pd.to_datetime(first('canonical_broadcast_date', 'broadcastDt'), errors='coerce', format='mixed', dayfirst=True).dt.normalize()
    for c, k in (('q', 'quantity'), ('v', 'value'), ('hb', 'holding_before'), ('ha', 'holding_after')): A[c] = N(A['canonical_' + k].astype('string').str.replace(',', ''))
    A['iss'] = first('canonical_symbol', 'symbol', 'security_code').astype(str).map(sym); tt = first('canonical_transaction_type').astype(str)
    A['side'] = np.where(tt.str.contains('BUY|ACQ|PURCH', case=False), 'BUY', np.where(tt.str.contains('SELL|DISP|SALE', case=False), 'SELL', ''))
    from insiders_clean.entities import entity_key
    A['id'] = A['canonical_person'].map(entity_key).astype(str); A['mode'] = first('canonical_mode').astype(str).str[:20]; A['px'] = A['v'] / A['q']
    A['sub'] = A['typeOfSubmission'] if 'typeOfSubmission' in A else None

    def q(name, f):
        print('\n=====', name)
        try: f()
        except Exception: print('ERR', traceback.format_exc()[-700:])

    def rule():
        k = ['iss', 'id', 'side', 'q', 'hb', 'ha']
        M = P[(P['q'] > 0) & P['side'].notna() & P['b'].notna()].copy()
        by = {g: x for g, x in P[P['q'] > 0].groupby(['iss', 'id'])}
        xd = {g: x for g, x in X.groupby(['iss', 'id'])}
        out = []
        for key, g in M[M.duplicated(k, keep=False)].groupby(k, dropna=False):
            g = g.sort_values(['b', 'pub'])
            for i in range(1, len(g)):
                o, r = g.iloc[i - 1], g.iloc[i]; gap = (r['b'] - o['b']).days
                if gap > 45: continue
                w = by.get((o['iss'], o['id'])); opp = 'SELL' if o['side'] == 'BUY' else 'BUY'
                z = w[(w['side'] == opp) & (w['b'] >= o['b'] - pd.Timedelta(days=1)) & (w['b'] <= r['b'] + pd.Timedelta(days=1))]
                back = bool(z['hb'].sub(o['ha']).abs().le(1).any() and z['ha'].sub(o['hb']).abs().le(1).any()); net = z['q'].sum()
                same = w[(w['side'] == o['side']) & (w['b'] > o['b']) & (w['b'] <= r['b'])]
                x = xd.get((o['iss'], o['id'])); nx = 0 if x is None else int(((x['q'] == o['q']) & (x['side'] == o['side']) & (x['d'] >= o['b'] - pd.Timedelta(days=5)) & (x['d'] <= r['b'] + pd.Timedelta(days=5))).sum())
                own = lambda p, t: bool(t['lo'] * .995 <= p <= t['hi'] * 1.005) if t['lo'] == t['lo'] and p == p else None
                out.append({'s': nm.get(o['iss']), 'ex': o['exchange'] + '/' + r['exchange'], 'side': o['side'], 'mk': o['is_market'] and r['is_market'], 'kind': str(o['kind'])[:9] + '/' + str(r['kind'])[:9], 'q': o['q'], 'hb': o['hb'], 'ha': o['ha'], 'b1': o['b'], 'b2': r['b'], 'pub1': o['pub'], 'pub2': r['pub'],
                            'p1': o['px'], 'p2': r['px'], 'cr1': o['cr'], 'cr2': r['cr'], 'p1own': own(o['px'], o), 'p2own': own(r['px'], r), 'p1in2': own(o['px'], r), 'p2in1': own(r['px'], o), 'opp': net, 'back': back, 'dep': nx, 'who': o['id'] and sc.get(o['id'])})
        O = pd.DataFrame(out); O['rv'] = (O['cr2'] / O['cr1'] - 1).abs(); O['gap'] = (O['b2'] - O['b1']).dt.days
        O['blankhold'] = O['hb'].isna() | O['ha'].isna() | (O['hb'].fillna(0) + O['ha'].fillna(0) == 0); O['flat'] = O['hb'].eq(O['ha'])
        print('pairs the rule as written would join (no value test):', len(O), 'market', int(O['mk'].sum()), 'value differs over 1%', int((O['rv'] > .01).sum()), 'of them market', int(((O['rv'] > .01) & O['mk']).sum()))
        print('an opposite trade in between', int((O['opp'] > 0).sum()), 'that goes back to the start', int(O['back'].sum()), 'depository shows two', int((O['dep'] >= 2).sum()), 'holdings blank or nil', int(O['blankhold'].sum()), 'flat', int(O['flat'].sum()))
        c = ['s', 'ex', 'side', 'kind', 'q', 'hb', 'ha', 'b1', 'b2', 'pub1', 'pub2', 'p1', 'p2', 'cr1', 'cr2', 'opp', 'back', 'dep', 'who']
        print('-- went back in between'); show(O[O['back'] | (O['opp'] > 0)].sort_values('cr1', ascending=False)[c], 40)
        print('-- depository shows two or more'); show(O[O['dep'] >= 2][c], 30)
        print('-- market, value differs over 1%'); show(O[O['mk'] & (O['rv'] > .01)].sort_values('cr1', ascending=False)[c + ['p1own', 'p2own', 'p1in2', 'p2in1']], 45)
        print('-- not market, value same or both nil, by kind'); print(O[~O['mk']].groupby('kind').size().sort_values(ascending=False).head(25).to_string())
        show(O[~O['mk'] & ~O['flat'] & ~O['blankhold'] & (O['gap'] > 0)].sort_values('q', ascending=False)[c], 45)
        m = O[O['mk'] & ~(O['rv'] > .01)]
        print('-- market, same value: gap days', m['gap'].value_counts().to_dict()); print('nse/nse and bse/bse with different dates, value same'); show(m[m['ex'].isin(['nse/nse', 'bse/bse']) & (m['gap'] > 0)][c], 25)
        # does the chain go on from it? the next trade starts at ha (one trade) - or another trade starts at ha + q
        n2 = []
        for r in m.itertuples():
            w = by.get((sym.get(r.s, r.s), next((i for i, k_ in sc.items() if k_ == r.who), None)))
            if w is None: continue
            z = w[(w['b'] >= r.b2) & ~w['hb'].eq(r.hb)].sort_values('b')
            if len(z): n2.append((r.s, r.q, r.hb, r.ha, z['hb'].iloc[0], 'one' if abs(z['hb'].iloc[0] - r.ha) <= 1 else 'two' if abs(z['hb'].iloc[0] - (2 * r.ha - r.hb)) <= 1 else 'other'))
        n2 = pd.DataFrame(n2, columns=['s', 'q', 'hb', 'ha', 'next', 'says']); print('next trade starts from', n2['says'].value_counts().to_dict()); show(n2[n2['says'].ne('one')], 20)
    q('A2 rule', rule)

    def rule_raw():
        # the raw archive, any row: a person going round the same loop (buy, sell, buy again) in 45 days
        z = A[(A['q'] > 0) & A['side'].ne('') & A['b'].notna() & A['iss'].notna() & (A['hb'].fillna(0) + A['ha'].fillna(0) > 0)].drop_duplicates(['iss', 'id', 'side', 'q', 'hb', 'ha', 'b'])
        n = 0; rows = []
        for (i, w), g in z.groupby(['iss', 'id']):
            if g['side'].nunique() < 2 or len(g) < 3: continue
            g = g.sort_values('b')
            for (s, qq, hb, ha), h in g.groupby(['side', 'q', 'hb', 'ha']):
                if len(h) < 2: continue
                d = h['b'].tolist()
                for a, b in zip(d, d[1:]):
                    if 0 < (b - a).days <= 45:
                        m = g[(g['b'] >= a) & (g['b'] <= b) & g['side'].ne(s)]
                        if len(m) and (m['hb'] - ha).abs().min() <= 1 and (m['ha'] - hb).abs().min() <= 1: rows.append({'s': nm.get(i), 'side': s, 'q': qq, 'hb': hb, 'ha': ha, 'd1': a, 'd2': b, 'between': len(m), 'mode': h['mode'].iloc[0], 'px1': h['px'].iloc[0], 'px2': h['px'].iloc[1], 'who': sc.get(w)})
        R = pd.DataFrame(rows); print('true loops', len(R)); show(R.sort_values('q', ascending=False) if len(R) else R, 40)
        ks = [k for k in keys('research/nse/insider_trading') if k.endswith('.parquet')][:3]; print('older', len(keys('research/nse/insider_trading')), ks)
        if ks: x = read(ks[0]); print(x.shape, list(x.columns)[:40])
    q('A2 loops in the raw archive', rule_raw)

    def left_out():
        kept = set(T['source_id'])
        m = A[(A['b'] >= '2025-10-08') & ~A['canonical_event_id'].isin(kept) & A['mode'].str.contains('market|block|bulk', case=False) & ~A['mode'].str.contains('off', case=False) & A['iss'].notna() & (A['q'] > 0) & A['side'].ne('')].copy()
        m = m.sort_values('exchange', ascending=False).drop_duplicates(['iss', 'side', 'q', 'hb', 'ha'])
        m['mult'] = m['ha'] / m['hb'].where(m['hb'] > 0); m['who'] = m['id'].map(sc)
        idx = {k: g for k, g in P.groupby('iss')}; xi = {k: g for k, g in X.groupby('iss')}; di = {k: g for k, g in DL.groupby('iss')}
        J = m[(m['mult'] > 20) & (m['side'] == 'BUY')]; Z = m[~(m['v'] > 0)]
        def look(r):
            o = {'s': nm.get(r.iss), 'ex': r.exchange, 'b': r.b, 'side': r.side, 'q': r.q, 'px': r.px, 'hb': r.hb, 'ha': r.ha, 'mode': r.mode, 'adds': abs(abs(r.ha - r.hb) - r.q) <= 1}
            i, x, d = idx.get(r.iss), xi.get(r.iss), di.get(r.iss); opp = 'SELL' if r.side == 'BUY' else 'BUY'
            if i is not None:
                z = i[(i['side'] == opp) & ((i['b'] - r.b).abs().dt.days <= 5)]; o['opp_ins'] = z['q'].sum(); o['opp_same'] = int(((z['q'] - r.q).abs() <= .02 * r.q).sum()); o['opp_kind'] = '/'.join(sorted(set(z['kind'].astype(str))))[:22]
                o['same_in'] = int(((i['side'] == r.side) & (i['id'] == str(r.id)) & ((i['q'] - r.q).abs() <= 1) & ((i['b'] - r.b).abs().dt.days <= 45)).sum())
            if x is not None:
                z = x[((x['d'] - r.b).abs().dt.days <= 7)]; e = z[(z['q'] - r.q).abs() <= .03 * r.q]; o['dep_route'] = '/'.join(sorted(set(e['side'].astype(str) + ' ' + e['route'].astype(str))))[:44]
                o['dep_opp'] = z[z['side'] == opp].groupby('route')['q'].sum().round().astype(int).to_dict() if len(z) else ''
            raw = A[(A['iss'] == r.iss) & (A['side'] == opp) & ((A['b'] - r.b).abs().dt.days <= 5)].drop_duplicates(['id', 'q', 'hb']); o['raw_opp'] = raw['q'].sum(); o['raw_same'] = int(((raw['q'] - r.q).abs() <= .02 * r.q).sum())
            if d is not None:
                z = d[(d['d'] - r.b).abs().dt.days <= 2]; o['deal'] = int(((z['q'] - r.q).abs() <= .02 * r.q).sum())
            return o
        print('buys over 20x', len(J)); jj = pd.DataFrame([look(r) for r in J.itertuples()]).sort_values('q', ascending=False); jj['cr'] = jj['q'] * jj['px'] / 1e7; show(jj.sort_values('cr', ascending=False), 50)
        print('   of them holding adds up', int(jj['adds'].sum()), 'another insider filed a sale of the same size', int((jj['opp_same'].fillna(0) + jj['raw_same'] > 0).sum()), 'already in the table', int(jj['same_in'].fillna(0).gt(0).sum()))
        print('value nil', len(Z), Z.groupby('side').size().to_dict()); zz = pd.DataFrame([look(r) for r in Z.itertuples()]); print('depository routes of the nil ones', zz['dep_route'].value_counts().to_dict() if 'dep_route' in zz else ''); show(zz.sort_values('q', ascending=False), 45)
        # in the clean table: what the depository says of market trades with nil value in general
        nil = A[(A['v'].fillna(0) == 0) & (A['q'] > 0) & A['b'].notna()]; print('raw rows with nil value by mode', nil['mode'].value_counts().head(12).to_dict())
    q('A1 left out', left_out)

    def others():
        for s, d in (('STYLAMIND', '2026-05-01'), ('SWANDEF', '2026-03-18'), ('LOTUSDEV', '2026-11-15'), ('BOSCH-HCIL', '2026-06-18'), ('POCL', '2026-06-29'), ('513119', '2026-10-13'), ('530361', '2026-06-19'), ('BIRLANU', '2025-12-30'), ('MTARTECH', '2026-05-20'), ('RAMCOSYS', '2026-02-03')):
            i = sym.get(s); w = 12; f = lambda t, c: t[(t['iss'] == i) & ((t[c] - pd.Timestamp(d)).abs().dt.days <= w)]
            print('--', s, d); show(f(P, 'b').sort_values('q', ascending=False)[['a', 'b', 'pub', 'who', 'side', 'kind', 'person_role', 'q', 'px', 'cr', 'hb', 'ha', 'lo', 'hi']], 6)
            show(f(X, 'd').sort_values('q', ascending=False)[['d', 'who', 'is_promoter', 'side', 'route', 'q', 'shares_before', 'shares_after']], 8)
            z = f(DL, 'd').sort_values('q', ascending=False); show(z[['d', 'exchange', 'feeds', 'side', 'q', 'px', 'client_type', 'client_is_promoter']], 8)
        # sells above the volume: is there a deal row for them?
    q('single cases', others)

    def passed():
        prom = P['person_role'].isin(['promoter', 'promoter_group']); m = P[P['is_market'] & prom & (P['q'] > 0)]; n = []
        for i, g in m.groupby('iss'):
            b, s = g[g['side'].eq('BUY')], g[g['side'].eq('SELL')]
            if b.empty or s.empty: continue
            for d in sorted(set(b['b'])):
                x, y = b[b['b'].eq(d)], s[(s['b'] - d).abs().dt.days <= 3]; y = y[y['b'].eq(d)] if y['b'].eq(d).any() else y
                if y.empty: continue
                qb, qs = x['q'].sum(), y['q'].sum()
                if abs(qb - qs) <= .02 * max(qb, qs) and abs(x['v'].sum() / qb / (y['v'].sum() / qs) - 1) <= .03: n.append((nm.get(i), d, qb, qs, x['cr'].sum(), len(set(x['id']) & set(y['id'])), x['lo'].min(), x['hi'].max(), x['v'].sum() / qb, y['v'].sum() / qs, sorted(set((y['b'] - d).dt.days))))
        O = pd.DataFrame(n, columns=['s', 'd', 'bought', 'sold', 'cr', 'same_person', 'lo', 'hi', 'pb', 'ps', 'gap']); print(len(O), O['cr'].sum(), 'price equal to 0.2%', int(((O['pb'] / O['ps'] - 1).abs() < .002).sum()), 'shares equal', int((O['bought'] == O['sold']).sum())); show(O.sort_values('cr', ascending=False), 30)
    q('B1 passed between promoters', passed)
