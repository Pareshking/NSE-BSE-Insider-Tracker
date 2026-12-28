import re
import traceback
import numpy as np
import pandas as pd


def run(read, keys):
    pd.set_option('display.max_rows', 400, 'display.width', 260, 'display.max_columns', 60)
    C = 'clean/current/'
    H = read(C + 'mf_holdings.parquet')
    CH = read(C + 'mf_changes.parquet')
    K = read(C + 'mf_stock_month.parquet')
    E = read(C + 'mf_entries_exits.parquet')
    S = read(C + 'securities.parquet')
    months = sorted(H['month'].astype(str).unique())
    H = H.assign(month=H['month'].astype(str), amc=H['amc'].astype(str), isin=H['isin'].astype(str))
    CH = CH.assign(month=CH['month'].astype(str), amc=CH['amc'].astype(str), isin=CH['isin'].astype(str))
    PX, VOL = {}, {}

    def q(name):
        def d(f):
            print('\n######', name)
            try:
                f()
            except Exception:
                traceback.print_exc(limit=3)
                print('ERR', name, traceback.format_exc()[-600:])
        return d

    @q('0 basics')
    def _():
        print(months)
        print(H.groupby(['kind', 'amc'], observed=True)['month'].nunique().to_string())
        for p in ('archive/amfi_schemes/month=2026-11.parquet', 'artifacts/price_history.parquet', 'prices/daily/nse/2026-11.parquet'):
            x = read(p)
            print(p, x.shape, list(x.columns)[:40])
            print(x.iloc[:3, :12].to_string())
        for p in ('archive/mf_lines/month=2026-11/', 'archive/mf_schemes/month=2026-11/', 'reference/market_cap/2026-11-30', 'archive/mf_hedges/month=2026-11/'):
            k = keys(p)
            print(p, len(k), k[:3])
            x = read(k[0]) if k and k[0].endswith('.parquet') else None
            if x is not None:
                print(x.shape, list(x.columns))

    @q('prices')
    def _():
        for m in months:
            parts = []
            for e in ('nse', 'bse'):
                p = read(f'prices/daily/{e}/{m}.parquet')
                if p is not None and len(p):
                    parts.append(p[['date', 'exchange', 'isin', 'close', 'volume', 'value']])
            p = pd.concat(parts)
            p = p[p['isin'].notna() & p['volume'].gt(0)]
            VOL[m] = p.groupby('isin')['volume'].sum()
            l = p.sort_values(['date', 'volume']).drop_duplicates('isin', keep='last').set_index('isin')
            PX[m] = l[['close', 'date']]
            PX[m]['last_day'] = p['date'].max()
        print({m: (len(PX[m]), str(PX[m]['last_day'].iloc[0])[:10]) for m in months})

    px = {}

    @q('1 price per line against the exchange close')
    def _():
        a = pd.concat([v.assign(month=m).reset_index() for m, v in PX.items()])
        h = H.merge(a, on=['month', 'isin'], how='left')
        h['p'] = h['value_lakh'] * 1e5 / h['shares_gross'].where(h['shares_gross'].gt(0))
        h['r'] = h['p'] / h['close']
        px['h'] = h
        ok = h['r'].notna()
        print('lines', len(h), 'with both', ok.sum(), 'no close', h['close'].isna().sum(), 'no value or shares', h['p'].isna().sum())
        d = (h['r'] - 1).abs()
        for t in (.005, .01, .02, .05, .1, .5):
            print('off by more than', t, int((d > t).sum()))
        g = h[ok].assign(b=(d > .02), w=d).groupby(['amc', 'month'], observed=True).agg(n=('b', 'size'), off=('b', 'sum'), med=('r', 'median'), v=('value_lakh', 'sum'))
        print('house-months with 5% of lines off by 2%+ (n>=5) or median off'); print(g[(g['off'] / g['n'] > .05) | ((g['med'] - 1).abs() > .003)].to_string())
        fresh = h['date'].eq(h['last_day'])
        x = h[ok & fresh & (d > .02) & (h['shares_gross'] > 1)]
        print('off 2%+ with a trade on the last day', len(x))
        n = x.groupby(['month', 'isin']).agg(name=('name', 'first'), houses=('amc', 'nunique'), med=('r', 'median'), lo=('r', 'min'), hi=('r', 'max'), cr=('value_lakh', lambda s: s.sum() / 100)).reset_index()
        print(n.sort_values('cr', ascending=False).head(60).round(3).to_string())
        x = h[ok & ~fresh & (d > .05)]
        print('not traded that last day, off 5%+', len(x)); print(x.sort_values('value_lakh', ascending=False)[['month', 'amc', 'isin', 'name', 'shares_gross', 'value_lakh', 'p', 'close', 'date']].head(25).to_string())
        x = h[h['close'].isna()]
        n = x.groupby(['isin']).agg(name=('name', 'first'), months=('month', lambda s: ','.join(sorted(set(s)))[:60]), houses=('amc', 'nunique'), cr=('value_lakh', lambda s: s.sum() / 100)).sort_values('cr', ascending=False)
        print('no close at all that month', len(n)); print(n.head(50).round(1).to_string())
        x = h[h['shares_gross'].gt(0) & ~h['value_lakh'].gt(0)]
        print('shares without value', len(x)); print(x.groupby(['isin', 'name'])['shares_gross'].agg(['size', 'sum']).sort_values('sum', ascending=False).head(20).to_string())

    @q('2 the same share priced differently by two houses')
    def _():
        h = px['h']
        h = h[h['p'].gt(0) & h['shares_gross'].gt(50)]
        md = h.groupby(['month', 'isin'])['p'].transform('median')
        n = h.groupby(['month', 'isin'])['p'].transform('size')
        x = h.assign(md=md, off=h['p'] / md - 1)[(n >= 2)]
        print('rows compared', len(x), 'off 1%+', (x['off'].abs() > .01).sum())
        y = x[x['off'].abs() > .03]
        print(y.sort_values('value_lakh', ascending=False)[['month', 'amc', 'isin', 'name', 'shares_gross', 'value_lakh', 'p', 'md', 'close', 'off']].head(60).round(3).to_string())

    @q('3 stale or part file: share of holdings unchanged; whole-house swing')
    def _():
        c = CH[(CH['shares_gross'] > 0) & (CH['gross_before'] > 0)]
        g = c.assign(same=(c['shares_gross'] - c['gross_before']).abs().lt(1)).groupby(['amc', 'month'])['same'].agg(['size', 'mean'])
        print(g[(g['mean'] > .9) & (g['size'] > 10)].to_string())
        v = H.groupby(['amc', 'month'])['value_lakh'].sum().div(100).unstack('month')
        print((v.pct_change(axis=1).abs() > .25).sum().to_dict()); print(v.round(0).to_string())

    sh = {}

    @q('4 our houses against the mutual fund line, every quarter')
    def _():
        a = pd.concat([read(C + 'shareholding.parquet').assign(src='nse'), read(C + 'bse_shareholding.parquet').assign(src='bse')])
        a['month'] = pd.to_datetime(a['quarter_end'], errors='coerce').dt.strftime('%Y-%m')
        a = a[a['month'].isin(months) & a['isin'].notna()]
        a = a.sort_values(['src', 'submission_date']).drop_duplicates(['isin', 'month', 'src'], keep='last')
        sh['a'] = a
        n = a[a['src'].eq('nse')].merge(a[a['src'].eq('bse')], on=['isin', 'month'], suffixes=('', '_b'))
        z = n[(n['mf_shares'] - n['mf_shares_b']).abs() > 1]
        print('filed on both', len(n), 'mf line differs', len(z)); print(z[['isin', 'company', 'month', 'mf_shares', 'mf_shares_b', 'total_shares']].head(10).to_string())
        a = a.sort_values('src', ascending=False).drop_duplicates(['isin', 'month'])
        m = H[H['kind'].eq('mf')].groupby(['isin', 'month']).agg(name=('name', 'first'), ours=('shares_gross', 'sum'), houses=('amc', 'nunique'), v=('value_lakh', 'sum')).reset_index()
        x = m.merge(a[['isin', 'month', 'company', 'mf_shares', 'total_shares', 'src', 'submission_date']], on=['isin', 'month'], how='outer')
        x = x[x['month'].isin(set(a['month']))]
        x['r'] = x['ours'] / x['mf_shares']
        x['gap_pct'] = 100 * (x['ours'].fillna(0) - x['mf_shares'].fillna(0)) / x['total_shares']
        sh['x'] = x
        y = x[x['r'].notna() & x['mf_shares'].gt(0)]
        print('company-quarters compared', len(y)); print(y.groupby('month')['r'].describe(percentiles=[.05, .25, .5, .75, .95]).round(3).to_string())
        o = y[(y['r'] > 1.02) & (y['gap_pct'] > .1)].sort_values('gap_pct', ascending=False)
        print('ours above filed by 2%+ and 0.1% of company', len(o)); print(o[['isin', 'company', 'month', 'ours', 'mf_shares', 'total_shares', 'houses', 'r', 'gap_pct', 'src']].head(70).round(3).to_string())
        u = y[(y['r'] < .9) & (y['gap_pct'] < -1)].sort_values('gap_pct')
        print('ours under filed by 10%+ and 1% of company', len(u)); print(u[['isin', 'company', 'month', 'ours', 'mf_shares', 'total_shares', 'houses', 'r', 'gap_pct', 'src']].head(70).round(3).to_string())
        w = x[x['ours'].gt(0) & x['mf_shares'].fillna(0).eq(0) & x['total_shares'].gt(0) & x['gap_pct'].gt(.1)]
        print('ours held, company files none', len(w)); print(w.sort_values('gap_pct', ascending=False)[['isin', 'company', 'month', 'ours', 'mf_shares', 'total_shares', 'houses', 'gap_pct']].head(30).round(3).to_string())
        w = x[x['ours'].isna() & x['mf_shares'].gt(0) & (x['gap_pct'] < -.5)]
        print('filed, none ours', len(w)); print(w.sort_values('gap_pct')[['isin', 'company', 'month', 'mf_shares', 'total_shares', 'gap_pct']].head(40).round(3).to_string())

    @q('5 filing names of fund holders')
    def _():
        a = pd.concat([read(C + 'public_holders.parquet').assign(src='nse'), read(C + 'bse_public_holders.parquet').assign(src='bse')])
        a = a[a['type'].astype(str).eq('mf')]
        a['month'] = pd.to_datetime(a['quarter_end'], errors='coerce').dt.strftime('%Y-%m')
        a = a[a['month'].isin(months)]
        a['w'] = a['holder_name_filed'].astype(str).str.upper().str.replace(r'[^A-Z0-9 ]', ' ', regex=True).str.split().str[:3].str.join(' ')
        print(len(a)); print(a['w'].value_counts().head(150).to_string())

    @q('6 bought or sold more than the month traded')
    def _():
        v = pd.concat([s.rename('vol').reset_index().assign(month=m) for m, s in VOL.items()])
        c = CH.assign(d=CH['shares_gross'] - CH['gross_before'])
        g = c.groupby(['month', 'isin']).agg(name=('name', 'first'), net=('d', 'sum'), up=('d', lambda s: s.clip(lower=0).sum()), dn=('d', lambda s: s.clip(upper=0).sum()), f=('factor', 'first'), ib=('isin_before', 'first'), houses=('amc', 'nunique')).reset_index().merge(v, on=['month', 'isin'], how='left')
        k = K[['month', 'isin', 'house_kind', 'price', 'new_issue', 'placed_cr', 'total_shares']]
        g = g.merge(k[k['house_kind'].astype(str).eq('mf')].assign(month=lambda d: d['month'].astype(str)).drop(columns='house_kind'), on=['month', 'isin'], how='left')
        g['cr'] = g['net'] * g['price'] / 1e7
        g['of_vol'] = g[['up', 'dn']].abs().max(axis=1) / g['vol']
        x = g[(g['of_vol'].gt(.8) | g['vol'].isna()) & (g[['up', 'dn']].abs().max(axis=1) > 1)]
        print('stock-months', len(g), 'over 80% of volume or no volume', len(x))
        x = x.assign(big=x[['up', 'dn']].abs().max(axis=1) * x['price'].fillna(0) / 1e7)
        print(x.sort_values('big', ascending=False).drop(columns=['big']).head(90).round(2).to_string())
        nop = x[x['price'].isna()]
        print('no price', len(nop)); print(nop.sort_values('dn').head(30).to_string())

    @q('7 many houses moving by one ratio')
    def _():
        c = CH[(CH['shares_gross'] > 100) & (CH['gross_before'] > 100)]
        c = c.assign(r=(c['shares_gross'] / c['gross_before']).round(3))
        c = c[c['r'].ne(1)]
        n = c.groupby(['month', 'isin', 'r']).agg(k=('amc', 'nunique'), name=('name', 'first'), f=('factor', 'first')).reset_index()
        n = n[n['k'] >= 3].sort_values('k', ascending=False)
        print(len(n)); print(n.head(80).to_string())
        c = CH[(CH['factor'] != 1) | CH['isin_before'].notna()]
        g = c.groupby(['month', 'isin']).agg(name=('name', 'first'), f=('factor', 'first'), ib=('isin_before', 'first'), n=('amc', 'nunique'), gb=('gross_before', 'sum'), g=('shares_gross', 'sum'), same=('change', lambda s: (s.abs() < 1).mean())).reset_index()
        g['r'] = g['g'] / g['gb']
        print('actions applied', len(g)); print(g.round(3).to_string())

    @q('8 first buys whose name was held under another code; entries by reason')
    def _():
        print(E.groupby(['month', 'side', 'kind', 'left_out'], observed=True).size().unstack('month').to_string())
        nk = lambda s: s.astype(str).str.lower().str.replace(r'\(.*?\)|\b(limited|ltd|the|india|company|co|corporation|corp|industries)\b|[^a-z0-9]', '', regex=True).str[:12]
        h = H.assign(k=nk(H['name']), co=H['isin'].str[3:7])
        e = E[E['left_out'].fillna('').eq('')].assign(k=lambda d: nk(d['name']), co=lambda d: d['isin'].str[3:7], month=lambda d: d['month'].astype(str))
        i = e[e['side'].eq('in')]
        p = i.merge(h[['amc', 'k', 'co', 'month', 'isin', 'name', 'shares_gross']], on=['amc', 'k'], suffixes=('', '_h'))
        p = p[(p['co'] != p['co_h']) & (p['month_h'] < p['month'])]
        print('first buys', len(i), 'same name held earlier under another code', len(p)); print(p.groupby(['month', 'amc', 'isin', 'name', 'isin_h', 'name_h']).size().head(60).to_string())
        o = e[e['side'].eq('out')]
        p = o.merge(h[['amc', 'k', 'co', 'month', 'isin', 'name', 'shares_gross']], on=['amc', 'k'], suffixes=('', '_h'))
        p = p[(p['co'] != p['co_h']) & (p['month_h'] >= p['month'])]
        print('exits', len(o), 'same name held after under another code', len(p)); print(p.groupby(['month', 'amc', 'isin', 'name', 'isin_h', 'name_h']).size().head(60).to_string())
        c = ['month', 'amc', 'isin', 'name', 'kind', 'shares_before', 'shares_prev', 'shares_now', 'value_cr', 'pct_of_company', 'n_schemes', 'listed_new', 'placed', 'offer', 'new_scheme', 'house_from']
        print(i.sort_values('value_cr', ascending=False)[c].head(60).round(2).to_string())
        print(o.sort_values('value_cr', ascending=False)[c].head(60).round(2).to_string())
