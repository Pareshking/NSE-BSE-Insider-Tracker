"""MF_SEBI (28 Dec 2026): SEBI's monthly fund figure against the portfolios, with what can be named taken out. Read-only, reads the clean tables.
(1) days SEBI prints with almost nothing (31 July 2026: 84 Cr bought where a day is 13,000) and days near double; (2) shares the exchange
filings say funds were given in placements (qip_allottees), which no exchange trade shows; (3) index funds and ETFs apart, whose units are also
made by handing over shares."""
from __future__ import annotations

import re

import pandas as pd

FUND = re.compile(r'mutual\s*fund|\bm\.?f\.?\b|trustee|\bfund\b|\bscheme\b|\belss\b|\bprudential\b.*fund', re.I)
NOT_MF = re.compile(r'insurance|\blife\b|\baif\b|alternat|offshore|mauritius|icav|developing|mother|\bodi\b|\bplc\b|\bllc\b|\bltd\b.*(?:fund)|singapore|emerging|investment trust|pension|\bnps\b|global|'
                    r'luxembourg|sicav|\bsif\b.*\bcat|master|category|\bpte\b|\binc\b|\bindia equity fund\b|\bcayman|ireland|\bbank\b(?! of india)|society|government|norges|monetary|corporat|\bpms\b|venture|opportunities fund (?:i|v|x)+\b', re.I)


HOUSE = re.compile(r'^(?:the )?(?:360 ?one|aditya birla|abakkus|axis|bajaj finserv|bandhan|bank of india|baroda|canara|capitalmind|dsp|edelweiss|franklin india|groww|hdfc|helios|hsbc|icici pru|invesco india|iti |'
                   r'jio ?blackrock|jm |kotak|lic m|mahindra manulife|mirae asset|motilal oswal|navi |nippon|nj |old bridge|parag parikh|ppfas|pgim india|quant |quantum|samco|sbi |shriram|sundaram|tata |taurus|'
                   r'trust ?mf|trustmf|unifi|union |uti |white ?oak capital|the wealth company|wealth company|zerodha|dynasif|qsif|altiva|magnum|360 one)', re.I)


def run(r2) -> int:
    from clean_writer import read_parquet
    cur = lambda t: read_parquet(r2, f'clean/current/{t}.parquet')   # noqa: E731
    f = cur('market_flows')
    f = f[f['source'].eq('sebi') & f['segment'].eq('equity')].assign(date=lambda x: pd.to_datetime(x['date'])).sort_values('date')
    f['m'], f['turn'] = f['date'].dt.strftime('%Y-%m'), f['buy_cr'] + f['sell_cr']
    f['usual'] = f['turn'].rolling(21, center=True, min_periods=5).median()
    thin, big = f[f['turn'] < .35 * f['usual']], f[f['turn'] > 1.8 * f['usual']]
    print('--- days with under 35% of the usual turnover\n' + thin[['date', 'buy_cr', 'sell_cr', 'net_cr', 'usual']].round(0).to_string(index=False))
    print('--- days over 1.8 times the usual\n' + big[['date', 'buy_cr', 'sell_cr', 'net_cr', 'usual']].round(0).to_string(index=False))
    near = [d for x in thin['date'] for d in f['date'] if abs((d - x).days) <= 4]
    print('--- the days around them\n' + f[f['date'].isin(near)][['date', 'buy_cr', 'sell_cr', 'net_cr', 'usual']].round(0).to_string(index=False))
    q = cur('qip_allottees').merge(cur('qip')[['app_id', 'issue_price']].drop_duplicates('app_id'), on='app_id', how='left')
    q['m'] = pd.to_datetime(q['allotment_date'], errors='coerce').dt.strftime('%Y-%m')
    q['cr'] = pd.to_numeric(q['shares'], errors='coerce') * pd.to_numeric(q['issue_price'], errors='coerce') / 1e7
    cat = q['category'].astype('string').str.lower().str.contains('mutual').fillna(False).astype(bool)
    q['mf'] = cat | (q['category'].isna() & q['allottee'].astype(str).str.contains(HOUSE) & q['allottee'].astype(str).str.contains(FUND))
    print('categories:', q.groupby('category', dropna=False)['mf'].agg(['sum', 'size']).to_string())
    s = cur('mf_stock_month')
    s = s[s['house_kind'].eq('mf')]
    given = q[q['mf']].groupby(['m', 'isin'])['cr'].sum()
    s = s.rename(columns={'month': 'm'})
    net = s.set_index(['m', 'isin'])['filed_net_cr']
    new = s.set_index(['m', 'isin'])['new_issue'].fillna(False).astype(bool)
    g = given.rename('given').to_frame().join(net.rename('net')).join(new.rename('new'))
    names = q.drop_duplicates('isin').set_index('isin')['symbol']
    for m in ('2026-06', '2026-07'):
        if m in g.index.get_level_values(0):
            print(f'--- {m}: placements, given to funds as filed beside the funds\' month change\n' + g.loc[m].assign(sym=lambda x: x.index.map(names)).round(0).to_string())
    c = cur('mf_scheme_changes')
    print('scheme change columns', list(c.columns))
    t = pd.DataFrame({'sebi': f.groupby('m')['net_cr'].sum(), 'thin_days': thin.groupby('m').size(), 'blank_days': f[f['net_cr'].isna()].groupby('m').size(),
                      'ours': s[~s['new_issue'].fillna(False).astype(bool)].groupby('m')['filed_net_cr'].sum(),
                      'given_in_placements': g[~g['new'].fillna(False).astype(bool)].groupby(level=0)['given'].sum()})
    p = next((x for x in ('passive', 'is_passive') if x in c), None)
    if p:
        c = c[c['house_kind'].eq('mf')] if 'house_kind' in c else c
        t['index_funds'] = c[c[p].astype(bool)].groupby('month')['change_cr'].sum()
        e = c[c[p].astype(bool) & c['scheme'].astype(str).str.contains(r'\betf\b|exchange traded|bees', case=False)]
        t['of_them_etfs'] = e.groupby('month')['change_cr'].sum()
    t['left'] = t['ours'] - t['given_in_placements'].fillna(0) - t['sebi']
    print('--- by month, Rs Cr\n' + t.round(0).to_string())
    return 0
