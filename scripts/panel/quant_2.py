"""Quant auditor 2: the cases behind the first run. Read only. Companies and figures only, no person named."""


import numpy as np
import pandas as pd

from panel.quant_1 import D, N, Base, q


def run(read, keys):
    B = Base(read, keys)
    nm = lambda i: B.name.get(i, '')
    S, P = B.sec, B.P.set_index('isin')
    L = set(B.H['isin'])
    IT, DL = read('clean/current/insider_trades.parquet'), read('clean/current/deals.parquet')
    fac = B.fac.assign(co=B.fac['isin'].map(nm))
    filed = B.filed().dropna(subset=['isin', 'ex_date', 'e']).drop_duplicates(['isin', 'ex_date', 'purpose', 'e'])
    filed = filed[~filed['isin'].isin(['INE076B01028', 'INE105A01035'])]

    def a():
        x = S[S['isin'].isin(L)].copy()
        x['m'], x['pm'] = N(x['market_cap']), N(x['isin'].map(P['market_cap']))
        sh = B.sh.drop_duplicates('isin', keep='last').set_index('isin')
        x['sh'], x['qe'], x['c'] = x['isin'].map(sh['total_shares']), x['isin'].map(sh['quarter_end']), x['isin'].map(P['latest_close'])
        x['own'] = x['sh'] * x['c']
        r = x['pm'] / x['m'] - 1
        print('universe', len(x), 'no cap in price summary', int(x['pm'].isna().sum()), 'of them NSE listed', int((x['pm'].isna() & x['nse_symbol'].notna()).sum()))
        print('both', int(r.notna().sum()), 'over 2%', int((r.abs() > .02).sum()), 'over 5%', int((r.abs() > .05).sum()), 'over 15%', int((r.abs() > .15).sum()))
        y = x[(r.abs() > .02)].copy()
        for k in ('m', 'pm', 'own', 'nse_market_cap', 'bse_market_cap'):
            y[k] = (N(y[k]) / 1e7).round(0)
        y['bucket'] = y['isin'].map(P['mcap_bucket'])
        print(y.sort_values('m', ascending=False)[['isin', 'display_name', 'm', 'pm', 'own', 'nse_market_cap', 'bse_market_cap', 'c', 'sh', 'qe', 'bucket']].to_string())
        big = x[x['pm'].isna()].sort_values('m', ascending=False)
        print('largest with no cap'); print(big[['isin', 'display_name', 'nse_symbol', 'm']].head(12).to_string())
        n = x[(x['pm'] / x['own'] - 1).abs() > .03]
        print('price summary cap over 3% off the last filed shares x close (raw)', len(n), 'over 10%', int(((x['pm'] / x['own'] - 1).abs() > .1).sum()))
    q('A two market caps for one company', a)

    def b():
        T = IT[IT['isin'].isin(L)].copy(); T['d'] = D(T['trade_date_to'].astype(str)); T['pub'] = D(T['broadcast_date'].astype(str))
        f2 = fac[~fac['isin'].map(lambda i: False)]
        rows = []
        for r in f2.itertuples():
            e = filed[filed['isin'].str[:9].eq(r.isin[:9]) & (filed['ex_date'] > r.pd) & (filed['ex_date'] <= r.date)]
            if len(e) or r.f > .985:
                continue
            for t, X, dc in (('insider', T, 'd'), ('deal', DL.assign(d=D(DL['date'].astype(str)), pub=D(DL['date'].astype(str))), 'd')):
                k = X[X['isin'].eq(r.isin) & (X['d'] < r.date)]
                if t == 'insider':
                    k = k[k['is_market'].astype(bool) & k['side'].isin(['BUY', 'SELL'])]
                for s, g in k.groupby('side'):
                    v = N(g['value']); n = N(g['quantity'])
                    avg = v.sum() / n.sum() if n.sum() else np.nan
                    now = P['latest_close'].get(r.isin)
                    rows.append((r.isin, r.co, r.date.date(), round(r.f, 3), t, s, len(g), g['d'].min().date(), g['d'].max().date(), g['pub'].max().date(), round(v.sum() / 1e7, 2), round(avg, 2), now, round((now / avg - 1) * 100, 1), round((now / avg / r.f - 1) * 100, 1)))
        z = pd.DataFrame(rows, columns=['isin', 'co', 'ex', 'f', 'table', 'side', 'n', 'first', 'last', 'public', 'cr', 'avg', 'now', 'shown', 'right'])
        print('rows of trades before a demerger or rights step', int(z['n'].sum()), 'companies', z['isin'].nunique()); print(z.sort_values('cr', ascending=False).to_string())
    q('B trades before a demerger or rights issue: average paid against now', b)

    def c():
        ks = sorted(keys('ledger/ideas/')); print('ledger files', len(ks), ks[-3:])
        X = pd.concat([read(k).assign(run=k[-23:-8]) for k in ks if k.endswith('.parquet')], ignore_index=True)
        print(list(X.columns))
        st = fac[fac['f'] < .985]
        y = X[X['isin'].isin(set(st['isin']))]
        c = [k for k in ('run', 'isin', 'verdict', 'signal', 'kind', 'close', 'avg_price', 'move_since', 'day', 'last_seen') if k in y]
        print(y[c].assign(co=y['isin'].map(nm)).tail(60).to_string())
        F = read('artifacts/forward_outcomes.parquet'); print(list(F.columns))
        y = F[F['isin'].isin(set(st['isin']))]; print(y[[k for k in F.columns if k not in ('who', 'person', 'names', 'people')][:22]].head(40).to_string())
    q('C cards and forward record of companies with a step', c)

    def d():
        T = DL.copy(); T['d'] = D(T['date'].astype(str)); T['tab'] = 'deals'
        U = IT.copy(); U['d'] = D(U['trade_date_to'].astype(str)); U['tab'] = 'insider'
        A = pd.concat([T, U], ignore_index=True)[['tab', 'isin', 'd', 'side', 'quantity', 'price', 'value', 'pct_of_mcap', 'market_cap_at_trade', 'market_cap_basis', 'market_cap', 'nse_symbol', 'kind', 'is_market', 'holding_before', 'holding_after', 'is_primary', 'flags']]
        A = A[A['market_cap_basis'].eq('shares_x_close')].dropna(subset=['d']).sort_values('d')
        g = pd.merge_asof(A, B.sh.rename(columns={'quarter_end': 'qe'}).sort_values('qe'), left_on='d', right_on='qe', by='isin')
        f = filed.copy(); f['iss'] = f['isin'].str[:9]
        E = {i: list(zip(x['ex_date'], x['e'])) for i, x in f.drop_duplicates(['iss', 'ex_date', 'purpose', 'e']).groupby('iss')}
        g['e'] = [np.prod([v for dd, v in E.get(i[:9], []) if qe < dd <= dt] or [1.0]) if pd.notna(qe) else 1.0 for i, qe, dt in zip(g['isin'], g['qe'], g['d'])]
        y = g[(g['e'] - 1).abs() > .01].copy()
        y['implied'] = N(y['quantity']) / N(y['pct_of_mcap']) * 100
        y['right_pct'] = N(y['pct_of_mcap']) * y['e']
        nxt = []
        for i, dt in zip(y['isin'], y['d']):
            k = B.sh[(B.sh['isin'] == i) & (B.sh['quarter_end'] >= dt)]
            nxt.append(k['total_shares'].iloc[0] if len(k) else np.nan)
        y['next_shares'] = nxt
        y['pct_next'] = N(y['quantity']) / y['next_shares'] * 100
        print('BSE-only trades between a split or bonus and the next filing', len(y), 'by table', y.groupby('tab').size().to_dict(), 'companies', y['isin'].nunique())
        print(y.assign(co=y['isin'].map(nm), cr=(N(y['value']) / 1e7).round(2), cap=(N(y['market_cap_at_trade']) / 1e7).round(0))[['tab', 'isin', 'co', 'd', 'side', 'quantity', 'price', 'cr', 'pct_of_mcap', 'e', 'right_pct', 'total_shares', 'qe', 'next_shares', 'pct_next', 'cap', 'kind']].round(3).to_string())
    q('D share of the company after a split and before the next filing', d)

    def e():
        U = IT.copy(); U['d'] = D(U['trade_date_to'].astype(str))
        U['sh0'], U['sh1'] = N(U['holding_before']), N(U['holding_after'])
        U = U[N(U['pct_of_mcap']).notna() & N(U['quantity']).gt(0)].sort_values('d')
        g = pd.merge_asof(U.dropna(subset=['d', 'isin']), B.sh.rename(columns={'quarter_end': 'qe'}).sort_values('qe'), left_on='d', right_on='qe', by='isin')
        g['own'] = N(g['quantity']) / g['total_shares'] * 100
        g['r'] = N(g['pct_of_mcap']) / g['own']
        g['moved'] = (g['sh1'] - g['sh0']).abs() / N(g['quantity'])
        ok = g['moved'].between(.99, 1.01)
        for m in (True, False):
            k = g[ok & g['is_market'].astype(bool).eq(m)]
            print('market' if m else 'off market', 'rows whose holding moved by the quantity', len(k), 'share shown under half', int((k['r'] < .5).sum()), 'over double', int((k['r'] > 2).sum()), 'by kind', k[(k['r'] < .5) | (k['r'] > 2)].groupby('kind').size().to_dict())
        y = g[ok & ((g['r'] < .5) | (g['r'] > 2)) & (g['own'] > .5)]
        z = y.assign(co=y['isin'].map(nm), cr=(N(y['value']) / 1e7).round(2)).sort_values('own', ascending=False)
        print('shown wrong by 2x where the trade was over 0.5% of the company', len(z))
        print(z[['isin', 'co', 'd', 'side', 'kind', 'is_market', 'quantity', 'price', 'cr', 'pct_of_mcap', 'own', 'market_cap_basis', 'total_shares', 'qe', 'needs_review']].head(90).round(3).to_string())
        k = g[(g['market_cap_basis'] == 'latest') & g['is_market'].astype(bool) & g['own'].gt(.05)]
        print('basis latest, market trades', len(k), 'off 20%', int(((k['r'] > 1.2) | (k['r'] < .83)).sum()), 'off 50%', int(((k['r'] > 1.5) | (k['r'] < .67)).sum()))
        x = DL.assign(d=D(DL['date'].astype(str)))
        x = pd.merge_asof(x[x['isin'].notna() & N(x['pct_of_mcap']).notna()].sort_values('d'), B.sh.rename(columns={'quarter_end': 'qe'}).sort_values('qe'), left_on='d', right_on='qe', by='isin')
        x['own'] = N(x['quantity']) / x['total_shares'] * 100; x['r'] = N(x['pct_of_mcap']) / x['own']
        k = x[x['market_cap_basis'].eq('latest') & x['own'].notna()]
        print('deals basis latest', len(k), 'off 20%', int(((k['r'] > 1.2) | (k['r'] < .83)).sum()), 'off 50%', int(((k['r'] > 1.5) | (k['r'] < .67)).sum()), 'primary', int(k['is_primary'].fillna(False).astype(bool).sum()))
        k = k[(k['r'] > 1.5) | (k['r'] < .67)].sort_values('own', ascending=False)
        first = B.px[B.px['exchange'].eq('NSE')].groupby('isin')['date'].min()
        bc = B.px[B.px['exchange'].eq('BSE')][['isin', 'date', 'close']].rename(columns={'date': 'd', 'close': 'bse_close'})
        k = k.merge(bc, on=['isin', 'd'], how='left')
        print(k.assign(co=k['isin'].map(nm), nse_from=k['isin'].map(first), cap=(N(k['market_cap_at_trade']) / 1e7).round(0), right=(k['total_shares'] * k['bse_close'] / 1e7).round(0))[['isin', 'co', 'nse_symbol', 'nse_from', 'd', 'side', 'quantity', 'price', 'bse_close', 'pct_of_mcap', 'own', 'total_shares', 'qe', 'cap', 'right']].head(60).round(2).to_string())
    q('E share of the company: rupees over market cap against shares over shares', e)

    def f():
        M = read('artifacts/past_prices.parquet').copy(); M['d'] = D(M['date'].astype(str))
        for i in ('INE0LEX01011', 'INE0LR101013', 'INE173M01012', 'INE0GXK01018', 'INE1FL101016', 'INE0O0201019', 'INE0NCC01015', 'INE0I7D01019'):
            m = M[M['line'].eq(i[:9]) & (M['d'] >= '2025-10-01')]
            r = B.px[B.px['isin'].str[:9].eq(i[:9])]
            z = m.merge(r[['date', 'exchange', 'close', 'series']].rename(columns={'date': 'd', 'close': 'raw'}), on='d', how='left').merge(B.H[B.H['isin'].eq(i)][['date', 'close']].rename(columns={'date': 'd', 'close': 'line_close'}), on='d', how='left')
            z['r'] = z['close'] / z['raw']
            print(nm(i), i); print(z[['d', 'exchange', 'series', 'close', 'raw', 'line_close', 'r']].round(3).to_string())
            k = r.sort_values('date').assign(mv=lambda t: t.groupby('exchange')['close'].pct_change(), rs=lambda t: t['prev_close'] / t.groupby('exchange')['close'].shift())
            k = k[(k['date'] >= '2025-10-01') & ((k['rs'] - 1).abs() > .015)]
            print('exchange base resets'); print(k[['date', 'exchange', 'series', 'open', 'close', 'prev_close', 'rs', 'mv', 'volume']].round(3).tail(8).to_string())
            print('actions', B.act[B.act['isin'].astype(str).str[:9].eq(i[:9])][['src', 'purpose', 'subject', 'ex_date', 'ratio', 'rights_issue_price']].to_string())
    q('F the lines the ten-year file and the daily file disagree on', f)

    def g():
        for i, d0 in (('INE417T01026', '2026-09-24'), ('INE702C01027', '2026-11-23'), ('INE878E01021', '2026-06-02')):
            k = B.px[B.px['isin'].eq(i) & B.px['date'].between(pd.Timestamp(d0) - pd.Timedelta(days=5), pd.Timestamp(d0) + pd.Timedelta(days=5))]
            print(nm(i)); print(k[['date', 'exchange', 'series', 'open', 'high', 'low', 'close', 'prev_close', 'volume']].to_string())
            print(B.act[B.act['isin'].eq(i)][['src', 'purpose', 'subject', 'ex_date', 'dividend_per_share']].to_string())
        for i in ('INE473A01011', 'INE250K01012', 'INE715B01021', 'INE076B01028', 'INE105A01035', 'INE614R01014', 'INE545A01024', 'INE658D01029'):
            print(nm(i)); print(B.act[B.act['isin'].astype(str).str[:9].eq(i[:9])][['src', 'purpose', 'subject', 'ex_date', 'dividend_per_share', 'ratio']].to_string())
        m = read('clean/current/mf_stock_month.parquet')
        print(m[m['isin'].isin(['INE076B01028', 'INE105A01035'])][['isin', 'month', 'house_kind', 'total_shares', 'total_shares_quarter', 'total_shares_factor', 'active_shares', 'active_net']].to_string())
        z = m[N(m['total_shares_factor']).sub(1).abs() > .01]; print('fund rows with a share factor', len(z), z.groupby('isin')['total_shares_factor'].first().to_dict())
    q('G single cases', g)

    def h():
        A = B.act[B.act['purpose'].eq('dividend')].copy(); A['dps'] = N(A['dividend_per_share'])
        A = A.groupby(['src', 'isin', 'ex_date'])['dps'].sum().groupby(['isin', 'ex_date']).max().reset_index()
        w = B.raw.sort_values(['isin', 'date']).copy(); w['before'] = w.groupby('isin')['raw'].shift()
        m = A.merge(w, left_on=['isin', 'ex_date'], right_on=['isin', 'date']); m['y'] = m['dps'] / m['before']
        asof = B.H['date'].max()
        k = m[(m['y'] > .05) & (m['ex_date'] > asof - pd.Timedelta(days=365))]
        out = []
        for r in k.itertuples():
            h = B.H[B.H['isin'].eq(r.isin) & (B.H['date'] >= asof - pd.Timedelta(days=365))].copy()
            h['tr'] = np.where(h['date'] < r.ex_date, h['close'] * (1 - r.y), h['close'])
            c = h['close'].iloc[-1]
            u = h[h['date'] <= asof - pd.Timedelta(days=180)]
            out.append((r.isin, nm(r.isin), r.ex_date.date(), r.dps, round(r.y, 3), round((c / h['close'].max() - 1) * 100, 1), round((c / h['tr'].max() - 1) * 100, 1), round((c / u['close'].iloc[-1] - 1) * 100, 1) if len(u) else None, round((c / u['tr'].iloc[-1] - 1) * 100, 1) if len(u) else None))
        print(pd.DataFrame(out, columns=['isin', 'co', 'ex', 'dps', 'yield', 'off_high_shown', 'off_high_less_dividend', 'ret180_shown', 'ret180_less_dividend']).to_string())
    q('H dividends over 5% of the price', h)

    def i():
        x = DL.assign(d=D(DL['date'].astype(str)))
        x = x[x['market_cap_basis'].eq('trade_date') & x['isin'].notna() & N(x['pct_of_mcap']).notna()].sort_values('d')
        x = pd.merge_asof(x, B.sh.rename(columns={'quarter_end': 'qe'}).sort_values('qe'), left_on='d', right_on='qe', by='isin')
        f = filed.copy(); f['iss'] = f['isin'].str[:9]
        E = {k: list(zip(z['ex_date'], z['e'])) for k, z in f.drop_duplicates(['iss', 'ex_date', 'purpose', 'e']).groupby('iss')}
        x['e'] = [np.prod([v for dd, v in E.get(k[:9], []) if qe < dd <= dt] or [1.0]) if pd.notna(qe) else 1.0 for k, qe, dt in zip(x['isin'], x['qe'], x['d'])]
        x['true'] = x['total_shares'] / x['e']; x['right'] = N(x['quantity']) / x['true'] * 100
        r = N(x['pct_of_mcap']) / x['right']
        print('NSE deals tested', len(x), 'shown over 1.15 times the filed count', int((r > 1.15).sum()), 'under .87', int((r < .87).sum()))
        y = x[(r > 1.15)]
        print(y.groupby('isin').agg(n=('d', 'size'), first=('d', 'min'), last=('d', 'max'), shown=('pct_of_mcap', 'max'), right=('right', 'max'), shares=('true', 'last'), qe=('qe', 'last')).assign(co=lambda t: t.index.map(nm)).sort_values('n', ascending=False).round(3).to_string())
    q('I NSE deals: the listed count behind the filed count', i)

    def j():
        J = B.filed(); T = IT[IT['isin'].isin(L)].copy(); T['d'] = D(T['trade_date_to'].astype(str))
        from insiders_clean.slim import split_since
        lo = B.H['date'].min(); st = fac
        f = filed.copy(); f['iss'] = f['isin'].str[:9]; f = f.drop_duplicates(['iss', 'ex_date', 'purpose', 'e'])
        for t, X in (('insider', T), ('deals', DL[DL['isin'].isin(L)].assign(d=D(DL['date'].astype(str))))):
            X = X[X['d'] < lo].copy(); X['shown'] = split_since(X, B.P, 'd').to_numpy()
            X['want'] = [np.prod(list(f[(f['iss'] == i[:9]) & (f['ex_date'] > dd) & (f['ex_date'] <= lo)]['e']) + list(st[st['isin'] == i]['f'])) for i, dd in zip(X['isin'], X['d'])]
            bad = ~((X['shown'] / X['want'] - 1).abs() < .02)
            print(t, 'before the line starts', len(X), 'off', int(bad.sum()))
            print(X[bad].groupby('isin').agg(n=('d', 'size'), first=('d', 'min'), last=('d', 'max'), buys=('side', lambda s: int(s.eq('BUY').sum())), shown=('shown', 'median'), want=('want', 'median')).assign(co=lambda z: z.index.map(nm)).round(4).to_string())
        x = X
    q('J trades of October and November 2025', j)
