"""Sceptic 2: the quant findings, their first fixes, and follow-ups on filings. Companies and figures only."""
import traceback
import numpy as np
import pandas as pd
from panel.quant_1 import D, N, Base
from insiders_clean.adjust import expected_factors


def show(d, n=40):
    with pd.option_context('display.width', 250, 'display.max_columns', 60, 'display.max_colwidth', 34, 'display.float_format', lambda v: f'{v:,.3f}'):
        print(d.head(n).to_string(index=False) if len(d) else '  (none)')


def run(read, keys):
    B = Base(read, keys); S = B.sec; nm = B.name
    T = read('clean/current/insider_trades.parquet').copy(); DL = read('clean/current/deals.parquet').copy()
    acts = pd.concat([read('clean/current/actions.parquet'), read('clean/current/bse_actions.parquet')], ignore_index=True)
    ld = B.px.sort_values('date'); last = ld.drop_duplicates('isin', keep='last').set_index('isin'); bl = ld[ld['exchange'].astype(str).str.upper().eq('BSE')].drop_duplicates('isin', keep='last').set_index('isin')
    sh = B.sh

    def q(name, f):
        print('\n=====', name)
        try: f()
        except Exception: print('ERR', traceback.format_exc()[-700:])
    P = T[T['is_primary'].astype(bool)].copy(); sc = {i: k + 1 for k, i in enumerate(sorted(set(P['person_id'].astype(str))))}
    P['who'] = P['person_id'].astype(str).map(sc); P['b'] = D(P['trade_date_to']); P['pub'] = D(P['broadcast_date'])
    for a, b in (('q', 'quantity'), ('v', 'value'), ('hb', 'holding_before'), ('ha', 'holding_after'), ('px', 'price')): P[a] = N(P[b])

    def cases():
        for col, s, a, b in (('nse_symbol', 'MONOLITH', '2025-12-10', '2025-12-31'), ('nse_symbol', 'HTEL', '2026-09-20', '2026-10-10'), ('bse_code', '544214', '2026-07-15', '2026-08-15'), ('nse_symbol', 'BAJAJELEC', '2026-05-28', '2026-06-08'), ('nse_symbol', 'MFSL', '2025-11-15', '2025-11-30'), ('nse_symbol', 'LALPATHLAB', '2026-05-01', '2026-06-20')):
            z = P[P[col].astype(str).eq(s) & P['b'].between(a, b)]; print('--', s); show(z.sort_values(['who', 'b', 'pub', 'hb'])[['b', 'pub', 'exchange', 'app_id', 'who', 'side', 'kind', 'q', 'px', 'hb', 'ha']], 24)
    q('cases', cases)

    # steps as the new code works them out
    e = expected_factors(acts); e = e[e['split_bonus'].astype(bool) & (e['expected'] > 0)]
    st = pd.DataFrame({'line': e['isin'].astype(str).str[:9], 'ex': D(e['ex_date']), 'times': (1 / e['expected']).round(6)}).drop_duplicates().reset_index(drop=True)
    sh9 = sh.assign(line=sh['isin'].str[:9]).sort_values('quarter_end').drop_duplicates(['line', 'quarter_end'], keep='last'); isl = {i[:9]: nm.get(i) for i in sh['isin']}

    def steps():
        print('steps', len(st), 'two steps on one line within 10 days', int(st.sort_values(['line', 'ex']).groupby('line')['ex'].diff().dt.days.le(10).sum())); z = st.sort_values(['line', 'ex']); z['g'] = z.groupby('line')['ex'].diff().dt.days
        show(z[z['line'].isin(z.loc[z['g'].le(10), 'line'])].assign(n=lambda d: d['line'].map(isl)), 20)
        out = []
        for r in st.itertuples():
            g = sh9[sh9['line'] == r.line]; b, a = g[g['quarter_end'] < r.ex], g[g['quarter_end'] >= r.ex]
            if b.empty: continue
            x = b.iloc[-1]; o = {'n': isl.get(r.line), 'ex': r.ex, 'times': r.times, 'qe': x['quarter_end'], 'before': x['total_shares']}
            if len(b) > 1: o['prev'] = b.iloc[-2]['total_shares']
            if len(a): o['after'] = a.iloc[0]['total_shares']; o['qa'] = a.iloc[0]['quarter_end']
            o['grown'] = o['before'] * r.times; out.append(o)
        O = pd.DataFrame(out); O['r'] = O['grown'] / O['after']; k = O['after'].notna()
        print('tested', int(k.sum()), 'grown count within 5% of the next filing', int(((O['r'] - 1).abs() < .05).sum()))
        print('the filing before the ex-date already counted the new shares, or the step is not of the share count'); show(O[k & ((O['r'] - 1).abs() >= .05)].sort_values('r', ascending=False), 45)
        print('no later filing yet: compare with the last BSE size'); y = O[~k].copy(); c = S.assign(line=S['isin'].str[:9]).drop_duplicates('line').set_index('line'); show(y, 30)
    q('share count grown by splits', steps)

    def size():
        x = S.copy(); n = sh.drop_duplicates('isin', keep='last').set_index('isin'); x['sh'], x['qe'] = x['isin'].map(n['total_shares']), x['isin'].map(n['quarter_end']); x['c'] = x['isin'].map(bl['close']); x['cd'] = x['isin'].map(bl['date'])
        m = st.merge(x[['isin', 'qe']].assign(line=x['isin'].str[:9]), on='line'); m = m[(m['ex'] > m['qe'])]; g = m.groupby('isin')['times'].prod(); x['sh2'] = x['sh'] * x['isin'].map(g).fillna(1)
        x['own'] = x['sh2'] * x['c']; x['m'], x['nm'], x['bm'] = N(x['market_cap']), N(x['nse_market_cap']), N(x['bse_market_cap']); b = x[x['nm'].isna() & x['bm'].notna() & x['own'].notna()].copy(); b['r'] = b['own'] / b['bm']; b['bsh'] = b['bm'] / b['c']
        SR = (2, 3, 4, 5, 6, 8, 10, 20); b['ratio'] = b.apply(lambda r: any(abs(max(r['own'], r['bm']) / min(r['own'], r['bm']) / k - 1) <= .01 for k in SR), axis=1)
        f = b[(b['r'] > 1.15) & ~b['ratio']].copy(); print('BSE alone', len(b), 'the new rule raises', len(f), 'over 15% the other way (left)', int((b['r'] < 1 / 1.15).sum()), 'ratio', int((b['ratio'] & (b['r'] > 1.15)).sum()))
        f['prevsh'] = [sh[(sh['isin'] == i) & (sh['quarter_end'] < q_)]['total_shares'].iloc[-1] if len(sh[(sh['isin'] == i) & (sh['quarter_end'] < q_)]) else np.nan for i, q_ in zip(f['isin'], f['qe'])]
        for c in ('own', 'bm'): f[c] /= 1e7
        show(f.sort_values('own', ascending=False)[['isin', 'display_name', 'bm', 'own', 'c', 'cd', 'sh', 'sh2', 'bsh', 'prevsh', 'qe']], 60)
        lineprice = B.H.sort_values('date').groupby('isin')['close'].last()
        pf = read('clean/current/preferential.parquet'); al = read('clean/current/preferential_allottees.parquet')
        for i in f['isin']:
            z = pf[pf['isin'] == i]; w = acts[(acts['isin'] == i) & acts['purpose'].astype(str).isin(['rights', 'bonus', 'split', 'capital_reduction', 'other', 'scheme', 'demerger'])]
            if len(z) or len(w): print(nm.get(i), '| pref', [(str(a)[:10], str(b)[:10], p, s, l, str(t)[:20], str(ins)[:40]) for a, b, p, s, l, t, ins in zip(z['board_date'], z['listing_date'], z['offer_price'], z['shares_allotted'], z['shares_listed'], z['stage'], z['instruments'])][:5], '| acts', [(str(a)[:10], p, str(t)[:60]) for a, p, t in zip(w['ex_date'], w['purpose'], w['subject'])][:4])
        a = acts[acts['subject'].astype(str).str.contains('partly|call|first and final', case=False)]; print('partly paid or call lines in the actions', len(a)); show(a[['isin', 'company', 'ex_date', 'subject']].drop_duplicates(), 25)
        pp = [k for k in ()]
        both = x[x['nm'].notna() & x['bm'].notna() & x['own'].notna()].copy(); both['use'] = both['m'] / both['nm']; z = both[(both['use'] - 1).abs() > .05].copy()
        for c in ('own', 'bm', 'nm', 'm'): z[c] /= 1e7
        print('NSE names where the master departs from NSE', len(z)); show(z.sort_values('m', ascending=False)[['isin', 'display_name', 'nm', 'bm', 'own', 'm', 'c', 'sh', 'qe']], 30)
        # partly paid lines trading beside the main one
        pl = B.read('prices/daily/nse/2026-12.parquet'); u = pl[pl['isin'].astype(str).str.match(r'IN9')]; print('IN9 lines on NSE in December', u.groupby(['isin', 'symbol']).size().to_dict())
        p2 = B.read('prices/daily/bse/2026-12.parquet'); u = p2[p2['isin'].astype(str).str.match(r'IN9')]; print('IN9 on BSE', u.groupby(['isin', 'symbol'])['close'].last().to_dict())
    q('company size', size)

    def off():
        z = P[P['side'].notna() & (P['q'] > 0) & ((P['ha'] - P['hb']).abs() - P['q']).abs().le(1)].copy(); z = z.sort_values('b'); k = sh.rename(columns={'quarter_end': 'qe'}).sort_values('qe')
        z = pd.merge_asof(z[z['b'].notna()], k, left_on='b', right_on='qe', by='isin'); z['m1'] = [st[(st['line'] == str(i)[:9]) & (st['ex'] > a) & (st['ex'] <= b)]['times'].prod() if pd.notna(a) else 1 for i, a, b in zip(z['isin'], z['qe'], z['b'])]
        z['pc'] = z['q'] / (z['total_shares'] * z['m1']) * 100; z['old'] = N(z['pct_of_mcap'])
        print('rows whose holdings agree', len(z), 'by kind over 25% of the company by shares:'); h = z[(z['pc'] > 25) & (z['pc'] <= 100)]; print(h.groupby(['kind', 'side']).size().to_string()); print('told now over 25', int((h['old'] > 25).sum()))
        show(h.sort_values('pc', ascending=False)[['company', 'nse_symbol', 'bse_code', 'b', 'side', 'kind', 'security_type_raw', 'q', 'pc', 'old', 'px', 'day_low', 'flags']], 60)
        print('over 100%'); show(z[z['pc'] > 100][['company', 'b', 'side', 'kind', 'q', 'total_shares', 'pc', 'old']], 20)
        w = z[~z['is_market'].astype(bool) & (z['pc'] > 1)]; print('not market, over 1%', len(w), 'old under half', int((w['old'].fillna(0) < .5 * w['pc']).sum())); print(w.groupby('security_type_raw').size().to_dict())
    q('share of the company of transfers', off)

    def dem():
        for tag, i, day, kids in (('VEDL', 'INE205A01025', '2026-04-29', ['INE1CDF01017', 'INE1CLE01013', 'INE694L01019', 'INE704J01044']), ('HEG', 'INE545A01024', '2026-09-04', ['INE0Y9J01020'])):
            h = B.px[B.px['isin'] == i].sort_values('date'); a = h[h['date'] <= day].iloc[-1]; b = h[h['date'] > day].iloc[0]; print(tag, 'before', a['date'].date(), a['close'], 'ex', b['date'].date(), b['close'], 'factor', b['close'] / a['close'], 'open', b['open'], 'now', h.iloc[-1]['close'])
            tot = h.iloc[-1]['close']
            for k in kids:
                g = B.px[B.px['isin'] == k].sort_values('date')
                if len(g): print('   ', nm.get(k), 'first', g.iloc[0]['date'].date(), g.iloc[0]['close'], 'now', g.iloc[-1]['close']); tot += g.iloc[-1]['close']
            print('   one old share is now worth', tot, 'against', a['close'], 'return', tot / a['close'] - 1)
    q('demerged parts', dem)

    def nil():
        d = DL[DL['nse_symbol'].astype(str).isin(['JOHNCOCKERILL', 'SPICEJET', 'ASTERDM', 'SHALPAINTS'])]; print(d.groupby('nse_symbol').size().to_dict())
        x = B.mc[B.mc['symbol'].isin(['ASTERDM', 'SHALPAINTS', 'CGCL', 'UEL', 'HMT'])].sort_values('date').groupby('symbol').tail(1); show(x)
        for i in ('INE849C01026', 'INE262A01018', 'INE914M01019', 'INE875S01019', 'INE899M01020', 'INE264N01017', 'INE141C01036', 'INE964H01014'): print(nm.get(i), [(str(a)[:10], int(b)) for a, b in zip(sh[sh['isin'] == i]['quarter_end'], sh[sh['isin'] == i]['total_shares'])])
    q('counts', nil)
