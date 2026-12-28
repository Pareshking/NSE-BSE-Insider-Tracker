import re
import warnings
import traceback
import numpy as np
import pandas as pd

HOUSE = {'absl': r'ADITYA BIRLA SUN', 'axis': r'^AXIS ', 'bajaj': r'^BAJAJ FINSERV', 'bandhan': r'^BANDHAN', 'boi': r'^BANK OF INDIA (?!$)', 'canara': r'^CANARA ROBECO',
         'dsp': r'^DSP', 'edelweiss': r'^EDELWEISS', 'franklin': r'^FRANKLIN|^TEMPLETON INDIA', 'groww': r'^GROWW', 'hdfc': r'^HDFC (?!LIFE)', 'helios': r'^HELIOS',
         'hsbc': r'^HSBC', 'icici': r'^ICICI (?!LOM)', 'invesco': r'^INVESCO INDIA', 'iti': r'^ITI ', 'jmf': r'^JM FINANCIAL', 'kotak': r'^KOTAK', 'lic': r'^LIC MF|^LIC MUTUAL',
         'mahindra': r'^MAHINDRA MANULIFE', 'mirae': r'^MIRAE', 'motilal': r'^MOTILAL', 'nippon': r'^NIPPON|^CPSE EXCHANGE', 'nj': r'^NJ ', 'oldbridge': r'^OLD BRIDGE',
         'one360': r'^360 ONE', 'pgim': r'^PGIM', 'ppfas': r'^PARAG PARIKH|^PPFAS', 'quant': r'^QUANT (?!UM)', 'quantum': r'^QUANTUM', 'samco': r'^SAMCO', 'sbi': r'^SBI ',
         'sundaram': r'^SUNDARAM', 'tata': r'^TATA ', 'taurus': r'^TAURUS', 'trust': r'^TRUSTMF|^TRUST MF', 'unifi': r'^UNIFI', 'uti': r'^UTI ', 'whiteoak': r'^WHITEOAK', 'abakkus': r'^ABAKKUS'}


