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
    prev = dict(zip(months[1:], months))

    def q(name):
        def d(f):
            print('\n######', name)
            try:
                f()
            except Exception:
                print('ERR', name, traceback.format_exc()[-900:])
        return d

    F = {}

    @q('1 quant: company filings of 30 Sep against our count with and without futures')
    def _():
        P = []
        for m in ('2026-08', '2026-09', '2026-10', '2026-11'):
            l = read(f'archive/mf_lines/month={m}/quant.parquet')
            l = l[l['in_equity_tables'].fillna(False).astype(bool)]
            f = l[l['section'].astype(str).str.contains('Futures')]
            F[m] = f.assign(q=pd.to_numeric(f['quantity'])).query('q>0').groupby('isin')['q'].sum()
            allf = pd.to_numeric(f['value_lakh']).where(pd.to_numeric(f['quantity']) > 0, 0).sum() / 100
            print(m, 'futures lines counted', len(f), 'long', int((pd.to_numeric(f['quantity']) > 0).sum()), 'long Cr', round(allf), 'companies', len(F[m]))
        ph = pd.concat([read(C + 'public_holders.parquet'), read(C + 'bse_public_holders.parquet')])
        ph = ph[ph['type'].astype(str).eq('mf') & ph['holder_name_filed'].astype(str).str.upper().str.startswith('QUANT M')]
        ph = ph.assign(month=pd.to_datetime(ph['quarter_end'], errors='coerce').dt.strftime('%Y-%m'))
        a = ph[ph['month'].eq('2026-09')].groupby('isin').agg(company=('company', 'first'), filed=('shares', 'max'), n=('shares', 'size'), names=('holder_name_filed', 'nunique'), sum_=('shares', 'sum'))
        h = H[H['amc'].eq('quant') & H['month'].eq('2026-09')].set_index('isin')['shares_gross']
        a = a.join(h.rename('ours')).join(F['2026-09'].rename('futures')).dropna(subset=['futures'])
        a['ours_less_futures'] = a['ours'] - a['futures']
        print(a.to_string())
        for i in ('INE467B01029', 'INE019A01038', 'INE860A01027', 'INE848E01016'):
            for m in ('2026-08', '2026-09', '2026-10', '2026-11'):
                l = read(f'archive/mf_lines/month={m}/quant.parquet')
                x = l[l['isin'].eq(i) & l['in_equity_tables'].fillna(False).astype(bool)]
                print(m, i, x.groupby(x['section'].astype(str))['quantity'].agg(['size', 'sum']).T.to_dict())
        t = CH[CH['amc'].eq('quant') & CH['month'].isin(list(F))].merge(K[K['house_kind'].eq('mf')][['month', 'isin', 'price']], on=['month', 'isin'])
        print(t.assign(cr=t['change'] * t['price'] / 1e7).groupby('month')['cr'].sum().round(0).to_dict())
        ix = lambda mm: [F.get(m, pd.Series(dtype=float)).get(i, 0.0) for m, i in zip(mm, t['isin'])]
        t['true'] = t['change'] - np.array(ix(t['month'])) + np.array(ix(t['month'].map(prev)))
        print('without futures', t.assign(cr=t['true'] * t['price'] / 1e7).groupby('month')['cr'].sum().round(0).to_dict())
        V = s_(read(C + 'mf_scheme_moves.parquet'))
        v = V[V['amc'].eq('quant') & V['month'].isin(['2026-09', '2026-10', '2026-11'])]
        print('scheme moves of quant in the three months', len(v))

    @q('2 HEG Graphite: active holding of the parent at 31 Aug against the new share')
    def _():
        a = H[H['isin'].isin(['INE545A01024', 'INE0Y9J01020']) & H['month'].isin(['2026-08', '2026-09', '2026-11'])]
        print(a.pivot_table(index='amc', columns=['isin', 'month'], values='active_gross').to_string())
        c = CH[CH['isin'].eq('INE0Y9J01020') & CH['month'].eq('2026-09')]
        print(c[['amc', 'shares_gross', 'gross_before', 'change', 'kind']].to_string())
        for m in ('2026-08', '2026-09', '2026-10', '2026-11'):
            for k in keys(f'archive/mf_schemes/month={m}/hdfc.parquet') + keys(f'archive/mf_schemes/month={m}/sbi.parquet') + keys(f'archive/mf_schemes/month={m}/bandhan.parquet'):
                x = read(k)
                x = x[x['isin'].isin(['INE545A01024', 'INE0Y9J01020'])]
                print(m, x[['amc', 'scheme_key', 'isin', 'shares', 'passive']].to_string(header=False))

    @q('3 one house with the old and the new code in a month')
    def _():
        c = CH[CH['isin_before'].notna()]
        old = set(zip(CH['amc'], CH['month'], CH['isin']))
        b = c[[(a, m, i) in old for a, m, i in zip(c['amc'], c['month'], c['isin_before'])]]
        print('ISIN changes', c.groupby(['month', 'isin']).ngroups, 'house rows', len(c), 'both codes in one house', len(b))
        print(b[['amc', 'month', 'isin', 'isin_before', 'gross_before', 'shares_gross', 'change', 'factor']].to_string())
        for t in ('mf_scheme_changes', 'mf_scheme_moves'):
            x = s_(read(C + t + '.parquet'))
            x = x[x['amc'].eq('edelweiss') & x['month'].eq('2026-01') & x['isin'].str.startswith('INE745G01')]
            print(t, len(x)); print(x.to_string())
        print(K[K['isin'].str.startswith('INE745G01') & K['month'].eq('2026-01')][['isin', 'house_kind', 'all_houses_adding', 'all_houses_cutting', 'all_houses_new', 'all_net', 'price', 'all_net_cr', 'active_net_cr']].to_string())
        # nobody else: any house whose row is new under one code and gone under another of the same company
        z = CH.assign(line=CH['isin'].str[:7], d=CH['shares_gross'] - CH['gross_before'])
        g = z.groupby(['amc', 'month', 'line']).agg(n=('isin', 'nunique'), new=('gross_before', lambda s: (s == 0).any()), gone=('shares_gross', lambda s: (s < .05 * z.loc[s.index, 'gross_before']).any()), names=('name', lambda s: ' | '.join(sorted(set(map(str, s))))[:70]), isins=('isin', lambda s: ','.join(sorted(set(s)))))
        g = g[(g['n'] > 1) & g['new'] & g['gone']]
        print('new and gone in one company', len(g)); print(g.reset_index().head(40).to_string())

    @q('4 Tata and Allcargo')
    def _():
        for i in ('INE418H01029', 'INE1YPB01014'):
            print(i, H[H['amc'].eq('tata') & H['isin'].eq(i)].set_index('month')[['shares_gross', 'value_lakh']].T.to_dict())
        print(CH[CH['amc'].eq('tata') & CH['isin'].isin(['INE418H01029', 'INE1YPB01014'])][['month', 'isin', 'gross_before', 'shares_gross', 'change', 'kind']].to_string())
        print(E[E['amc'].eq('tata') & E['isin'].isin(['INE418H01029', 'INE1YPB01014'])][['month', 'isin', 'side', 'kind', 'left_out', 'shares_before', 'shares_prev', 'shares_now', 'value_cr', 'pct_of_company']].to_string())
        for i in ('INE418H01029',):
            print(K[K['isin'].eq(i)][['month', 'all_net', 'price', 'all_net_cr']].to_string())
        for k in keys('archive/mf_schemes/month=2026-03/tata.parquet') + keys('archive/mf_schemes/month=2026-06/tata.parquet'):
            x = read(k); print(k, x[x['isin'].isin(['INE418H01029', 'INE1YPB01014'])].to_string())

    @q('5 left out as joined')
    def _():
        x = E[E['left_out'].eq('joined')]
        print(x[['month', 'amc', 'isin', 'name', 'kind', 'shares_before', 'shares_prev', 'shares_now', 'value_cr']].to_string())
        for i in x['isin'].unique():
            print(i, K[K['isin'].eq(i) & K['house_kind'].eq('mf')].set_index('month')['price'].round(1).to_dict())

    @q('6 highest holding told against the highest ever filed')
    def _():
        e = E[E['side'].eq('out') & E['left_out'].fillna('').eq('')].copy()
        sp = set(CH.loc[CH['factor'].ne(1) | CH['isin_before'].notna(), 'isin'].str[:7])
        g = H.assign(c=H['isin'].str[:7]).groupby(['amc', 'c', 'month'])['active_gross'].sum().groupby(level=[0, 1]).max()
        e['c'] = e['isin'].str[:7]
        e = e[~e['c'].isin(sp)]
        e['top'] = g.reindex(pd.MultiIndex.from_arrays([e['amc'], e['c']])).to_numpy()
        b = e[(e['shares_before'] > e['top'] * 1.002)]
        print('rows tested', len(e), 'told more than ever filed', len(b), b['name'].value_counts().head(12).to_dict())
        print(b.sort_values('value_cr', ascending=False)[['month', 'amc', 'isin', 'name', 'kind', 'shares_before', 'top', 'shares_prev', 'shares_now', 'cut_pct', 'peak_month', 'value_cr']].head(45).to_string())

    @q('7 SBI and HDFC Bank')
    def _():
        for x, i in (('hdfcbank', 'INE040A01034'), ('icicibank', 'INE090A01021'), ('ril', 'INE002A01018'), ('infy', 'INE009A01021'), ('lt', 'INE018A01030')):
            sh = read(C + 'shareholding.parquet')
            f = sh[sh['isin'].eq(i)].assign(m=lambda d: pd.to_datetime(d['quarter_end']).dt.strftime('%Y-%m')).drop_duplicates('m', keep='last').set_index('m')['mf_shares']
            o = H[H['isin'].eq(i) & H['kind'].eq('mf')].groupby('month')['shares_gross'].sum()
            print(x, {m: (int(f[m]), int(o.get(m, 0)), round(o.get(m, 0) / f[m], 3)) for m in f.index if m in months})
        ph = read(C + 'public_holders.parquet')
        z = ph[ph['isin'].eq('INE040A01034') & pd.to_datetime(ph['quarter_end']).eq('2026-09-30') & ph['type'].astype(str).isin(['mf', 'pension', 'insurance'])]
        print(z[['type', 'holder_name_filed', 'shares', 'pct_of_company']].to_string())
        print(H[H['isin'].eq('INE040A01034') & H['month'].eq('2026-09')].sort_values('shares_gross', ascending=False)[['amc', 'shares_gross', 'hedged']].head(16).to_string())
        s = read('archive/mf_schemes/month=2026-09/sbi.parquet')
        print(s[s['isin'].eq('INE040A01034')].sort_values('shares', ascending=False)[['scheme', 'shares']].head(10).to_string())

    @q('8 merger rows on the page: Cello, and mergers as first buys')
    def _():
        print(E[E['isin'].isin(['INE015B01018', 'INE0LMW01024', 'INE591G01025']) & E['month'].eq('2026-06')][['month', 'amc', 'isin', 'side', 'kind', 'left_out', 'shares_prev', 'shares_now', 'value_cr']].to_string())
        print(E.groupby('left_out', dropna=False).size().to_dict(), E[E['left_out'].eq('given')][['month', 'amc', 'isin', 'name', 'shares_now', 'value_cr']].to_string())

    @q('9 month totals against SEBI with the phantom rows')
    def _():
        k = K[K['house_kind'].eq('mf')].groupby('month')[['all_net_cr', 'filed_net_cr', 'active_net_cr']].sum().round(0)
        print(k.to_string())
