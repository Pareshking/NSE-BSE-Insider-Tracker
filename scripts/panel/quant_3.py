"""Quant auditor 3: what the pages say for the cases found. Read only. No person named."""
import numpy as np
import pandas as pd

from panel.quant_1 import D, N, Base, q


def run(read, keys):
    from insiders_clean import ideas, signals, slim
    B = Base(read, keys)
    nm = lambda i: B.name.get(i, '')
    S, P = B.sec, B.P.set_index('isin')
    L = set(B.H['isin'])
    IT = read('clean/current/insider_trades.parquet')
    Q = B.raw.dropna(subset=['q'])[['isin', 'date', 'q']].rename(columns={'date': 'd'}).sort_values('d')
    now = P['latest_close']
    f = B.filed().dropna(subset=['isin', 'ex_date', 'e'])
    cr = lambda s: (N(s) / 1e7).round(1)

    def line_factor(isin, d):
        """What puts a price of day d on today's line: the line over the print, from the first session on or after d."""
        T = pd.DataFrame({'isin': isin.to_numpy(), 'd': d.to_numpy(), '_i': isin.index}).dropna().sort_values('d')
        m = pd.merge_asof(T, Q, on='d', by='isin', direction='forward', tolerance=pd.Timedelta(days=15))
        return pd.Series(m['q'].to_numpy(), index=m['_i'].to_numpy()).reindex(isin.index)

    def a():
        e = signals.eligible(IT); ref = signals.as_of(IT)
        shown, _ = slim.with_split_factors(e, None, B.P)
        right = shown.copy()
        lf = line_factor(right['isin'], D(right['trade_date_to'].astype(str)))
        right['split_factor'] = lf.fillna(N(right['split_factor']))
        for side in ('BUY', 'SELL'):
            for days in (30, 90, 180, 365):
                x, y = ideas.decisions(shown, ref, side=side, days=days), ideas.decisions(right, ref, side=side, days=days)
                m = x.merge(y, on=['isin', 'dm'], suffixes=('', '_r'))
                m['now'] = m['isin'].map(now)
                m['said'], m['true'] = (m['now'] / N(m['avg_price']) - 1) * 100, (m['now'] / N(m['avg_price_r']) - 1) * 100
                k = m[((m['said'] - m['true']).abs() > 2) | (m['avg_price'].isna() & m['avg_price_r'].notna())]
                k = k[k['isin'].isin(L)]
                print(side, days, 'days: decisions', len(m), 'off by over 2 points', len(k))
                print(k.assign(co=k['isin'].map(nm), cr=cr(k['value']))[['co', 'isin', 'owner', 'cr', 'pct_of_company', 'pct_of_company_r', 'first', 'last', 'avg_price', 'avg_price_r', 'now', 'said', 'true']].round(2).to_string())
    q('A insider decisions as the pages draw them, against the line', a)

    def b():
        for t, pc, dcs in (('preferential', 'offer_price', ['allotment_date', 'listing_date', 'board_date', 'posted_on']), ('qip', 'issue_price', ['allotment_date', 'listing_date', 'posted_on']),
                           ('rights', 'offer_price', ['allotment_date', 'listing_date', 'record_date', 'posted_on']), ('buybacks', 'offer_price', ['record_date', 'offer_open', 'first_report'])):
            T = read(f'clean/current/{t}.parquet').copy(); T = T[T['isin'].isin(L) & N(T[pc]).gt(0)]
            dcs = [c for c in dcs if c in T]
            T['shown'] = slim.split_since(T, B.P, dcs)
            d = pd.Series(pd.NaT, index=T.index)
            for c in dcs:
                d = d.fillna(D(T[c].astype(str)))
            T['d'] = d
            T['q'] = line_factor(T['isin'], T['d'])
            k = T[T['q'].notna() & ~((N(T['shown']) / T['q'] - 1).abs() < .02)].copy()
            k['now'] = k['isin'].map(now); k['said'], k['true'] = (k['now'] / (N(k[pc]) * N(k['shown'])) - 1) * 100, (k['now'] / (N(k[pc]) * k['q']) - 1) * 100
            print(t, 'tested', int(T['q'].notna().sum()), 'off', len(k)); print(k.assign(co=k['isin'].map(nm))[['co', 'isin', 'd', pc, 'shown', 'q', 'now', 'said', 'true']].round(2).to_string())
    q('B new shares and buybacks: price then against now', b)

    def c():
        x = S[S['isin'].isin(L)].copy(); x['pm'] = N(x['isin'].map(P['market_cap'])); x['psym'] = x['isin'].map(P['symbol']); x['pex'] = x['isin'].map(P['exchange'])
        x['m'] = N(x['market_cap'])
        n = x[x['pm'].isna()]
        print('no size on the main pages', len(n), 'NSE listed', int(n['nse_symbol'].notna().sum()), 'of Rs 1,000 Cr and more', int((n['m'] >= 1e10).sum()), 'of 500', int((n['m'] >= 5e9).sum()))
        print(n[n['nse_symbol'].notna()].assign(cr=cr(n['m']))[['isin', 'display_name', 'nse_symbol', 'psym', 'pex', 'cr']].sort_values('cr', ascending=False).head(20).to_string())
        own = x[x['pm'].notna() & x['pex'].eq('BSE')]
        last = B.mc.drop_duplicates('symbol', keep='last').set_index('symbol')
        hold = S.dropna(subset=['nse_symbol']).drop_duplicates('nse_symbol').set_index('nse_symbol')['display_name']
        print('BSE-only companies carrying the size of an NSE symbol'); print(own.assign(cr=cr(own['m']), shown=cr(own['pm']), nse_name=own['psym'].map(hold), nse_close=own['psym'].map(last['close']), our_close=own['isin'].map(now), nse_last=own['psym'].map(last['date']))[['isin', 'display_name', 'nse_symbol', 'psym', 'bse_code', 'cr', 'shown', 'nse_name', 'nse_close', 'our_close', 'nse_last']].to_string())
        T = IT[IT['isin'].isin(set(n['isin']))]; ref = signals.as_of(IT); d = D(T['broadcast_date'].astype(str))
        k = T[T['is_market'].astype(bool) & (d > pd.Timestamp(ref).tz_localize(None) - pd.Timedelta(days=30))]
        print('companies with no size and an insider market trade made public in 30 days', k['isin'].nunique(), 'rows', len(k))
        U = read('clean/current/universe.parquet').set_index('isin')['in_universe']
        for i in ('INE803L01024', 'INE331C01025', 'INE732K01027', 'INE658D01029', 'INE797Z01028', 'INE820M01026', 'INE659F01022', 'INE706F01021', 'INE01GZ01029', 'INE375C01022', 'INE0MIO01019', 'INE060D01028', 'INE371F01024'):
            print(nm(i), i, 'on the site', U.get(i), 'has line', i in L)
    q('C size of the company on the main pages', c)

    def d():
        x = S[S['isin'].isin(L) & S['nse_symbol'].isna()].copy()
        sh = B.sh.drop_duplicates('isin', keep='last').set_index('isin')
        x['sh'], x['qe'], x['c'] = x['isin'].map(sh['total_shares']), x['isin'].map(sh['quarter_end']), x['isin'].map(now)
        a = f[f['isin'].isin(set(x['isin']))]
        x['e'] = [np.prod(a[(a['isin'] == i) & (a['ex_date'] > z)].drop_duplicates(['ex_date', 'purpose', 'e'])['e']) if pd.notna(z) else 1 for i, z in zip(x['isin'], x['qe'])]
        x['m'], x['own'] = N(x['market_cap']), x['sh'] / x['e'] * x['c']
        r = x['m'] / x['own'] - 1
        print('BSE-only', len(x), 'tested', int(r.notna().sum()), 'off 5%', int((r.abs() > .05).sum()), 'off 15%', int((r.abs() > .15).sum()))
        for t, k in (('last filing after a quarter end (new shares filed)', x[(r < -.05) & (x['qe'] > '2026-09-30')]), ('others', x[(r.abs() > .15) & ~((r < -.05) & (x['qe'] > '2026-09-30'))])):
            print(t); print(k.assign(cr=cr(k['m']), own=cr(k['own']), bse_shares=(k['m'] / k['c']).round(0))[['isin', 'display_name', 'cr', 'own', 'c', 'sh', 'bse_shares', 'e', 'qe']].to_string())
    q('D BSE-only market cap', d)

    def e():
        M = read('artifacts/past_moves.parquet').copy(); print(list(M.columns), len(M))
        M['d'] = D(M['day'].astype(str))
        X = read('artifacts/past_prices.parquet').copy(); X['d'] = D(X['date'].astype(str))
        a = f.copy(); a['line'] = a['isin'].str[:9]; a = a[a['ex_date'].between('2025-10-08', '2026-12-28')].drop_duplicates(['line', 'ex_date', 'purpose', 'e'])
        a = a[~a['isin'].isin(['INE076B01028', 'INE105A01035'])]
        px = B.px.assign(line=B.px['isin'].str[:9], r=B.px['exchange'].ne('NSE')).sort_values(['line', 'date', 'r']).drop_duplicates(['line', 'date'])
        g = X.merge(px[['line', 'date', 'close']].rename(columns={'date': 'd', 'close': 'raw'}), on=['line', 'd'])
        g['q'] = g['close'] / g['raw']; g = g.sort_values(['line', 'd'])
        out = []
        for r in a.sort_values('ex_date').itertuples():
            z = g[g['line'] == r.line]; b0, a0 = z[z['d'] < r.ex_date], z[z['d'] >= r.ex_date]
            if len(b0) and len(a0):
                out.append((r.isin, nm(r.isin), r.src, r.ex_date.date(), r.purpose, round(r.e, 4), round(b0['q'].iloc[-1] / a0['q'].iloc[0], 4)))
        o = pd.DataFrame(out, columns=['isin', 'co', 'src', 'ex', 'purpose', 'filed', 'applied']).sort_values('ex')
        o['day'] = o.groupby(['isin', 'ex'])['filed'].transform('prod')
        bad = o[((o['applied'] / o['day']) - 1).abs() > .02]
        print('splits and bonuses since Oct 2025 with ten-year prices', len(o), 'not applied as filed', len(bad)); print(bad.to_string())
        lines = {i[:9]: x for i, x in zip(bad['isin'], bad['ex'])}
        k = M[M['line'].isin(lines)]
        for h, n in (('after_6M', 182), ('after_12M', 365)):
            z = k[(k['d'] + pd.Timedelta(days=n) >= pd.to_datetime(k['line'].map(lines))) & N(k[h]).notna()]
            print(h, 'past moves whose return crosses one of these', len(z)); print(z[['line', 'day', 'kind', 'side', 'price', h]].assign(co=z['line'].map({i[:9]: nm(i) for i in bad['isin']})).to_string())
    q('E ten-year file: splits and bonuses of the last 14 months', e)