def run(read, keys):
    warnings.filterwarnings('ignore')
    pd.set_option('display.max_rows', 400, 'display.width', 250, 'display.max_columns', 60, 'display.max_colwidth', 34)
    C = 'clean/current/'
    s_ = lambda d: d.assign(**{c: d[c].astype(str) for c in ('month', 'amc', 'isin') if c in d})
    H, CH, K, E = (s_(read(C + f'mf_{x}.parquet')) for x in ('holdings', 'changes', 'stock_month', 'entries_exits'))
    months = sorted(H['month'].unique())
    A = pd.concat([read(C + 'actions.parquet'), read(C + 'bse_actions.parquet')])

    def q(name):
        def d(f):
            print('\n######', name)
            try:
                f()
            except Exception:
                print('ERR', name, traceback.format_exc()[-900:])
        return d

    def lines(m, a):
        parts = [read(k) for k in keys(f'archive/mf_lines/month={m}/{a}.parquet')]
        return pd.concat([p for p in parts if p is not None]) if parts else pd.DataFrame()

    cc = ['amc', 'month', 'isin', 'isin_before', 'shares', 'shares_gross', 'shares_before', 'gross_before', 'factor', 'change', 'kind', 'value_lakh']

    @q('A MCX by house')
    def _():
        x = CH[CH['isin'].str.startswith('INE745G01') & (CH['isin'].eq('INE745G01035') & CH['month'].isin(['2026-01', '2026-02']) | (CH['isin'].eq('INE745G01043') & CH['month'].eq('2025-12')))]
        print(x[cc].to_string())
        for a in x['amc'].unique():
            print(H[H['isin'].str.startswith('INE745G01') & H['amc'].eq(a)][['amc', 'month', 'isin', 'shares_gross', 'value_lakh', 'schemes']].to_string())
            print(CH[CH['isin'].str.startswith('INE745G01') & CH['amc'].eq(a)][cc].to_string())

    @q('B demerged shares that did not trade yet')
    def _():
        print(A[A['isin'].isin(['INE205A01025', 'INE030A01027', 'INE545A01024', 'INE640A01023', 'INE256C01024', 'INE246F01010']) & A['purpose'].astype(str).str.lower().str.contains('demerg|scheme|arrang|spin')][['isin', 'company', 'purpose', 'subject', 'ex_date', 'record_date']].to_string())
        v = H[H['isin'].eq('INE205A01025')].pivot_table(index='amc', columns='month', values='shares_gross')[['2026-03', '2026-04', '2026-05']]
        n = H[H['isin'].eq('INE1CDF01017')].pivot_table(index='amc', columns='month', values='shares_gross')
        c = CH[CH['isin'].eq('INE1CDF01017') & CH['month'].eq('2026-04')].set_index('amc')[['shares_gross', 'gross_before', 'change', 'kind']]
        print(v.join(n, rsuffix='_new', how='outer').join(c).to_string())
        for i in ('INE1CDF01017', 'INE704J01044', 'INE694L01019', 'INE1CLE01013', 'INE0Y9J01020', 'INE2KCE01013', 'INE775B01025', 'INE2J8701016', 'INE2WKE01011', 'INE1TUG01013', 'INE1YPB01014'):
            print(K[K['isin'].eq(i)][['month', 'house_kind', 'isin', 'name', 'all_houses_adding', 'all_houses_cutting', 'all_houses_new', 'all_houses_exit', 'all_net', 'price', 'all_net_cr', 'filed_net_cr', 'active_net_cr', 'new_issue', 'total_shares']].to_string(header=i == 'INE1CDF01017'))
        print(E[E['isin'].isin(['INE0Y9J01020', 'INE1CDF01017', 'INE1TUG01013', 'INE2WKE01011', 'INE704J01044', 'INE694L01019', 'INE1CLE01013', 'INE2J8701016'])][['month', 'amc', 'isin', 'side', 'kind', 'left_out', 'shares_before', 'shares_prev', 'shares_now', 'value_cr', 'listed_new']].to_string())
        g = H[H['isin'].isin(['INE545A01024', 'INE0Y9J01020'])].pivot_table(index='amc', columns=['isin', 'month'], values='shares_gross')
        print(g.loc[:, [c for c in g.columns if c[1] >= '2026-08']].to_string())

    @q('C first and last traded; shares gone by merger')
    def _():
        P = []
        for m in months:
            for e in ('nse', 'bse'):
                p = read(f'prices/daily/{e}/{m}.parquet')
                p = p[p['isin'].notna() & p['volume'].gt(0)]
                P.append(p.groupby('isin')['date'].agg(['min', 'max']).reset_index())
        T = pd.concat(P).groupby('isin').agg(first=('min', 'min'), last=('max', 'max'))
        z = CH[(CH['gross_before'] > 1)].groupby(['month', 'isin']).agg(name=('name', 'first'), had=('gross_before', 'sum'), now=('shares_gross', 'sum'), houses=('amc', 'nunique'), hs=('amc', lambda s: ','.join(sorted(s))[:60])).reset_index()
        z = z[z['now'] < .05 * z['had']].merge(T.reset_index(), on='isin', how='left')
        z['end'] = pd.to_datetime(z['month']) + pd.offsets.MonthEnd(0)
        gone = z[(pd.to_datetime(z['last']) <= z['end'] + pd.Timedelta(days=5)) & (pd.to_datetime(z['last']) < pd.Timestamp('2026-12-10'))]
        print('shares all houses left in the month they stopped trading', len(gone)); print(gone.to_string())
        print(E[E['isin'].isin(gone['isin']) & E['side'].eq('out')][['month', 'amc', 'isin', 'name', 'kind', 'left_out', 'shares_prev', 'value_cr']].to_string())
        # a move in a share before it first traded: no trade possible
        c = CH.merge(T.reset_index(), on='isin', how='left')
        c['end'] = pd.to_datetime(c['month']) + pd.offsets.MonthEnd(0)
        c['d'] = c['shares_gross'] - c['gross_before']
        u = c[(c['first'].isna() | (pd.to_datetime(c['first']) > c['end'])) & (c['d'].abs() > 5)]
        u = u.merge(K[['month', 'isin', 'house_kind', 'price']], on=['month', 'isin', 'house_kind'], how='left')
        g = u.assign(cr=u['d'] * u['price'] / 1e7).groupby(['month', 'isin']).agg(name=('name', 'first'), first=('first', 'first'), up=('cr', lambda s: s.clip(lower=0).sum()), dn=('cr', lambda s: s.clip(upper=0).sum()), n_up=('d', lambda s: (s > 0).sum()), n_dn=('d', lambda s: (s < 0).sum())).reset_index()
        print('moves in shares before their first trade', len(u), 'share-months', len(g)); print(g[(g['dn'] < -.5) | (g['up'] > 100)].round(1).to_string())

    @q('D peak under the month before, and other identities on the entries page')
    def _():
        e = E[E['left_out'].fillna('').eq('')]
        o = e[e['side'].eq('out')]
        b = o[o['shares_prev'] > o['shares_before'] * 1.001]
        print('exit rows', len(o), 'peak below the month before', len(b), b['amc'].value_counts().to_dict(), b['month'].value_counts().to_dict())
        print(b.sort_values('value_cr', ascending=False)[['month', 'amc', 'isin', 'name', 'kind', 'shares_before', 'shares_prev', 'shares_now', 'peak_month', 'cut_pct', 'value_cr', 'pct_of_company']].head(25).round(2).to_string())
        h = H[H['isin'].isin(['INE522F01014', 'INE860A01027', 'INE002A01018', 'INE090A01021']) & H['amc'].eq('quant')]
        print(h.pivot_table(index=['isin'], columns='month', values=['shares', 'shares_gross', 'hedged']).T.to_string())

    @q('E quant and kotak lines whose price is not the close')
    def _():
        for a, m, i in (('quant', '2026-05', 'INE002A01018'), ('quant', '2026-06', 'INE002A01018'), ('quant', '2026-08', 'INE002A01018'), ('quant', '2026-09', 'INE002A01018'), ('quant', '2026-10', 'INE002A01018'), ('quant', '2026-08', 'INE669C01036'), ('quant', '2026-07', 'INE669C01036')):
            l = lines(m, a)
            x = l[l['isin'].eq(i) | l['name'].astype(str).str.contains('Reliance Ind' if i == 'INE002A01018' else 'Tech Mah', case=False)]
            print(a, m, i); print(x[['scheme', 'isin', 'name', 'section', 'line_kind', 'quantity', 'value_lakh', 'pct_aum', 'in_equity_tables']].to_string())
        for a in ('quant', 'kotak', 'uti', 'tata'):
            l = lines('2026-11', a)
            f = l[l['in_equity_tables'].astype(bool)]
            print(a, 'equity-table lines', len(f), 'negative', (f['quantity'] < 0).sum(), 'by section'); print(f.groupby(['section', 'line_kind'], dropna=False)['value_lakh'].agg(['size', 'sum']).round(0).to_string())
            t = f[f['quantity'] != 0].assign(p=lambda d: d['value_lakh'] * 1e5 / d['quantity'])
            md = t.groupby('isin')['p'].transform('median')
            t = t[(t['p'] / md - 1).abs() > .01]
            print('lines off the house median by 1%', len(t)); print(t[['scheme', 'isin', 'name', 'section', 'quantity', 'value_lakh', 'p']].head(14).to_string())

    @q('F named holders against our houses')
    def _():
        a = pd.concat([read(C + 'public_holders.parquet'), read(C + 'bse_public_holders.parquet')])
        a = a[a['type'].astype(str).eq('mf')]
        a = a.assign(month=pd.to_datetime(a['quarter_end'], errors='coerce').dt.strftime('%Y-%m'), nm=a['holder_name_filed'].astype(str).str.upper().str.replace(r'[^A-Z0-9 ]', ' ', regex=True).str.replace(r'\s+', ' ', regex=True).str.strip())
        a = a[a['month'].isin(months)]
        a['amc'] = None
        for k, r in HOUSE.items():
            a.loc[a['amc'].isna() & a['nm'].str.contains(r), 'amc'] = k
        print('mf holder rows', len(a), 'matched', a['amc'].notna().sum()); print(a.loc[a['amc'].isna(), 'nm'].str.split().str[:3].str.join(' ').value_counts().head(40).to_string())
        a = a.sort_values('submission_date')
        a['one'] = a['event_id']
        last = a.drop_duplicates(['isin', 'month'], keep='last')[['isin', 'month', 'event_id']]
        a = a.merge(last, on=['isin', 'month', 'event_id'])
        f = a.dropna(subset=['amc']).groupby(['isin', 'month', 'amc']).agg(company=('company', 'first'), filed=('shares', 'sum'), pct=('pct_of_company', 'sum'), n=('nm', 'size'), nm=('nm', lambda s: s.iloc[0][:40])).reset_index()
        h = H.assign(line=H['isin'].str[:9]).groupby(['line', 'month', 'amc']).agg(ours=('shares_gross', 'sum'), hedged=('hedged', 'sum'), first_isin=('isin', 'first')).reset_index()
        have = set(zip(H['amc'], H['month']))
        x = f.assign(line=f['isin'].str[:9]).merge(h, on=['line', 'month', 'amc'], how='left')
        x = x[[z in have for z in zip(x['amc'], x['month'])]]
        x['r'] = x['ours'].fillna(0) / x['filed']
        print('house-company-quarters', len(x)); print(x['r'].describe(percentiles=[.01, .05, .1, .25, .5, .75, .95]).round(3).to_string())
        print('within 1%', (x['r'].sub(1).abs() < .01).sum(), ' ours lower by 5%+', (x['r'] < .95).sum())
        low = x[(x['r'] < .95)].assign(gap=lambda d: d['pct'] * (1 - d['r']))
        print(low.groupby('amc')['gap'].agg(['size', 'sum']).sort_values('size', ascending=False).to_string())
        print(low.sort_values('gap', ascending=False).head(75)[['isin', 'company', 'month', 'amc', 'nm', 'n', 'filed', 'ours', 'pct', 'r', 'gap']].round(3).to_string())
        one = x[x['n'].eq(1) & x['nm'].str.contains('MUTUAL FUND$|TRUSTEE COMPANY') & (x['r'] > 1.05)]
        print('one line for the whole house, ours higher', len(one))
        for i, m in (('INE481G01011', '2026-09'), ('INE562A01011', '2026-09'), ('INE643A01035', '2026-09'), ('INE0XAD01024', '2025-12'), ('INE01EO01010', '2026-09'), ('INE551W01018', '2026-06'), ('INE510W01014', '2026-09'), ('INE0DUT01020', '2026-09'), ('INE418H01029', '2026-03'), ('INE498Q01014', '2026-09')):
            print('--', i, m)
            print(a[a['isin'].eq(i) & a['month'].eq(m)][['company', 'nm', 'amc', 'shares', 'pct_of_company']].to_string())
            print(H[H['isin'].eq(i) & H['month'].eq(m) & H['kind'].eq('mf')].sort_values('shares_gross', ascending=False)[['amc', 'shares_gross', 'hedged']].head(14).T.to_string())

    @q('G passive flag against AMFI')
    def _():
        for m in ('2026-11', '2026-06'):
            sc = pd.concat([read(k) for k in keys(f'archive/mf_schemes/month={m}/')])
            am = read(f'archive/amfi_schemes/month={m}.parquet')
            print(m, am['category'].value_counts().to_dict())
            sc = sc.groupby(['amc', 'scheme_key', 'scheme']).agg(passive=('passive', 'max'), n=('isin', 'nunique'), cr=('value_lakh', lambda s: s.sum() / 100)).reset_index()
            x = sc.merge(am.drop_duplicates(['amc', 'scheme_key'])[['amc', 'scheme_key', 'category', 'scheme']], on=['amc', 'scheme_key'], how='left', suffixes=('', '_amfi'))
            print(x.groupby(['category', 'passive'], dropna=False)['cr'].agg(['size', 'sum']).round(0).to_string())
            sus = x['scheme'].str.contains(r'index|etf|nifty|sensex|bse|exchange traded|momentum|low vol|quality|equal weight|fof|fund of', case=False)
            print(x[~x['passive'].astype(bool) & sus][['amc', 'scheme', 'category', 'n', 'cr']].round(0).to_string())
            print(x[x['passive'].astype(bool) & ~sus][['amc', 'scheme', 'category', 'n', 'cr']].round(0).to_string())
            print(x[x['passive'].astype(bool) & x['category'].isin(['equity', 'hybrid'])][['amc', 'scheme', 'category', 'n', 'cr']].round(0).to_string())

    @q('H exchange closes that the houses did not use')
    def _():
        for i, m in (('INE417T01026', '2026-05'), ('INE379A01028', '2026-11'), ('INE570L01029', '2026-03'), ('INE00H001014', '2026-10'), ('INE674K01013', '2026-11')):
            for e in ('nse', 'bse'):
                p = read(f'prices/daily/{e}/{m}.parquet')
                print(p[p['isin'].eq(i)].sort_values('date').tail(2)[['date', 'exchange', 'symbol', 'series', 'open', 'high', 'low', 'close', 'last', 'volume']].to_string(header=False))
            print(read('artifacts/price_history.parquet').query('isin==@i and date>="2026-01-01"').assign(date=lambda d: d['date'].astype(str)).query('date.str.startswith(@m)').tail(2).to_string(header=False))
