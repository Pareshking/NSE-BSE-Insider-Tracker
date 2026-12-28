"""Quant auditor: independent tests of prices, factors, market caps. Read only. Companies and figures only."""
import sys
import traceback

import numpy as np
import pandas as pd

pd.set_option('display.max_rows', 500, 'display.width', 250, 'display.max_columns', 60)
N = lambda s: pd.to_numeric(s, errors='coerce')
D = lambda s: pd.to_datetime(s, errors='coerce', format='mixed').dt.tz_localize(None).dt.normalize()
EQ = ['EQ', 'BE', 'BZ', 'SM', 'ST', 'SZ']


def q(title, fn):
    print('\n=====', title)
    try:
        fn()
    except Exception:  # noqa: BLE001
        print('ERROR', traceback.format_exc()[-900:].replace('\n', ' | '))
    sys.stdout.flush()


class Base:
    def __init__(s, read, keys):
        s.read, s.keys = read, keys
        fr = []
        for k in keys('prices/daily/'):
            if k.endswith('.parquet'):
                d = read(k)
                fr.append(d[['date', 'exchange', 'isin', 'symbol', 'series', 'open', 'high', 'low', 'close', 'prev_close', 'volume', 'value']])
        px = pd.concat(fr, ignore_index=True)
        px['date'] = D(px['date'].astype(str))
        px = px[px['isin'].astype(str).str.match(r'INE.{4}(?:01|23|25)') & ~(px['exchange'].eq('NSE') & px['series'].isin(['BL', 'T0']))]
        for c in ('open', 'high', 'low', 'close', 'prev_close', 'volume', 'value'):
            px[c] = N(px[c])
        px = px[px['close'] > 0].sort_values('value', ascending=False).drop_duplicates(['exchange', 'isin', 'date'])
        s.px = px.sort_values(['isin', 'date']).reset_index(drop=True)
        fr = []
        for k in keys('marketcap/daily/nse/'):
            if k.endswith('.parquet'):
                d = read(k)
                fr.append(d[[c for c in ('date', 'symbol', 'series', 'issue_size', 'close', 'market_cap', 'category') if c in d]])
        mc = pd.concat(fr, ignore_index=True)
        mc['date'] = D(mc['date'].astype(str))
        mc['symbol'] = mc['symbol'].astype(str).str.strip()
        for c in ('issue_size', 'close', 'market_cap'):
            mc[c] = N(mc[c])
        s.mc = mc[mc['series'].astype(str).str.strip().isin(EQ)].sort_values(['symbol', 'date']).drop_duplicates(['symbol', 'date'], keep='last')
        s.sec = read('clean/current/securities.parquet')
        s.name = s.sec.set_index('isin')['display_name'].astype(str).str[:24].to_dict()
        s.nsym = s.sec.dropna(subset=['nse_symbol']).set_index('isin')['nse_symbol'].to_dict()
        s.H = read('artifacts/price_history.parquet').copy()
        s.H['date'] = D(s.H['date'].astype(str))
        s.P = read('artifacts/prices_summary_slim.parquet').copy()
        s.sh = pd.concat([read('clean/current/shareholding.parquet')[['isin', 'quarter_end', 'total_shares']],
                          read('clean/current/bse_shareholding.parquet')[['isin', 'quarter_end', 'total_shares']]], ignore_index=True)
        s.sh['quarter_end'], s.sh['total_shares'] = D(s.sh['quarter_end'].astype(str)), N(s.sh['total_shares'])
        s.sh = s.sh.dropna().sort_values('quarter_end').drop_duplicates(['isin', 'quarter_end'], keep='last')
        a, b = read('clean/current/actions.parquet').assign(src='NSE'), read('clean/current/bse_actions.parquet').assign(src='BSE')
        s.act = pd.concat([a, b], ignore_index=True)
        s.act['ex_date'] = D(s.act['ex_date'].astype(str))
        s.raw = s.rawline()
        s.fac = s.steps()

    def rawline(s):
        """The raw print behind each point of the site's line: NSE first, BSE next; a share's earlier ISIN by its first nine characters."""
        p = s.px.assign(iss=s.px['isin'].str[:9], r=s.px['exchange'].ne('NSE').astype(int))
        p = p.sort_values(['r', 'value'], ascending=[True, False]).rename(columns={'isin': 'pisin', 'close': 'raw'})
        h = s.H.assign(iss=s.H['isin'].str[:9])
        m = h.merge(p[['iss', 'date', 'pisin', 'raw', 'high', 'low', 'r', 'prev_close', 'value']], on=['iss', 'date'], how='left')
        m['own'] = m['pisin'].ne(m['isin']).astype(int)
        m = m.sort_values(['own', 'r']).drop_duplicates(['isin', 'date']).sort_values(['isin', 'date']).reset_index(drop=True)
        m['q'] = m['close'] / m['raw']
        return m

    def steps(s):
        m = s.raw.dropna(subset=['q']).copy()
        g = m.groupby('isin')
        m['f'] = g['q'].shift() / m['q']
        m['before'], m['pd'] = g['raw'].shift(), g['date'].shift()
        m['move'] = m['raw'] / m['before']
        return m[(m['f'] - 1).abs() > .003].copy()

    def filed(s):
        a = s.act[s.act['purpose'].isin(['bonus', 'split'])].copy()
        r = a['ratio'].astype(str).str.extract(r'([\d.]+)\s*:\s*([\d.]+)').astype(float)
        a['e'] = np.where(a['purpose'].eq('bonus'), r[1] / (r[0] + r[1]), N(a['face_value_to']) / N(a['face_value_from']))
        return a


