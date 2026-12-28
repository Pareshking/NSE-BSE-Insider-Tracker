"""Sceptic 3: the funds and forensic findings and their rules, with follow-ups. Companies and figures only."""
import traceback
import warnings
import numpy as np
import pandas as pd
N = lambda s: pd.to_numeric(s, errors='coerce').astype(float)
D = lambda s: pd.to_datetime(s, errors='coerce', format='mixed', utc=True).dt.tz_localize(None).dt.normalize()


def show(d, n=40):
    with pd.option_context('display.width', 250, 'display.max_columns', 60, 'display.max_colwidth', 34, 'display.float_format', lambda v: f'{v:,.2f}'):
        print(d.head(n).to_string(index=False) if len(d) else '  (none)')


def run(read, keys):
    warnings.filterwarnings('ignore'); C = 'clean/current/'
    sec = read(C + 'securities.parquet'); nm = sec.set_index('isin')['display_name'].astype(str).str[:26].to_dict()

    def q(name, f):
        print('\n=====', name)
        try: f()
        except Exception: print('ERR', traceback.format_exc()[-800:])
    ph = pd.concat([read(C + 'public_holders.parquet'), read(C + 'bse_public_holders.parquet')], ignore_index=True); ph['q'] = D(ph['quarter_end']); ph['n'] = N(ph['shares']); ph['pc'] = N(ph['pct_of_company'])
    sh = pd.concat([read(C + 'shareholding.parquet'), read(C + 'bse_shareholding.parquet')], ignore_index=True)[['isin', 'quarter_end', 'total_shares']]; sh['q'] = D(sh['quarter_end']); sh['t'] = N(sh['total_shares']); sh = sh.dropna(subset=['t']).sort_values('q').drop_duplicates(['isin', 'q'], keep='last')

    def fut():
        K = [k for k in keys('archive/mf_lines/') if k.endswith('.parquet')]; months = sorted({k.split('month=')[1][:7] for k in K}); rows = []; kot = []; tat = []
        for m in ('2025-12', '2026-03', '2026-06', '2026-09', '2026-11'):
            for k in [x for x in K if f'month={m}' in x]:
                l = read(k); l = l[l['in_equity_tables'].fillna(False).astype(bool)].copy()
                if not len(l): continue
                l['q'], l['v'] = N(l['quantity']), N(l['value_lakh']); s = l['section'].astype(str); hit = s.str.contains('futur|deriv|option', case=False); amc = str(l['amc'].iloc[0])
                for a, g in l[hit].groupby('section'): rows.append((m, amc, str(a)[:70], len(g), int((g['q'] > 0).sum()), g['v'][g['q'] > 0].sum() / 100, g['v'][g['q'] < 0].sum() / 100))
                o = l[~hit & ((l['q'] < 0) | l['name'].astype(str).str.contains(r'\^$|\d{1,2}-[A-Za-z]{3}-\d{4}'))]
                if len(o): tat.append((m, amc, len(o), int((o['q'] > 0).sum()), o['v'][o['q'] > 0].sum() / 100, str(o['section'].iloc[0])[:40]))
                if amc in ('kotak', 'quant', 'tata', 'uti'):
                    l['f'] = hit | l['name'].astype(str).str.contains(r'\^$|\d{1,2}-[A-Za-z]{3}-\d{4}'); g = l.assign(cash=l['q'].where(~l['f'], 0), long=l['q'].where(l['f'] & (l['q'] > 0), 0), short=l['q'].where(l['f'] & (l['q'] < 0), 0)).groupby('isin')[['cash', 'long', 'short']].sum(); kot.append(g.assign(amc=amc, m=m).reset_index())
        print('lines counted as equity under a heading with future, derivative or option'); show(pd.DataFrame(rows, columns=['m', 'amc', 'heading', 'lines', 'long', 'long_cr', 'short_cr']), 80)
        print('futures-looking lines a heading rule would miss'); show(pd.DataFrame(tat, columns=['m', 'amc', 'lines', 'long', 'long_cr', 'heading']), 40)
        Z = pd.concat(kot); p = ph[ph['type'].astype(str).eq('mf')].copy(); nmf = p['holder_name_filed'].astype(str).str.upper(); p['m'] = p['q'].dt.strftime('%Y-%m')
        for a, pat in (('kotak', '^KOTAK'), ('quant', '^QUANT M'), ('tata', '^TATA'), ('uti', '^UTI')):
            f = p[nmf.str.contains(pat)].groupby(['isin', 'm'])['n'].agg(['sum', 'size']).reset_index(); z = Z[Z['amc'] == a].merge(f, on=['isin', 'm'])
            z['cl'] = z['cash'] + z['long']; z['net'] = z['cl'] + z['short']; z = z[(z['long'] > 0) | (z['short'] < 0)]; e = lambda c: (z[c] / z['sum'] - 1).abs().median(); w = z[z['long'] > 0]
            print(a, 'companies with futures and a filing', len(z), 'median miss: cash', e('cash'), 'cash and long', e('cl'), 'net', e('net'), '| with long lines', len(w), 'cash nearer', int(((w['cash'] - w['sum']).abs() < (w['cl'] - w['sum']).abs()).sum()))
            show(w.assign(co=w['isin'].map(nm)).sort_values('long', ascending=False)[['co', 'm', 'sum', 'size', 'cash', 'long', 'short']], 14)
    q('futures by heading', fut)

    def joined():
        for a, pat, i in (('bandhan', 'BANDHAN', 'INE089C01029'), ('bajaj', 'BAJAJ FIN', 'INE864I01014'), ('uti', '^UTI', 'INE864I01014'), ('axis', '^AXIS', 'INE089C01029')):
            z = ph[(ph['isin'] == i) & ph['type'].astype(str).eq('mf') & ph['holder_name_filed'].astype(str).str.upper().str.contains(pat)]; print(a, nm.get(i), [(str(d)[:10], n) for d, n in zip(z['q'], z['n'])])
        H = read(C + 'mf_holdings.parquet'); z = H[H['isin'].isin(['INE089C01029', 'INE864I01014']) & H['amc'].isin(['bandhan', 'bajaj', 'uti', 'axis'])]; print(z.pivot_table(index=['isin', 'amc'], columns=z['month'].astype(str), values='shares_gross', aggfunc='sum', observed=True).round(0).to_string())
    q('joined', joined)

    def holders():
        z = ph[ph['n'] > 0].sort_values('q').groupby(['isin', 'holder_key', 'q'], as_index=False).agg(n=('n', 'sum'), pc=('pc', 'sum')); z = z.merge(sh[['isin', 'q', 't']], on=['isin', 'q'], how='left')
        g = z.groupby(['isin', 'holder_key']); z['n0'], z['p0'], z['t0'], z['q0'] = g['n'].shift(), g['pc'].shift(), g['t'].shift(), g['q'].shift()
        l = z.sort_values('q').drop_duplicates(['isin', 'holder_key'], keep='last'); l = l[l['n0'].notna() & l['q0'].notna() & (l['q'] - l['q0']).dt.days.le(130)]; print('last pairs', len(l))
        same = (l['n'] - l['n0']).abs() <= 1; dp = l['pc'] - l['p0']; print('shares unchanged', int(same.sum()), 'of them % lower by .1 or more (a points rule says cut)', int((same & (dp <= -.1)).sum()), 'by .25', int((same & (dp <= -.25)).sum()), 'higher by .1', int((same & (dp >= .1)).sum()))
        show(l[same & (dp <= -.25)].assign(co=lambda d: d['isin'].map(nm), grew=lambda d: d['t'] / d['t0']).sort_values('pc', ascending=False).drop_duplicates('isin')[['co', 'q0', 'q', 'n0', 'n', 'p0', 'pc', 'grew']], 15)
        up = (l['n'] > l['n0'] * 1.001) & (dp <= -.1); r = l['t'] / l['t0']; print('bought shares yet % fell .1', int(up.sum()), 'with the company grown under 1.2 times', int((up & (r < 1.2)).sum())); show(l[up & (r < 1.2)].assign(co=lambda d: d['isin'].map(nm))[['co', 'n0', 'n', 'p0', 'pc', 't0', 't']].sort_values('pc', ascending=False), 12)
        x = l[l['isin'].map(nm).astype(str).str.contains('Tech Mahindra|Kirloskar Pneu|Jupiter Life|Concord Bio')]; show(x.assign(co=x['isin'].map(nm))[['co', 'q0', 'q', 'n0', 'n', 'p0', 'pc', 't0', 't']], 40)
    q('holders: points or shares', holders)

    def blocks():
        DL = read(C + 'deals.parquet').copy(); DL['d'] = D(DL['date']); DL['q'] = N(DL['quantity']); X = read(C + 'depository_trades.parquet').copy(); X['d'] = D(X['trade_date']); X['q'] = N(X['shares']); T = read(C + 'insider_trades.parquet'); T = T[T['is_primary'].astype(bool)]; T['d'] = D(T['trade_date_to']); B = pd.concat([read(C + 'sast.parquet'), read(C + 'bse_sast.parquet')], ignore_index=True); B['d'] = D(B['trade_date_to'])
        A = {}
        for ex in ('nse', 'bse'):
            for f in ('block', 'bulk'):
                z = pd.concat([read(k) for k in keys(f'archive/canonical/{ex}/{f}_deals') if k.endswith('.parquet')], ignore_index=True); z['d'], z['q'], z['p'] = D(z['canonical_event_date']), N(z['canonical_quantity']), N(z['canonical_price']); A[ex, f] = z
        for ex, s, d in (('nse', 'CPPLUS', '2026-11-11'), ('nse', 'LENSKART', '2026-05-08'), ('nse', 'ATHERENERG', '2025-11-13'), ('bse', '532424', '2026-09-24'), ('nse', 'MEESHO', '2026-09-03'), ('nse', 'PAYTM', '2026-08-18'), ('nse', 'SANSERA', '2026-12-16')):
            d = pd.Timestamp(d); z = DL[(DL['d'] == d) & (DL['nse_symbol'].astype(str).eq(s) | DL['bse_code'].astype(str).eq(s))]; b = z[z['feeds'].astype(str).str.contains('block')]; g = b.groupby('side')['q'].sum().to_dict(); i = z['isin'].iloc[0] if len(z) else None; print('--', s, d.date(), 'clean', g)
            bl, bu = A[ex, 'block'], A[ex, 'bulk']; bl, bu = bl[(bl['canonical_symbol'].astype(str) == s) & (bl['d'] == d)], bu[(bu['canonical_symbol'].astype(str) == s) & (bu['d'] == d)]
            cl = {c: k for k, c in enumerate(sorted(set(bl['canonical_client'].astype(str)) | set(bu['canonical_client'].astype(str))))}
            t = bl.assign(c=bl['canonical_client'].astype(str).map(cl), s=bl['canonical_side'].astype(str).str[:1]).groupby(['s', 'c'])['q'].agg(['sum', 'size']); u = bu.assign(c=bu['canonical_client'].astype(str).map(cl), s=bu['canonical_side'].astype(str).str[:1]).groupby(['s', 'c'])['q'].agg(['sum', 'size']); j = t.join(u, rsuffix='_bulk', how='left'); print('block day total by side', t['sum'].groupby('s').sum().to_dict(), 'clients in both feeds whose totals differ', int((j['sum_bulk'].notna() & (j['sum_bulk'] - j['sum']).abs().gt(1)).sum())); print(j.sort_values('sum', ascending=False).head(6).to_string())
            if 'source' in bl: print('   forms', bl['source'].value_counts().to_dict())
            x = X[(X['isin'] == i) & (X['d'] - d).abs().dt.days.le(4)].sort_values('q', ascending=False); show(x[['d', 'is_promoter', 'side', 'route', 'q', 'shares_before', 'shares_after']], 5)
            x = T[(T['isin'] == i) & (T['d'] - d).abs().dt.days.le(3)]; show(x[['d', 'side', 'kind', 'quantity', 'price', 'holding_before', 'holding_after']], 4)
            x = B[(B['isin'] == i) & (B['d'] - d).abs().dt.days.le(4)]; show(x[['d', 'shares_acquired', 'shares_sold', 'shares_after', 'post_stake_pct']], 5)
            w = ph[(ph['isin'] == i) & ph['type'].astype(str).ne('hni')]; w = w[w['holder_name_filed'].astype(str).str.upper().isin(set(bl['canonical_client'].astype(str).str.upper()))]; print('   filed holdings of block clients', [(str(a)[:10], cl.get(str(n)), v) for a, n, v in zip(w['q'], w['holder_name_filed'], w['n'])][:8])
    q('block lines', blocks)

    def results():
        R = read(C + 'results.parquet').copy(); R['pe'] = D(R['period_end']); R['ps'] = D(R['period_start']); R['ys'] = D(R['ytd_start']); R['at'] = pd.to_datetime(R['broadcast_at'], errors='coerce', format='mixed'); R['old'] = R['superseded'].fillna(False).astype(bool); R['cons'] = R['consolidated'].astype(str)
        for a, b in (('r', 'quarter_revenue'), ('p', 'quarter_profit'), ('yr', 'ytd_revenue'), ('yp', 'ytd_profit')): R[a] = N(R[b])
        R = R[R['r'].notna()]; L = R[~R['old']].drop_duplicates(['isin', 'cons', 'pe'], keep='last').set_index(['isin', 'cons', 'pe']); out = []
        for (i, c, pe), g in R.groupby(['isin', 'cons', 'pe']):
            o, n = g[g['old']], g[~g['old']]
            if o.empty or n.empty: continue
            o, n = o.sort_values('at').iloc[-1], n.iloc[-1]; dif = max(abs(n['r'] - o['r']) / max(abs(o['r']), 1), abs((n['p'] or 0) - (o['p'] or 0)) / max(abs(o['p'] or 0), 1))
            if not dif > .05: continue
            nx, pv = (i, c, (pe + pd.offsets.QuarterEnd(1)).normalize()), (i, c, (pe - pd.offsets.QuarterEnd(1)).normalize()); want = np.nan; wp = np.nan
            if nx in L.index and pe.month != 3:
                x = L.loc[nx]
                if x['yr'] == x['yr']:
                    want, wp = x['yr'] - x['r'], x['yp'] - x['p']
                    if pe.month != 6: want, wp = (want - L.loc[pv]['yr'], wp - L.loc[pv]['yp']) if pv in L.index and L.loc[pv]['yr'] == L.loc[pv]['yr'] else ((want - L.loc[pv]['r'], wp - L.loc[pv]['p']) if pv in L.index and pe.month == 9 else (np.nan, np.nan))
            elif pe.month == 9 and pv in L.index: want, wp = n['yr'] - L.loc[pv]['r'], n['yp'] - L.loc[pv]['p']
            oth = R[(R['isin'] == i) & ((R['cons'] != c) | (R['pe'] != pe)) & ((R['r'] - n['r']).abs() < .0005 * max(abs(n['r']), 1)) & ((R['p'] - n['p']).abs() < .0005 * max(abs(n['p']), 1))]
            out.append({'s': n['symbol'] or n['bse_code'], 'c': c[:4], 'pe': pe, 'days': (n['at'] - o['at']).days, 'r_old': o['r'] / 1e7, 'r_new': n['r'] / 1e7, 'want': want / 1e7, 'p_old': o['p'] / 1e7, 'p_new': n['p'] / 1e7, 'wantp': wp / 1e7, 'yr_old': o['yr'] / 1e7, 'yr_new': n['yr'] / 1e7, 'copy': len(oth), 'ytd_copy': abs(n['r'] - (n['yr'] if n['yr'] == n['yr'] else -1)) < 1 and pe.month != 6, 'rep': str(n['reporting_quarter'])[:14], 'start': n['ps']})
        O = pd.DataFrame(out); e = lambda a, b: (O[a] - O[b]).abs(); O['eo'], O['en'] = e('r_old', 'want') + e('p_old', 'wantp'), e('r_new', 'want') + e('p_new', 'wantp'); tol = .02 * O['want'].abs().clip(lower=1)
        print('replaced with other figures', len(O), 'can be summed', int(O['want'].notna().sum()), 'the old fits better', int((O['eo'] < O['en'] - tol).sum()), 'the new fits better', int((O['en'] < O['eo'] - tol).sum())); c = ['s', 'c', 'pe', 'days', 'r_old', 'r_new', 'want', 'p_old', 'p_new', 'wantp', 'yr_old', 'yr_new', 'copy', 'ytd_copy', 'start']
        w = O[O['eo'] < O['en'] - tol]; print('the rule would go back to the old filing for'); show(w.sort_values('r_new', ascending=False)[c], 50)
        print('neither fits, or a copy the sums cannot test'); show(O[(O['want'].isna() & ((O['copy'] > 0) | O['ytd_copy']))][c], 40)
        print('the new fits better although it copies another period'); show(O[(O['en'] < O['eo'] - tol) & (O['copy'] > 0)][c], 20)
    q('replaced results', results)

    def acts():
        a = pd.concat([read(C + 'actions.parquet'), read(C + 'bse_actions.parquet')], ignore_index=True); z = a[a['isin'].astype(str).str[:9].isin(['INE105A01', 'INE076B01', 'INE659F01'])]; show(z[['isin', 'company', 'purpose', 'subject', 'ratio', 'ex_date', 'needs_price_gap']], 20)
    q('preference bonus rows', acts)
