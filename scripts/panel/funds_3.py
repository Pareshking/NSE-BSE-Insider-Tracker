import gc
import re
import warnings
import traceback
import numpy as np
import pandas as pd


def run(read, keys):
    warnings.filterwarnings('ignore')
    pd.set_option('display.max_rows', 300, 'display.width', 230, 'display.max_columns', 60, 'display.max_colwidth', 44)
    C = 'clean/current/'
    s_ = lambda d: d.assign(**{c: d[c].astype(str) for c in ('month', 'amc', 'isin') if c in d})
    H, CH, K, E = (s_(read(C + f'mf_{x}.parquet')) for x in ('holdings', 'changes', 'stock_month', 'entries_exits'))
    months = sorted(H['month'].unique())

    def q(name):
        def d(f):
            print('\n######', name)
            try:
                f()
            except Exception:
                print('ERR', name, traceback.format_exc()[-900:])
        return d

    L, tot_rows, drop_rows = [], [], []
    keep = ['amc', 'month', 'blob_sha256', 'workbook', 'sheet', 'row', 'row_type', 'scheme', 'isin', 'name', 'line_kind', 'section', 'quantity', 'value_lakh', 'pct_aum', 'in_equity_tables']
    cache = next((c.cell_contents for c in (read.__closure__ or []) if isinstance(c.cell_contents, dict)), {})
    for m in months:
        for k in keys(f'archive/mf_lines/month={m}/'):
            d = read(k)
            cache.pop(k, None)
            if d is None or not len(d):
                continue
            d = d[keep]
            L.append(d[d['in_equity_tables'].fillna(False).astype(bool)])
            x = d[~d['in_equity_tables'].fillna(False).astype(bool) & d['isin'].astype(str).str.match(r'^IN[E9]') & d['line_kind'].eq('equity')]
            drop_rows.append(x)
            if m in ('2026-06', '2026-09', '2026-11'):
                tot_rows.append(d[d['row_type'].isin(['holding', 'value', 'total', 'heading', 'scheme_title'])])
        gc.collect()
    L = pd.concat(L, ignore_index=True)
    print('equity-table lines read', len(L), 'house-months', L.groupby(['amc', 'month']).ngroups)
    L = L.assign(q=pd.to_numeric(L['quantity'], errors='coerce').fillna(0), v=pd.to_numeric(L['value_lakh'], errors='coerce').fillna(0))
    fut = L['line_kind'].eq('derivative') | L['section'].astype(str).str.contains('futur|deriv', case=False) | (L['amc'].eq('tata') & L['name'].astype(str).str.contains(r'\^')) | L['name'].astype(str).str.contains(r'\d{1,2}[-/ ](?:\d\d|[A-Za-z]{3})[-/ ]\d{2,4}|\bfut', case=False)
    L['fut'] = fut

    @q('1 futures counted as shares, by house and month: long and short, Rs Cr')
    def _():
        f = L[L['fut']]
        f = f.assign(long=f['v'].where(f['q'] > 0, 0) / 100, short=f['v'].where(f['q'] < 0, 0) / 100, nl=(f['q'] > 0), ns=(f['q'] < 0))
        g = f.groupby(['amc', 'month'])[['nl', 'long', 'ns', 'short']].sum()
        print(g['long'].unstack('month').round(0).to_string()); print(g['nl'].unstack('month').to_string()); print(g['short'].unstack('month').round(0).to_string())
        n = L[~L['fut'] & (L['q'] < 0)]
        print('negative lines not marked as futures', len(n), n['amc'].value_counts().to_dict())
        for a in f.loc[f['q'] > 0, 'amc'].unique():
            print(f[f['amc'].eq(a) & (f['q'] > 0)].sort_values('v', ascending=False)[['amc', 'month', 'scheme', 'isin', 'name', 'section', 'q', 'v']].head(6).to_string())

    @q('2 what that does to the change of the month: quant and the rest')
    def _():
        f = L[L['fut'] & (L['q'] > 0)].groupby(['amc', 'month', 'isin'])['q'].sum()
        prev = dict(zip(months[1:], months))
        c = CH[CH['amc'].isin(f.index.get_level_values(0).unique())].copy()
        now = pd.MultiIndex.from_arrays([c['amc'], c['month'], c['isin']])
        was = pd.MultiIndex.from_arrays([c['amc'], c['month'].map(prev), c['isin_before'].fillna(c['isin'])])
        c['fut_now'], c['fut_was'] = f.reindex(now).fillna(0).to_numpy(), f.reindex(was).fillna(0).to_numpy() * c['factor']
        c = c[(c['fut_now'] != 0) | (c['fut_was'] != 0)].merge(K[['month', 'isin', 'house_kind', 'price']], on=['month', 'isin', 'house_kind'], how='left')
        c['true'] = c['active_change'] - c['fut_now'] + c['fut_was']
        c['cr'], c['true_cr'] = c['active_change'] * c['price'] / 1e7, c['true'] * c['price'] / 1e7
        g = c.groupby(['amc', 'month']).agg(rows=('isin', 'size'), told=('cr', 'sum'), true=('true_cr', 'sum'), wrong_sign=('cr', lambda s: int(((s * c.loc[s.index, 'true_cr']) < 0).sum()), ), off=('cr', lambda s: (s - c.loc[s.index, 'true_cr']).abs().sum()))
        print(g.round(0).to_string())
        c['d'] = (c['cr'] - c['true_cr']).abs()
        print(c[c['amc'].eq('quant')].sort_values('d', ascending=False)[['month', 'isin', 'name', 'active_before', 'active_shares', 'fut_was', 'fut_now', 'active_change', 'true', 'cr', 'true_cr', 'kind']].head(45).round(0).to_string())
        print(c[~c['amc'].eq('quant')].sort_values('d', ascending=False)[['amc', 'month', 'isin', 'name', 'active_before', 'active_shares', 'fut_was', 'fut_now', 'active_change', 'true', 'cr', 'true_cr', 'kind']].head(25).round(0).to_string())
        e = E[E['amc'].isin(['quant', 'tata', 'kotak', 'uti']) & E['left_out'].fillna('').eq('')].copy()
        ix = pd.MultiIndex.from_arrays([e['amc'], e['month'], e['isin']])
        iy = pd.MultiIndex.from_arrays([e['amc'], e['month'].map(prev), e['isin']])
        e['fut_now'], e['fut_was'] = f.reindex(ix).fillna(0).to_numpy(), f.reindex(iy).fillna(0).to_numpy()
        e = e[(e['fut_now'] > 0) | (e['fut_was'] > 0)]
        print('rows listed on New and exits that rest on futures', len(e), e.groupby(['amc', 'month', 'side']).size().to_dict())
        print(e.sort_values('value_cr', ascending=False)[['month', 'amc', 'isin', 'name', 'side', 'kind', 'shares_before', 'shares_prev', 'shares_now', 'fut_was', 'fut_now', 'value_cr', 'pct_of_company']].head(70).round(2).to_string())
        k = K[K['house_kind'].eq('mf') & K['month'].isin(['2026-09', '2026-10', '2026-11'])].merge(c[c['house_kind'].eq('mf')].groupby(['month', 'isin']).agg(told=('active_change', 'sum'), true=('true', 'sum'), told_c=('change', 'sum')).reset_index(), on=['month', 'isin'])
        k['all_true'] = k['all_net'] - k['told'] + k['true']
        k['all_true_cr'] = k['all_true'] * k['price'] / 1e7
        flip = k[(k['all_net_cr'] * k['all_true_cr'] < 0)]
        print('stock-months touched', len(k), 'all houses net changes sign', len(flip)); print(flip.assign(z=(flip['all_net_cr'] - flip['all_true_cr']).abs()).sort_values('z', ascending=False)[['month', 'isin', 'name', 'all_net_cr', 'all_true_cr']].head(40).round(1).to_string())
        k['z'] = (k['all_net_cr'] - k['all_true_cr']).abs()
        print(k.sort_values('z', ascending=False)[['month', 'isin', 'name', 'all_net_cr', 'all_true_cr']].head(25).round(1).to_string())
        print('month totals told and without futures'); print(k.groupby('month')[['all_net_cr', 'all_true_cr']].sum().round(0).to_string())

    @q('3 one scheme, one share, two equal lines; two schemes alike')
    def _():
        x = L[~L['fut'] & (L['q'] > 0)]
        d = x[x.duplicated(['amc', 'month', 'scheme', 'isin', 'q'], keep=False)]
        g = d.groupby(['amc', 'isin', 'q']).agg(name=('name', lambda s: ' | '.join(sorted(set(map(str, s))))[:90]), n=('q', 'size'), blobs=('blob_sha256', 'nunique'), first=('month', 'min'), last=('month', 'max'), v=('v', 'max'), vmin=('v', 'min')).reset_index()
        print('same quantity twice', len(d), 'cases', len(g)); print(g.sort_values('v', ascending=False).head(60).to_string())
        t = x[x['isin'].isin(['INE418H01029', 'INE1YPB01014']) & x['amc'].eq('tata')]
        print(t[['month', 'scheme', 'isin', 'name', 'section', 'q', 'v']].to_string())
        s = x.groupby(['amc', 'month', 'scheme']).agg(n=('isin', 'nunique'), h=('q', lambda z: hash(tuple(sorted(z)))), v=('v', 'sum'), blobs=('blob_sha256', 'nunique')).reset_index()
        s = s[s['n'] >= 5]
        z = s[s.duplicated(['amc', 'month', 'h'], keep=False)]
        print('two schemes of one house holding the very same shares', len(z)); print(z.sort_values(['amc', 'month', 'h'])[['amc', 'month', 'scheme', 'n', 'v']].head(40).to_string())
        z = s[s['blobs'] > 1]
        print('one scheme read from two files in a month', len(z)); print(z.head(30).to_string())

    @q('4 table against the lines')
    def _():
        g = L.groupby(['amc', 'month', 'isin'])['q'].sum()
        h = H.set_index(['amc', 'month', 'isin'])
        j = h[['shares_gross', 'carried']].join(g.rename('lines'), how='outer').fillna(0).reset_index()
        j['d'] = j['shares_gross'] - j['carried'] - j['lines'].clip(lower=0)
        b = j[(j['d'].abs() > 5)]
        print('compared', len(j), 'differ', len(b)); print(b.groupby(['amc', 'month']).size().sort_values(ascending=False).head(40).to_string())
        print(b.assign(z=b['d'].abs() / b[['shares_gross', 'lines']].max(axis=1)).sort_values('z', ascending=False).head(12).to_string())

    @q('5 total the house prints against the lines we read')
    def _():
        T = pd.concat(tot_rows, ignore_index=True)
        T = T.assign(v=pd.to_numeric(T['value_lakh'], errors='coerce'))
        out = []
        for (a, m, b, w, s), g in T.groupby(['amc', 'month', 'blob_sha256', 'workbook', 'sheet'], dropna=False, sort=False):
            g = g.sort_values('row')
            run_, eq, full = 0.0, 0.0, []
            done = False
            for r in g.itertuples():
                if r.row_type in ('holding', 'value') and r.v == r.v and not done:
                    run_ += r.v
                    if r.row_type == 'holding' and str(r.isin).startswith('INE') and r.in_equity_tables:
                        eq += r.v
                elif r.row_type == 'total' and r.v == r.v and eq > 0 and not done:
                    out.append((a, m, s, r.name, eq, run_, r.v))
                    done = True
        o = pd.DataFrame(out, columns=['amc', 'month', 'sheet', 'label', 'equity', 'all_lines', 'total'])
        o['ok'] = ((o['all_lines'] - o['total']).abs() < .001 * o['total'].abs() + 1) | ((o['equity'] - o['total']).abs() < .001 * o['total'].abs() + 1)
        print('sheets with a first total', len(o), 'agree', int(o['ok'].sum()))
        b = o[~o['ok']].assign(gap=lambda d: d['total'] - d['all_lines'])
        print(b.groupby('amc')['gap'].agg(['size', 'sum']).round(0).to_string()); print(b.sort_values('gap', key=abs, ascending=False).head(45).round(1).to_string())

    @q('6 equity lines left out of the tables')
    def _():
        x = pd.concat(drop_rows, ignore_index=True)
        x['v'] = pd.to_numeric(x['value_lakh'], errors='coerce').fillna(0) / 100
        g = x.groupby(['isin']).agg(name=('name', 'first'), first=('month', 'min'), last=('month', 'max'), houses=('amc', 'nunique'), n=('v', 'size'), noqty=('quantity', lambda s: s.isna().sum()), last_cr=('v', 'max')).reset_index()
        print(len(x), len(g)); print(g.sort_values('last_cr', ascending=False).head(50).to_string())

    @q('7 houses the filing names with more than we hold')
    def _():
        for a, i in (('kotak', 'INE0XAD01024'), ('kotak', 'INE506V01022'), ('kotak', 'INE372A01015'), ('kotak', 'INE473A01011'), ('sbi', 'INE040A01034'), ('sbi', 'INE418L01047'), ('hdfc', 'INE01EO01010'), ('hdfc', 'INE635Q01029'), ('bajaj', 'INE634I01029'), ('bajaj', 'INE559R01029'), ('mirae', 'INE079A01024'), ('mirae', 'INE04I401011'), ('sbi', 'INE0LEZ01016'), ('kotak', 'INE299U01018'), ('sbi', 'INE976A01021')):
            print(a, i, H[H['amc'].eq(a) & H['isin'].eq(i)].set_index('month')['shares_gross'].astype(int).to_dict())
        ph = pd.concat([read(C + 'public_holders.parquet'), read(C + 'bse_public_holders.parquet')])
        ph = ph[ph['type'].astype(str).eq('mf')]
        for i, r in (('INE040A01034', 'SBI'), ('INE634I01029', 'BAJAJ'), ('INE079A01024', 'MIRAE'), ('INE04I401011', 'MIRAE'), ('INE0XAD01024', 'KOTAK'), ('INE506V01022', 'KOTAK'), ('INE372A01015', 'KOTAK'), ('INE473A01011', 'KOTAK')):
            z = ph[ph['isin'].eq(i) & ph['holder_name_filed'].astype(str).str.upper().str.contains(r)]
            print(z[['company', 'quarter_end', 'holder_name_filed', 'shares', 'pct_of_company']].to_string(header=False))
        d = pd.concat(drop_rows)
        print(d[d['amc'].eq('kotak') & d['isin'].isin(['INE0XAD01024', 'INE506V01022', 'INE372A01015'])][['month', 'scheme', 'isin', 'section', 'quantity', 'value_lakh']].head(20).to_string())
        kt = L[L['amc'].eq('kotak') & L['isin'].isin(['INE0XAD01024', 'INE506V01022', 'INE372A01015', 'INE473A01011']) & L['month'].isin(['2025-12', '2026-03', '2026-06', '2026-08'])]
        print(kt[['month', 'scheme', 'isin', 'section', 'q', 'v']].to_string())

    @q('8 mergers read as a sale and a purchase')
    def _():
        for old, new in (('INE999B01013', 'INE079A01024'), ('INE675C01017', 'INE591G01025'), ('INE015B01018', 'INE0LMW01024')):
            z = CH[CH['isin'].isin([old, new])]
            hs = z.loc[z['isin'].eq(old), 'amc'].unique()
            mm = z.loc[z['isin'].eq(old), 'month'].max()
            print(old, new, mm); print(z[z['amc'].isin(hs) & z['month'].eq(mm)][['month', 'amc', 'isin', 'name', 'gross_before', 'shares_gross', 'change', 'kind']].to_string())
            print(K[K['isin'].isin([old, new]) & K['month'].eq(mm)][['month', 'isin', 'all_net', 'all_net_cr', 'price']].to_string())
        z = H[H['name'].astype(str).str.contains('infibeam|avenues', case=False)].groupby(['isin', 'name'])['month'].agg(['min', 'max', 'size'])
        print(z.to_string())

    @q('9 company share count against market cap over price')
    def _():
        S = read(C + 'securities.parquet')
        p = read('artifacts/price_history.parquet').sort_values('date').drop_duplicates('isin', keep='last').set_index('isin')['close']
        k = K[K['month'].eq('2026-11') & K['house_kind'].eq('mf')].merge(S[['isin', 'market_cap', 'display_name']], on='isin', how='left')
        k['implied'] = pd.to_numeric(k['market_cap'], errors='coerce') / k['isin'].map(p)
        sc = (k['implied'] / k['total_shares']).median()
        k['r'] = k['implied'] / k['total_shares'] / sc
        print('scale', sc, 'compared', k['r'].notna().sum()); b = k[(k['r'] - 1).abs() > .08]
        print(len(b)); print(b.sort_values('active_net_cr', key=abs, ascending=False)[['isin', 'display_name', 'total_shares', 'total_shares_quarter', 'total_shares_factor', 'implied', 'r', 'all_net']].head(60).round(3).to_string())
        print(K[K['total_shares'].isna()].groupby(['month', 'house_kind']).size().to_dict())
        nn = H['name'].isna()
        print('no name', nn.sum(), H.loc[nn, 'amc'].value_counts().to_dict(), 'entries without a name', E['name'].isna().sum())

    @q('10 schemes seen at one end only')
    def _():
        M = s_(read(C + 'mf_scheme_month.parquet'))
        z = M[M['scheme_seen'].ne('both') & (M['net_cr'].abs() > 150)]
        print(z.sort_values('net_cr', key=abs, ascending=False)[['month', 'amc', 'scheme', 'passive', 'scheme_seen', 'net_cr', 'holdings']].head(45).round(0).to_string())