def run(read, keys):
    B = Base(read, keys)
    print('prices', B.px['date'].min(), B.px['date'].max(), len(B.px), 'mcap', B.mc['date'].min(), B.mc['date'].max(), len(B.mc))
    print('line points', len(B.H), 'isins', B.H['isin'].nunique(), 'no raw print', int(B.raw['raw'].isna().sum()), 'steps', len(B.fac))
    nm = lambda i: B.name.get(i, '')
    shq = {i: g for i, g in B.sh.groupby('isin')}
    mcq = {i: g.set_index('date')['issue_size'] for i, g in B.mc.groupby('symbol')}

    def quarter_ratio(isin, d):
        g = shq.get(isin)
        if g is None:
            return np.nan, None, None
        a, b = g[g['quarter_end'] < d], g[g['quarter_end'] >= d]
        if not len(a) or not len(b):
            return np.nan, None, None
        return b['total_shares'].iloc[0] / a['total_shares'].iloc[-1], a['quarter_end'].iloc[-1].date(), b['quarter_end'].iloc[0].date()

    def size_ratio(isin, d, days=45):
        g = mcq.get(B.nsym.get(isin))
        if g is None:
            return np.nan
        a, b = g[g.index < d], g[(g.index >= d) & (g.index <= d + pd.Timedelta(days=days))]
        return b.iloc[-1] / a.iloc[-1] if len(a) and len(b) else np.nan

    def t1():
        F = B.filed()
        rows = []
        for r in B.fac.itertuples():
            e = F[F['isin'].str[:9].eq(r.isin[:9]) & (F['ex_date'] > r.pd) & (F['ex_date'] <= r.date)]
            qr, qa, qb = quarter_ratio(r.isin, r.date)
            sr = size_ratio(r.isin, r.date)
            rows.append(dict(isin=r.isin, co=nm(r.isin), date=r.date.date(), f=round(r.f, 4), move=round(r.move, 3), filed=round(e.drop_duplicates(['purpose', 'e'])['e'].prod(), 4) if len(e) else np.nan,
                             inv=round(1 / r.f, 3), q_ratio=round(qr, 3), qa=qa, qb=qb, size=round(sr, 3)))
        x = pd.DataFrame(rows)
        sb = x['filed'].notna()
        print('applied steps', len(x), 'with filed bonus/split', int(sb.sum()))
        print('filed ones with a quarter count both sides', int((sb & x.q_ratio.notna()).sum()), 'with NSE size', int((sb & x['size'].notna()).sum()))
        bad = sb & (((x.q_ratio / x.inv - 1).abs() > .05) | ((x['size'] / x.inv - 1).abs() > .05) | ((x.f / x.filed - 1).abs() > .01))
        print('filed, off any measure by 5%'); print(x[bad].to_string())
        print('applied with no bonus/split filed'); print(x[~sb].to_string())
    q('1 every applied factor against share counts', t1)

    def t2():
        F = B.filed().drop_duplicates(['isin', 'ex_date', 'purpose', 'e'])
        F = F[F['isin'].isin(set(B.H['isin'])) | F['isin'].str[:9].isin(set(B.H['isin'].str[:9]))]
        lo, hi = B.H['date'].min(), B.H['date'].max()
        rows = []
        for r in F.itertuples():
            if not lo < r.ex_date <= hi:
                continue
            k = B.fac[B.fac['isin'].str[:9].eq(r.isin[:9]) & (B.fac['date'] >= r.ex_date) & (B.fac['pd'] < r.ex_date)]
            if not len(k):
                L = B.raw[B.raw['isin'].str[:9].eq(r.isin[:9])]
                a, b = L[L['date'] < r.ex_date], L[L['date'] >= r.ex_date]
                rows.append((r.src, r.isin, nm(r.isin) or r.company, r.purpose, r.ex_date.date(), r.ratio, r.face_value_from, r.face_value_to, a['raw'].iloc[-1] if len(a) else None,
                             b['raw'].iloc[0] if len(b) else None, b['date'].iloc[0].date() if len(b) else None))
        print('filed bonus/split in the line window', int(F['ex_date'].between(lo, hi).sum()), 'not applied', len(rows))
        print(pd.DataFrame(rows).to_string())
    q('2 filed bonus or split with no step in the line', t2)

    def t3():
        fac = {i: g for i, g in B.fac.groupby('isin')}
        raw = {i: g for i, g in B.raw.dropna(subset=['raw']).groupby('isin')}
        rows, n = [], 0
        for i, g in B.sh[B.sh['isin'].isin(set(B.H['isin']))].groupby('isin'):
            g = g[g['quarter_end'] >= '2025-09-01']
            for a, b in zip(g.itertuples(), g.iloc[1:].itertuples()):
                n += 1
                f = fac.get(i)
                k = f[(f['date'] > a.quarter_end) & (f['date'] <= b.quarter_end)]['f'].prod() if f is not None else 1
                r = b.total_shares / a.total_shares * k
                if r > 1.45 or r < .8:
                    L = raw[i]; L = L[(L['date'] > a.quarter_end) & (L['date'] <= b.quarter_end + pd.Timedelta(days=5))]
                    mv = (L['close'] / L['close'].shift()) if len(L) else pd.Series(dtype=float)
                    rows.append((i, nm(i), a.quarter_end.date(), b.quarter_end.date(), int(a.total_shares), int(b.total_shares), round(k, 3), round(r, 3),
                                 round(mv.min(), 3) if len(mv) else None, L.loc[mv.idxmin(), 'date'].date() if len(mv.dropna()) else None, round(mv.max(), 3) if len(mv) else None))
        print('quarter pairs', n)
        print(pd.DataFrame(rows, columns=['isin', 'co', 'qa', 'qb', 'before', 'after', 'applied', 'left_over', 'worst_day', 'on', 'best_day']).sort_values('left_over').to_string())
    q('3 share count jumps the line does not know', t3)

    def t4():
        m = B.raw.copy(); g = m.groupby('isin')
        m['mv'], m['pd'], m['n'] = m['close'] / g['close'].shift(), g['date'].shift(), g.cumcount()
        m['rawmv'] = m['raw'] / g['raw'].shift()
        days = pd.Series(range(m['date'].nunique()), index=sorted(m['date'].unique()))
        m['gap'] = m['date'].map(days) - m['pd'].map(days)
        first = B.px.groupby(B.px['isin'].str[:9])['date'].min()
        m['age'] = (m['date'] - m['isin'].str[:9].map(first)).dt.days
        x = m[((m['mv'] > 1.21) | (m['mv'] < .79)) & (m['gap'] == 1)]
        a = B.act.dropna(subset=['isin', 'ex_date']).groupby(['isin', 'ex_date'])['purpose'].agg(lambda s: ','.join(sorted(set(map(str, s)))))
        x = x.assign(co=x['isin'].map(nm), act=[a.get((i, d), '') for i, d in zip(x['isin'], x['date'])], src=np.where(x['r'].eq(0), 'NSE', 'BSE'))
        print('sessions tested', int((m['gap'] == 1).sum()), 'past any band', len(x))
        print(x[['isin', 'co', 'date', 'age', 'mv', 'rawmv', 'raw', 'prev_close', 'src', 'act', 'value']].round(3).to_string())
    q('4 one-session moves of the line past the 20% band', t4)

    def t5():
        w = B.px.pivot_table(index=['isin', 'date'], columns='exchange', values=['close', 'value'])
        x = w.dropna()
        r = x[('close', 'NSE')] / x[('close', 'BSE')]
        v = x['value'].min(axis=1)
        for lim, vol in ((.03, 1e6), (.05, 1e6), (.05, 1e5), (.10, 1e5)):
            print('days both', len(x), f'over {lim:.0%} apart with Rs {vol:.0f} on both', int((((r - 1).abs() > lim) & (v > vol)).sum()))
        y = x[((r - 1).abs() > .05) & (v > 1e6)]
        y = y.reset_index(); y.columns = ['_'.join(map(str, c)).strip('_') for c in y.columns]
        print(y.assign(co=y['isin'].map(nm)).tail(60).to_string())
        l = B.px.sort_values('date').drop_duplicates(['isin', 'exchange'], keep='last')
        print('last session by exchange', l.groupby('exchange')['date'].max().to_dict())
    q('5 NSE against BSE', t5)

    def t6():
        P = B.P[B.P['isin'].isin(set(B.H['isin']))].copy()
        asof = B.H['date'].max(); print('as of', asof, 'rows', len(P))
        H = B.H.sort_values(['isin', 'date'])
        yr = H[H['date'] >= asof - pd.Timedelta(days=365)].groupby('isin')['close'].agg(['max', 'min', 'last', 'count'])
        P = P.merge(yr, left_on='isin', right_index=True, how='left')
        for n in (90, 180):
            k = H[H['date'] <= asof - pd.Timedelta(days=n)].groupby('isin').agg(c=('close', 'last'), d=('date', 'last'))
            P[f'my{n}'] = P['isin'].map(k['c']).rdiv(1) * P['last']; P[f'my{n}'] -= 1; P[f'd{n}'] = P['isin'].map(k['d'])
            bad = (P[f'my{n}'] - N(P[f'ret_{n}d'])).abs() > .005
            print(f'ret_{n}d off by 0.5 points', int(bad.sum()), 'of', int(P[f'my{n}'].notna().sum()), 'start print over 10 days before', int(((asof - pd.Timedelta(days=n) - P[f'd{n}']).dt.days > 10).sum()))
            print(P[bad][['isin', 'name', f'ret_{n}d', f'my{n}']].head(15).to_string())
        for a, b in (('high_52w', 'max'), ('low_52w', 'min'), ('latest_close', 'last')):
            bad = (N(P[a]) / P[b] - 1).abs() > .002; print(a, 'off', int(bad.sum())); print(P[bad][['isin', 'name', a, b]].head(10).to_string())
        R = B.raw[B.raw['date'] >= asof - pd.Timedelta(days=365)].assign(ah=lambda d: d['high'] * d['q'], al=lambda d: d['low'] * d['q'])
        both = R.groupby('isin').agg(ih=('ah', 'max'), il=('al', 'min'))
        P = P.merge(both, left_on='isin', right_index=True, how='left')
        off, ioff = P['latest_close'] / P['high_52w'] - 1, P['latest_close'] / P['ih'] - 1
        print('site off-high against the exchange intraday high, points:', ((off - ioff) * 100).describe(percentiles=[.5, .9, .99]).round(2).to_dict())
        print('site says at or within 1% of high, intraday says over 5% below', int(((off > -.01) & (ioff < -.05)).sum()))
        stale = (asof - D(P['last_date'].astype(str))).dt.days
        print('last print over 7 days before', int((stale > 7).sum())); print(P[stale > 7].assign(stale=stale)[['isin', 'name', 'last_date', 'stale', 'market_cap', 'ret_90d', 'pct_off_high']].head(60).to_string())
    q('6 52 week range and returns from the line', t6)

    def t7():
        S = B.sec.copy(); P = B.P.set_index('isin')
        last = B.mc.drop_duplicates('symbol', keep='last').set_index('symbol')
        S['c'] = S['isin'].map(P['latest_close']); S['ld'] = S['isin'].map(P['last_date']); S['pm'] = S['isin'].map(P['market_cap'])
        S['size'], S['md'] = S['nse_symbol'].map(last['issue_size']), S['nse_symbol'].map(last['date'])
        sh = B.sh.drop_duplicates('isin', keep='last').set_index('isin')
        S['sh'], S['qe'] = S['isin'].map(sh['total_shares']), S['isin'].map(sh['quarter_end'])
        f = B.fac
        S['fs'] = [f[(f['isin'] == i) & (f['date'] > e)]['f'].prod() if pd.notna(e) else 1 for i, e in zip(S['isin'], S['qe'])]
        S['my_size'], S['my_sh'] = S['size'] * S['c'], S['sh'] / S['fs'] * S['c']
        S = S[N(S['market_cap']) >= 1e9]
        S['m'] = N(S['market_cap'])
        S['nse'] = S['nse_symbol'].notna()
        for c in ('my_size', 'my_sh', 'pm'):
            r = S['m'] / S[c] - 1
            print(c, 'NSE' , r[S.nse].describe(percentiles=[.01, .05, .5, .95, .99]).round(4).to_dict()); print(c, 'BSE only', r[~S.nse].describe(percentiles=[.01, .05, .5, .95, .99]).round(4).to_dict())
        cols = ['isin', 'display_name', 'm', 'pm', 'my_size', 'my_sh', 'c', 'size', 'sh', 'qe', 'fs', 'ld', 'md']
        x = S[((S['m'] / S['my_sh'] - 1).abs() > .12) | ((S['m'] / S['my_size'] - 1).abs() > .06)].copy()
        for c in ('m', 'pm', 'my_size', 'my_sh'):
            x[c] = (x[c] / 1e7).round(0)
        print('over 12% off shares x close, or 6% off NSE size x close', len(x)); print(x.sort_values('m', ascending=False)[cols].head(150).to_string())
        print('mcap files last date', B.mc['date'].max(), 'NSE companies whose size is older than that', int((S['md'] < B.mc['date'].max()).sum()))
    q('7 market cap', t7)

    def t8():
        F = B.fac[(B.fac['f'] < .97) | (B.fac['f'] > 1.03)]
        rows = []
        for r in F.itertuples():
            g = mcq.get(B.nsym.get(r.isin))
            if g is None: continue
            a, b = g[g.index < r.date], g[g.index >= r.date]
            if not len(a) or not len(b): continue
            want = a.iloc[-1] / r.f
            ok = b[(b / want - 1).abs() < .03]
            rows.append((r.isin, nm(r.isin), r.date.date(), round(r.f, 3), int(a.iloc[-1]), int(b.iloc[0]), ok.index[0].date() if len(ok) else None, int((b.index < ok.index[0]).sum()) if len(ok) else len(b)))
        x = pd.DataFrame(rows, columns=['isin', 'co', 'ex', 'f', 'before', 'on_ex', 'caught_up', 'sessions_late'])
        print('events', len(x), 'size right on the ex-date', int((x['sessions_late'] == 0).sum())); print(x[x['sessions_late'] > 0].to_string())
    q('8 days NSE issue size lags the ex-date', t8)

    def t9():
        from insiders_clean.slim import split_since
        Q = B.raw.dropna(subset=['q'])[['isin', 'date', 'q', 'raw']].rename(columns={'date': 'd'}).sort_values('d')
        for t, dc in (('insider_trades', 'trade_date_to'), ('deals', 'date')):
            T = read(f'clean/current/{t}.parquet')
            T = T[T['isin'].isin(set(B.H['isin']))].copy()
            T['d'] = D(T[dc].astype(str)); T['shown'] = split_since(T, B.P, dc).to_numpy()
            m = pd.merge_asof(T.dropna(subset=['d']).sort_values('d'), Q, on='d', by='isin', direction='forward', tolerance=pd.Timedelta(days=15))
            m['now'] = m['isin'].map(B.P.set_index('isin')['latest_close'])
            has = m['q'].notna()
            off = has & ~((m['shown'] / m['q'] - 1).abs() < .02)
            print(t, 'rows with a line', int(has.sum()), 'factor shown differs from the line by 2%', int(off.sum()), 'blank', int((has & m['shown'].isna()).sum()))
            m['price'] = N(m['price'])
            y = m[off].copy()
            if t == 'insider_trades':
                y = y[y['is_market'].astype(bool)]
            y['said'], y['right'] = (y['now'] / (y['price'] * y['shown']) - 1) * 100, (y['now'] / (y['price'] * y['q']) - 1) * 100
            k = y.groupby('isin').agg(rows=('d', 'size'), buys=('side', lambda s: int(s.eq('BUY').sum())), first=('d', 'min'), last=('d', 'max'), value_cr=('value', lambda s: round(N(s).sum() / 1e7, 1)),
                                      shown=('shown', 'median'), q=('q', 'median'), said=('said', 'median'), right=('right', 'median')).round(3)
            print(k.assign(co=k.index.map(nm)).sort_values('rows', ascending=False).head(90).to_string())
    q('9 price paid against now: the factor the site applies against the line itself', t9)

    def t10():
        for t, dc in (('insider_trades', 'trade_date_to'), ('deals', 'date')):
            T = read(f'clean/current/{t}.parquet').copy()
            T['d'], T['n'] = D(T[dc].astype(str)), N(T['quantity']) / N(T['pct_of_mcap']) * 100
            T = T[T['isin'].notna() & (N(T['pct_of_mcap']) > .001)].dropna(subset=['d'])
            f = B.steps_all if hasattr(B, 'steps_all') else B.fac
            g = pd.merge_asof(T.sort_values('d'), B.sh.rename(columns={'quarter_end': 'qe'}).sort_values('qe'), left_on='d', right_on='qe', by='isin')
            fd = {i: list(zip(x['date'], x['f'])) for i, x in f.groupby('isin')}
            g['adj'] = [np.prod([v for dd, v in fd.get(i, []) if e < dd <= d] or [1]) if pd.notna(e) else 1 for i, e, d in zip(g['isin'], g['qe'], g['d'])]
            g['r'] = g['n'] / (g['total_shares'] / g['adj'])
            print(t, 'tested', int(g['r'].notna().sum()), 'by basis off 20%:', g[(g['r'] > 1.2) | (g['r'] < .83)].groupby('market_cap_basis').size().to_dict(), 'all', g.groupby('market_cap_basis').size().to_dict())
            y = g[((g['r'] > 1.2) | (g['r'] < .83))]
            k = y.groupby('isin').agg(rows=('d', 'size'), first=('d', 'min'), last=('d', 'max'), basis=('market_cap_basis', 'first'), pct=('pct_of_mcap', 'max'), implied=('n', 'median'), shares=('total_shares', 'median'), adj=('adj', 'median'), qe=('qe', 'max'), r=('r', 'median'))
            print(k.assign(co=k.index.map(nm)).sort_values('rows', ascending=False).head(110).round(3).to_string())
    q('10 share of the company against the shares filed', t10)

    def t11():
        a = B.act[B.act['purpose'].eq('dividend')].copy(); a['dps'] = N(a['dividend_per_share'])
        k = a.groupby(['src', 'isin', 'ex_date'])['dps'].sum().unstack(0).dropna()
        off = k[(k['NSE'] / k['BSE'] - 1).abs() > .01]
        print('dividend days on both lists', len(k), 'differ', len(off)); print(off.reset_index().assign(co=lambda d: d['isin'].map(nm)).to_string())
        Q = B.px.assign(r=B.px['exchange'].ne('NSE')).sort_values(['date', 'r'])[['isin', 'date', 'close', 'open']]
        d = a.dropna(subset=['ex_date', 'dps']).groupby(['isin', 'ex_date'])['dps'].max().reset_index().sort_values('ex_date')
        d['p'] = d['ex_date'] - pd.Timedelta(days=1)
        m = pd.merge_asof(d.sort_values('p'), Q.drop_duplicates(['isin', 'date']).rename(columns={'date': 'p', 'close': 'before'})[['isin', 'p', 'before']], on='p', by='isin', tolerance=pd.Timedelta(days=15))
        m = m.merge(Q.drop_duplicates(['isin', 'date']).rename(columns={'date': 'ex_date'}), on=['isin', 'ex_date'], how='left')
        m['yield'], m['fall'], m['openfall'] = m['dps'] / m['before'], 1 - m['close'] / m['before'], 1 - m['open'] / m['before']
        print('dividends priced', int(m['yield'].notna().sum()), 'over 5%:'); print(m[m['yield'] > .05].assign(co=lambda d: d['isin'].map(nm)).round(3).to_string())
    q('11 dividends', t11)

    def t12():
        a = B.filed(); r = B.act.copy()
        for p in ('bonus', 'split', 'demerger', 'rights'):
            x = r[r['purpose'].eq(p)].dropna(subset=['isin', 'ex_date'])
            n, b = x[x['src'].eq('NSE')], x[x['src'].eq('BSE')]
            m = n.merge(b, on='isin', suffixes=('_n', '_b')); m = m[(m['ex_date_n'] - m['ex_date_b']).abs().dt.days <= 40]
            bad = m['ex_date_n'].ne(m['ex_date_b']) | (m['ratio_n'].fillna('').ne(m['ratio_b'].fillna('')) if p == 'bonus' else (N(m['face_value_to_n']) / N(m['face_value_from_n']) - N(m['face_value_to_b']) / N(m['face_value_from_b'])).abs().gt(.001) if p == 'split' else False)
            print(p, 'NSE', len(n), 'BSE', len(b), 'pairs', len(m), 'disagree', int(bad.sum()))
            print(m[bad][['isin', 'company_n', 'ex_date_n', 'ex_date_b', 'ratio_n', 'ratio_b', 'subject_n', 'subject_b']].to_string())
    q('12 NSE action list against BSE', t12)

    def t13():
        M = read('artifacts/past_prices.parquet').copy(); print(M.head(3).to_string(), M['line'].astype(str).str.len().value_counts().to_dict())
        M['d'] = D(M['date'].astype(str)); L = M['line'].astype(str).str.len().mode()[0]
        H = B.H.assign(line=B.H['isin'].str[:L])
        x = M[M['d'] >= H['date'].min()].merge(H[['line', 'date', 'close', 'isin']], left_on=['line', 'd'], right_on=['line', 'date'], suffixes=('', '_h'))
        x['r'] = x['close'] / x['close_h']
        g = x.groupby('isin')['r'].agg(['min', 'max', 'last', 'size'])
        bad = g[(g['max'] / g['min'] - 1 > .03) | ((g['last'] - 1).abs() > .03)]
        print('points', len(x), 'lines', len(g), 'lines that disagree', len(bad)); print(bad.assign(co=bad.index.map(nm)).round(3).to_string())
    q('13 ten-year month ends against the daily line', t13)
