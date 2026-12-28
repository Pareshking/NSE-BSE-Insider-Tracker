"""Sceptic 4: where the equal deal lines are lost, nil-value filings already held, a safer copy rule. Companies and figures only."""
import re
import traceback
import warnings
import numpy as np
import pandas as pd
N = lambda s: pd.to_numeric(s, errors='coerce').astype(float)
D = lambda s: pd.to_datetime(s, errors='coerce', format='mixed', utc=True).dt.tz_localize(None).dt.normalize()


def show(d, n=40):
    with pd.option_context('display.width', 250, 'display.max_columns', 60, 'display.max_colwidth', 40, 'display.float_format', lambda v: f'{v:,.2f}'):
        print(d.head(n).to_string(index=False) if len(d) else '  (none)')


def run(read, keys):
    warnings.filterwarnings('ignore'); C = 'clean/current/'

    def q(name, f):
        print('\n=====', name)
        try: f()
        except Exception: print('ERR', traceback.format_exc()[-800:])
    from insiders_clean.entities import entity_key

    def lines():
        for ex in ('nse', 'bse'):
            for feed in ('block', 'bulk'):
                z = pd.concat([read(k).assign(k_=k) for k in keys(f'archive/canonical/{ex}/{feed}_deals') if k.endswith('.parquet')], ignore_index=True)
                z['d'], z['q'], z['p'] = D(z['canonical_event_date']), N(z['canonical_quantity']), N(z['canonical_price']); z = z[z['d'] >= '2025-10-08'].copy(); z['src'] = z['source'].astype(str) if 'source' in z else 'x'
                z['raw'] = z['canonical_client'].astype(str); z['id'] = z['raw'].map(entity_key).astype(str); z['s'] = z['canonical_side'].astype(str).str.upper().str[:1]
                k = ['canonical_symbol', 'd', 'id', 's', 'q', 'p']; g = z.groupby(k + ['src']).agg(n=('raw', 'size'), names=('raw', 'nunique'), ev=('canonical_event_id', 'nunique')).reset_index(); m = g[g['n'] > 1]
                m = m.sort_values('n', ascending=False).drop_duplicates(k); m['cr'] = (m['n'] - 1) * m['q'] * m['p'] / 1e7
                print(ex, feed, 'forms', z['src'].value_counts().to_dict(), '| equal lines within one form', len(m), 'spelt differently', int((m['names'] > 1).sum()), 'same spelling', int((m['names'] == 1).sum()), 'Cr of the second and later lines', round(m['cr'].sum()), 'spelt differently', round(m.loc[m['names'] > 1, 'cr'].sum()))
                show(m.sort_values('cr', ascending=False)[['canonical_symbol', 'd', 's', 'q', 'p', 'src', 'n', 'names', 'ev', 'cr']], 14)
                if feed == 'block' and ex == 'nse':
                    t = z[z['canonical_symbol'].isin(['ATHERENERG', 'MEESHO', 'PAYTM', 'BLACKBUCK', 'ANTHEM', 'LENSKART', 'CPPLUS', 'SCHAEFFLER'])]
                    b = t.groupby(['canonical_symbol', 'd', 'src', 's']).agg(rows=('q', 'size'), total=('q', 'sum'), distinct=('id', 'nunique')).reset_index(); u = b.pivot_table(index=['canonical_symbol', 'd', 'src'], columns='s', values=['rows', 'total']); print(u.to_string()[:5000])
                    # how do two equal lines differ in the archive
                    for r in m[m['ev'] > 1].sort_values('cr', ascending=False).head(4).itertuples():
                        w = z[(z['canonical_symbol'] == r.canonical_symbol) & (z['d'] == r.d) & (z['id'] == r.id) & (z['s'] == r.s) & (z['q'] == r.q) & (z['src'] == r.src)]; dif = [c for c in w.columns if w[c].astype(str).nunique() > 1]; a = w['raw'].tolist()
                        print(r.canonical_symbol, r.d.date(), 'columns that differ', dif, 'name lengths', [len(x) for x in a], 'same letters', len({re.sub('[^A-Z0-9]', '', x.upper()) for x in a}))
    q('equal lines', lines)

    T = read(C + 'insider_trades.parquet').copy(); T['b'] = D(T['trade_date_to']); T['pub'] = D(T['broadcast_date'])
    for a, b in (('q', 'quantity'), ('v', 'value'), ('hb', 'holding_before'), ('ha', 'holding_after'), ('px', 'price')): T[a] = N(T[b])
    T['id'] = T['person_id'].astype(str); P = T[T['is_primary'].astype(bool)].copy(); P['iss'] = P['isin'].astype(str).str[:7]
    U = read(C + 'universe.parquet'); sym = {}
    for d in (U, T):
        for c in ('nse_symbol', 'bse_code', 'symbol'):
            if c in d: sym.update({str(s): str(i)[:7] for s, i in zip(d[c], d['isin']) if s is not None and s == s and str(i).startswith('IN')})
    A = pd.concat([read(k).assign(exchange=ex) for ex in ('nse', 'bse') for k in keys(f'archive/canonical/{ex}/') if 'insider' in k and k.endswith('.parquet')], ignore_index=True)
    def first(*cs):
        o = pd.Series(None, index=A.index, dtype=object)
        for c in cs:
            if c in A: o = o.where(o.notna() & o.astype(str).ne(''), A[c])
        return o
    A['b'] = D(first('canonical_transaction_date_to', 'acqtoDt', 'canonical_transaction_date'))
    for c, k in (('q', 'quantity'), ('v', 'value'), ('hb', 'holding_before'), ('ha', 'holding_after')): A[c] = N(A['canonical_' + k].astype('string').str.replace(',', ''))
    A['s'] = first('canonical_symbol', 'symbol', 'security_code').astype(str); A['iss'] = A['s'].map(sym); tt = first('canonical_transaction_type').astype(str); A['id'] = A['canonical_person'].map(entity_key).astype(str)
    A['side'] = np.where(tt.str.contains('BUY|ACQ|PURCH', case=False), 'BUY', np.where(tt.str.contains('SELL|DISP|SALE', case=False), 'SELL', '')); A['mode'] = first('canonical_mode').astype(str)

    def nil():
        z = A[(A['b'] >= '2025-10-08') & ~(A['v'] > 0) & (A['q'] > 0) & A['mode'].str.contains('market|block|bulk', case=False) & ~A['mode'].str.contains('off', case=False) & A['side'].ne('') & A['iss'].notna() & ~A['canonical_event_id'].isin(set(T['source_id']))].drop_duplicates(['iss', 'side', 'q', 'hb', 'ha']); n1 = n2 = 0; left = []
        for r in z.itertuples():
            w = P[(P['iss'] == r.iss) & (P['side'] == r.side) & ((P['q'] - r.q).abs() <= 1) & ((P['b'] - r.b).abs().dt.days <= 45)]; a, b = bool((w['id'] == r.id).any()), bool(((w['hb'] - r.hb).abs() <= 1).any()); n1 += a; n2 += a or b
            if not (a or b): left.append((r.s, r.b, r.side, r.q, r.hb, r.ha))
        print('market filings with nil value left out', len(z), 'the same trade already in the table with its value: same person', n1, 'or same holding', n2, 'still missing', len(left))
        L = pd.DataFrame(left, columns=['s', 'b', 'side', 'q', 'hb', 'ha']); hs = []
        for r in L.itertuples():
            nxt = P[(P['iss'] == sym.get(r.s)) & (P['hb'] - r.ha).abs().le(1)]; hs.append(len(nxt) > 0)
        L['next_starts_there'] = hs; show(L.sort_values('q', ascending=False), 25)
    q('nil value', nil)

    def rule():
        k = ['iss', 'id', 'side', 'q', 'hb', 'ha']; M = P[(P['q'] > 0) & P['side'].notna() & P['b'].notna() & P['is_market'].astype(bool)].sort_values(['b', 'pub']); raw = {g: x for g, x in A[(A['q'] > 0) & A['side'].ne('')].groupby(['iss', 'id'])}; res = {}; bad = []
        for key, g in M[M.duplicated(k, keep=False)].groupby(k):
            for i in range(1, len(g)):
                o, r = g.iloc[i - 1], g.iloc[i]; gap = (r['b'] - o['b']).days
                if gap > 45: continue
                near = abs(r['v'] - o['v']) <= .01 * o['v']; w = raw.get((o['iss'], o['id'])); opp = 'SELL' if o['side'] == 'BUY' else 'BUY'; back = False
                if w is not None:
                    x = w[(w['side'] == opp) & (w['b'] >= o['b']) & (w['b'] <= r['b'])]; back = bool(((x['ha'] - o['hb']).abs() <= 1).any())
                rev = str(r['nse_submission_type']).lower().startswith('rev'); cross = o['exchange'] != r['exchange']; sameday = o['pub'] == r['pub']; apart = (r['pub'] - o['pub']).days > 0
                a = near and not back and (cross or rev or gap == 0); why = 'copy' if a else 'back between' if back else 'same day, other value' if gap == 0 else 'other day, one exchange, no revision mark' if near else 'other day and value'
                res[why] = res.get(why, 0) + 1
                if not a: bad.append((o['nse_symbol'] or o['bse_code'], o['exchange'] + '/' + r['exchange'], o['side'], o['q'], o['b'], r['b'], o['pub'], r['pub'], o['px'], r['px'], o['nse_submission_type'], r['nse_submission_type'], why, abs(r['px'] / o['px'] - 1)))
        print(res); B = pd.DataFrame(bad, columns=['s', 'ex', 'side', 'q', 'b1', 'b2', 'pub1', 'pub2', 'p1', 'p2', 't1', 't2', 'why', 'gap']); show(B.sort_values('why')[B.columns[:-1]], 50)
    q('a safer copy rule', rule)

    def pp():
        for ex in ('nse', 'bse'):
            z = read(f'prices/daily/{ex}/2026-12.parquet'); z = z[z['isin'].astype(str).str.match('IN9')].sort_values('date').drop_duplicates('isin', keep='last'); z['base'] = 'INE' + z['isin'].astype(str).str[3:7]; s = read(C + 'securities.parquet'); s['base'] = s['isin'].astype(str).str[:7]
            w = z.merge(s[['base', 'isin', 'display_name', 'nse_market_cap', 'bse_market_cap', 'market_cap']], on='base', how='left', suffixes=('', '_m')); full = read(f'prices/daily/{ex}/2026-12.parquet').sort_values('date').drop_duplicates('isin', keep='last').set_index('isin')['close']; w['full'] = w['isin_m'].map(full)
            for c in ('nse_market_cap', 'bse_market_cap', 'market_cap'): w[c] = N(w[c]) / 1e7
            show(w[['symbol', 'display_name', 'close', 'full', 'nse_market_cap', 'bse_market_cap', 'market_cap']], 30)
    q('partly paid lines', pp)

    def big():
        B = {('TBZ', 'x'): 0}; z = P[P['nse_symbol'].astype(str).isin(['TBZ', 'JYOTHYLAB', 'SKFINDIA', 'HNDFDS', 'PREMEXPLN'])]; show(z[(z['q'] > 2e6)][['nse_symbol', 'b', 'side', 'kind', 'q', 'pct_of_mcap', 'flags', 'needs_review']], 20)
    q('large transfers in the table now', big)
