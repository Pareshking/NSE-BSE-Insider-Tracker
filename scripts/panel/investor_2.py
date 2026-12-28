"""Investor, run 2: broad tests of what the pages say against second sources. No names of people."""
import io, sys, types, tempfile, traceback, json, hashlib
from pathlib import Path
import numpy as np
import pandas as pd

def num(s): return pd.to_numeric(s, errors='coerce').astype('float64')
def day(s): return pd.to_datetime(s, errors='coerce', format='mixed', utc=True).dt.tz_localize(None).dt.normalize()

def stub():
    """a stand-in for streamlit: caches remember by arguments, everything else does nothing"""
    from unittest.mock import MagicMock
    class ST(types.ModuleType):
        def __getattr__(self, k):
            if k.startswith('__'): raise AttributeError(k)
            return MagicMock()
    st = ST('streamlit')
    def cache(*a, **k):
        def deco(f):
            memo = {}
            def g(*x, **y):
                key = tuple((i, v) for i, v in enumerate(x) if isinstance(v, (str, int, float, tuple, type(None)))) + tuple(sorted((q, v) for q, v in y.items() if isinstance(v, (str, int, float))))
                if key not in memo: memo[key] = f(*x, **y)
                return memo[key]
            g.clear = memo.clear; g.__wrapped__ = f
            return g
        return deco(a[0]) if a and callable(a[0]) else deco
    st.cache_data = cache; st.cache_resource = cache; st.fragment = lambda f=None, **k: f if f else (lambda q: q)
    st.session_state = {}; st.secrets = {}; st.query_params = {}
    sys.modules['streamlit'] = st
    for m in ('streamlit.components', 'streamlit.components.v1', 'altair'):
        try:
            if m == 'altair': __import__(m)
            else: raise ImportError
        except ImportError:
            sys.modules[m] = ST(m)

NEED = '''universe insider_trades deals securities sast bse_sast actions bse_actions meetings shareholding bse_shareholding preferential rights results bse_results
buybacks tradability qip public_holders bse_public_holders encumbrances bse_encumbrances preferential_lockins preferential_allottees qip_allottees bse_results_filed bse_reg31 mf_stock_month
mf_changes mf_coverage mf_unread mf_entries_exits industry fpi_sector_flows market_flows mf_scheme_coverage'''.split()

def site(read):
    root = Path(tempfile.mkdtemp())
    for d in ('clean/current', 'artifacts'): (root / d).mkdir(parents=True)
    for t in NEED:
        d = read(f'clean/current/{t}.parquet')
        if d is not None: d.to_parquet(root / f'clean/current/{t}.parquet')
    for a in ('prices_summary_slim', 'price_history', 'track_summary', 'track_events', 'company_snapshot'):
        d = read(f'artifacts/{a}.parquet')
        if d is not None: d.to_parquet(root / f'artifacts/{a}.parquet')
    (root / 'clean/latest.json').write_text('{}')
    repo = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(repo / 'streamlit_app'), str(repo)]
    sys.argv += ['--local-data', str(root)]
    stub()

def ask(name, f):
    print(f'\n##### {name}')
    try: f()
    except Exception:
        print('ERROR', traceback.format_exc()[-1500:])

HIDE = ('who', 'who_sold', 'round_trip', 'funds')
def say(f):
    o = {}
    for k, v in f.items():
        if k in HIDE:
            o[k] = {q: (round(z, 2) if isinstance(z, float) else z) for q, z in v.items()} if k == 'funds' and v else bool(v); continue
        if isinstance(v, (float, np.floating)): v = float(f'{v:.6g}')
        elif isinstance(v, pd.Timestamp): v = str(v.date())
        elif k == 'profits': v = [round(x / 1e7, 2) for x in v]
        o[k] = v
    return json.dumps(o, default=str)


def run(read, keys):
    pd.set_option('display.max_columns', 60, 'display.width', 260)
    site(read)
    from screens import ctx as C, facts
    from insiders_clean import plain_words as w, ideas, signals
    ctx = C.load(); ref = pd.Timestamp(ctx.ref); R = lambda t: read(f'clean/current/{t}.parquet')
    d0 = facts.shared(ctx); sym = d0['syms']; hold = d0['hold']; px = d0['px']
    U = R('universe'); inu = set(U.loc[U['in_universe'].astype(bool), 'isin'])
    T = R('insider_trades').copy(); T['seen'], T['a'], T['b'] = day(T['broadcast_date']), day(T['trade_date_from']), day(T['trade_date_to'])
    for c in ('quantity', 'value', 'price', 'holding_before', 'holding_after'): T[c] = num(T[c])
    T['p'] = pd.factorize(T['person_id'])[0]
    ok = T['is_primary'].astype('boolean').fillna(False) & ~T['needs_review'].astype('boolean').fillna(False) & T['isin'].isin(inu)
    P = T[ok]; own = P['person_role'].isin(['promoter', 'promoter_group', 'director', 'kmp'])
    M = P[own & P['is_market'].astype(bool) & P['side'].isin(['BUY', 'SELL'])].assign(s=lambda x: x['side'].map({'BUY': 1, 'SELL': -1}))
    M30 = M[M['seen'] > ref - pd.Timedelta(days=30)]
    buyers = set(M30.groupby('isin').apply(lambda g: (g['value'] * g['s']).sum()).loc[lambda v: v > 25e5].index)

    def pledge():
        E = pd.concat([R('encumbrances').assign(src='n'), R('bse_encumbrances').assign(src='b')], ignore_index=True)
        E = E[E['isin'].isin(inu)].assign(f=lambda x: day(x['event_from']), pub=lambda x: day(x['broadcast_date']), n=lambda x: num(x['shares']))
        E = E.drop_duplicates(['isin', 'promoter_id', 'event_type', 'f', 'n', 'lender'])
        rows = []
        for i, g in E.groupby('isin'):
            h = hold.get(i) or {}; q = pd.to_datetime(h.get('quarter_end'))
            if pd.isna(q): continue
            g = g[(g['f'] > q) & (g['pub'] <= ref)]
            if g.empty: continue
            tot = float(h.get('total_shares') or np.nan); own_ = float(h.get('promoter_holding_pct') or np.nan); pl = float(h.get('promoter_pledge_pct')) if h.get('promoter_pledge_pct') is not None else np.nan
            net = (g['n'] * g['event_type'].map({'Creation': 1, 'Release': -1, 'Invocation': -1}).fillna(0)).sum() / tot * 100
            rows.append({'sym': sym.get(i), 'isin': i, 'q': str(q.date()), 'owners': own_, 'shown_pledge': pl, 'shown_co': pl * own_ / 100, 'net_since': net, 'made': (g['event_type'] == 'Creation').sum(), 'rel': (g['event_type'] == 'Release').sum(), 'last': str(g['pub'].max().date()),
                         'now_pct_of_owners': (pl * own_ / 100 + net) / own_ * 100 if own_ else np.nan, 'buying30': i in buyers, 'types': ','.join(sorted(set(g['encumbrance_type'].astype(str))))[:40]})
        x = pd.DataFrame(rows); print('companies with a pledge event after their last quarter', len(x))
        up = x[x['net_since'] > .05]; z = up[up['shown_pledge'].fillna(0) < .05]
        print('new pledge since, page still shows 0%:', len(z), 'of', len(up), 'with a net new pledge; shown higher than now by a release >0.05%:', (x['net_since'] < -.05).sum())
        txt = []
        for i in z['isin']:
            f = facts.one(ctx, i); g_ = dict(w.good(f)); b_ = dict(w.bad(f)); txt.append(('NO PLEDGE said' if 'Warnings' in g_ else '') + (' pledge in bad' if 'Pledged' in b_ else ' silent') + (' unread' if f.get('unread') is not None else '') + (' money' if f.get('money') else ''))
        print(z.assign(page=txt).sort_values('net_since', ascending=False).to_string(index=False))
        print('--- pledged already, now higher by 5+ points of the owners holding'); print(up[(up['shown_pledge'] >= .05) & (up['now_pct_of_owners'] - up['shown_pledge'] >= 5)].sort_values('net_since', ascending=False).head(40).to_string(index=False))
        dn = x[(x['net_since'] < -.05) & (x['shown_pledge'] - x['now_pct_of_owners'] >= 5)]; print('--- shown higher than now by 5+ points', len(dn), 'over 90 shown', (dn['shown_pledge'] >= 90).sum()); print(dn.sort_values('net_since').head(40).to_string(index=False))
        # owners buying in the market and pledging: every company
        both = x[x['buying30'] & (x['made'] > 0)]; print('--- owners bought in 30 days and made a pledge since the quarter'); print(both.to_string(index=False))
        # bought and pledged the same number the same day
        m = M[M['side'].eq('BUY')][['isin', 'nse_symbol', 'b', 'quantity', 'seen']].merge(E[E['event_type'].eq('Creation')][['isin', 'f', 'n', 'pub']], left_on=['isin', 'quantity'], right_on=['isin', 'n'])
        m = m[(m['f'] - m['b']).dt.days.between(0, 30)].drop_duplicates(['isin', 'b', 'quantity']); print('--- a market buy and a pledge of exactly the same number of shares within 30 days:', len(m), 'trades,', m['isin'].nunique(), 'companies'); print(m.sort_values('seen').tail(40).to_string(index=False))
        # stock check: last event per promoter against the quarter's own figure
        L = E.sort_values(['f', 'pub']).assign(post=lambda x: num(x['post_event_holding_pct']))
        out = []
        for i, g in L.groupby('isin'):
            h = hold.get(i) or {}; q = pd.to_datetime(h.get('quarter_end'))
            if pd.isna(q) or h.get('promoter_pledge_pct') is None: continue
            g = g[g['f'] <= q].drop_duplicates('promoter_id', keep='last'); co = g['post'].sum(); shown = float(h['promoter_pledge_pct']) * float(h.get('promoter_holding_pct') or 0) / 100
            out.append((sym.get(i), i, str(q.date()), shown, co, str(g['f'].max())[:10], i in buyers))
        o = pd.DataFrame(out, columns=['sym', 'isin', 'q', 'shown_co', 'by_events', 'last_event', 'buying30']); bad = o[(o['by_events'] - o['shown_co'] > 5)]
        print('--- by the pledge filings to the quarter end 5+ points more of the company than the shareholding says:', len(bad), 'of', len(o)); print(bad.sort_values('by_events', ascending=False).head(40).to_string(index=False))
        S = pd.concat([R('shareholding'), R('bse_shareholding')]); s = S[S['isin'].isin(bad['isin'])].sort_values('quarter_end').groupby('isin').tail(1)[['symbol', 'quarter_end', 'promoter_pct', 'promoter_pledge_pct', 'promoter_encumbered_pct', 'promoter_pledged_shares', 'promoter_encumbered_shares', 'figures_doubt']]; print(s.to_string(index=False))
    ask('PLEDGE shown against the pledge filings', pledge)

    def funds():
        s = R('mf_stock_month'); s = s[s['house_kind'].fillna('mf').eq('mf') & s['isin'].isin(inu)].sort_values('month'); top = s['month'].max()
        l = s.groupby('isin').tail(1); old = l[l['month'] < top]
        print('last fund row older than', top, ':', len(old), 'companies; still "holding":', (num(old['all_houses_holding']) > 0).sum(), '; net 1 Cr or more either way:', num(old['all_net_cr']).abs().ge(1).sum())
        for i in old['isin'].head(0): pass
        f = [(sym.get(i), m, facts.one(ctx, i).get('funds_month'), w.funds_said(facts.one(ctx, i))) for i, m in zip(old['isin'], old['month'])]
        said = [x for x in f if x[3]]; print('pages that say something of an old month:', len(said), said[:25])
        s['prev'] = s.groupby('isin')['price'].shift(1); s['v'] = num(s['all_net']) * num(s['prev']) / 1e7
        n = s[num(s['all_net']).ne(0) & s['all_net_cr'].isna()]
        print('fund rows with shares moved and no rupees:', len(n), 'worth 1 Cr or more by the month before price:', n['v'].abs().ge(1).sum(), 'sum Cr', n['v'].sum())
        c = n[n['month'].eq(top) & n['v'].abs().ge(1)].sort_values('v'); print(c[['isin', 'name', 'month', 'all_houses_cutting', 'all_houses_exit', 'all_houses_holding', 'all_net', 'prev', 'v']].head(60).to_string(index=False))
        for i in c['isin'].head(40):
            q = facts.one(ctx, i); from_ = q.get('funds') or {}
            from insiders_clean import week
            print(sym.get(i), 'page net', from_.get('net_cr'), 'said:', repr(w.funds_said(q)), 'others', week.checks(q)['others'], 'fpi', q.get('fpi_pts'))
        print(n.groupby('month')['v'].agg(['size', 'sum']))
    ask('FUNDS on the company page', funds)

    def cap():
        S = R('securities').drop_duplicates('isin').set_index('isin'); rows = []
        for i in inu:
            p, h = px.get(i) or {}, hold.get(i) or {}; m = num(pd.Series([p.get('market_cap')]))[0]; c = num(pd.Series([p.get('latest_close')]))[0]; n = num(pd.Series([h.get('total_shares')]))[0]
            rows.append((sym.get(i), i, m, c, n, c * n, h.get('quarter_end')))
        x = pd.DataFrame(rows, columns=['sym', 'isin', 'shown', 'close', 'shares', 'mine', 'q']).merge(U[['isin', 'market_cap', 'why']], on='isin', how='left')
        nocap = x[x['shown'].isna()]; print('in the universe', len(x), 'no size on the page:', len(nocap), 'of which 500 Cr or more by shares x price:', (nocap['mine'] >= 500e7).sum(), 'by the universe table:', (num(nocap['market_cap']) >= 500e7).sum())
        print(nocap[nocap['mine'] >= 500e7].sort_values('mine', ascending=False).head(25).to_string(index=False))
        nb = nocap[nocap['isin'].isin(buyers)]; print('of those with insiders net buying in 30 days'); print(nb.to_string(index=False))
        y = x[x['shown'].notna() & x['mine'].notna()].assign(r=lambda z: z['mine'] / z['shown']); print('tested', len(y), 'over 5% apart', ((y['r'] - 1).abs() > .05).sum(), 'over 20%', ((y['r'] - 1).abs() > .2).sum())
        print(y[(y['r'] - 1).abs() > .2].sort_values('mine', ascending=False).head(45).to_string(index=False))
        print('under 100 Cr by mine but in:', (x['mine'] < 100e7).sum()); 
        a = U[~U['in_universe'].astype(bool)].copy(); a['c'] = a['isin'].map(lambda i: num(pd.Series([(px.get(i) or {}).get('latest_close')]))[0]); a['n'] = a['isin'].map(lambda i: num(pd.Series([(hold.get(i) or {}).get('total_shares')]))[0]); a['mine'] = a['c'] * a['n']; print('left out', len(a), a['why'].value_counts().to_dict(), 'worth 100 Cr by mine', (a['mine'] >= 100e7).sum()); print(a[a['mine'] >= 100e7].sort_values('mine', ascending=False).head(30).to_string(index=False))
    ask('SIZE', cap)

    def high():
        H = read('artifacts/price_history.parquet').assign(date=lambda x: pd.to_datetime(x['date'])); end = H['date'].max(); g = H[H['date'] >= end - pd.Timedelta(days=365)].groupby('isin')['close']
        x = pd.DataFrame({'hi': g.max(), 'last': g.last()}); q = read('artifacts/prices_summary_slim.parquet').set_index('isin'); x = x.join(q[['symbol', 'latest_close', 'high_52w', 'pct_off_high', 'last_date']]); x['mine'] = x['last'] / x['hi'] - 1
        print('tested', len(x), 'close differs', ((x['last'] / x['latest_close'] - 1).abs() > .001).sum(), 'off-high differs 1 point', ((x['mine'] - x['pct_off_high']).abs() > .01).sum())
        print('history end', end, 'last price older than 5 days', (pd.to_datetime(x['last_date']) < end - pd.Timedelta(days=5)).sum())
        st_ = x[pd.to_datetime(x['last_date']) < end - pd.Timedelta(days=5)]; print('stale and buying', st_[st_.index.isin(buyers)].to_string())
    ask('NEAR HIGH', high)

    def track():
        H = read('artifacts/price_history.parquet').assign(date=lambda x: pd.to_datetime(x['date'])).pivot(index='date', columns='isin', values='close').sort_index(); ses = H.index; F = H.ffill()
        for k in ('track_events', 'forward_outcomes'):
            e = read(f'artifacts/{k}.parquet'); print(k, e.shape, list(e.columns)); e = e[e['why'].eq('ok') & e['isin'].isin(H.columns)].copy(); e['day'] = pd.to_datetime(e['day']); e['entry_date'] = pd.to_datetime(e['entry_date']); e = e[e['day'] >= ses[0]]
            print(' entry on or before the day made public:', (e['entry_date'] <= e['day']).sum(), 'of', len(e))
            i0 = ses.searchsorted(e['day'].to_numpy(), side='right'); first = [next((ses[j] for j in range(a, min(a + 5, len(ses))) if pd.notna(H.at[ses[j], s])), pd.NaT) for a, s in zip(i0, e['isin'])]
            print(' entry day differs', (pd.Series(first, index=e.index) != e['entry_date']).sum()); ep = pd.Series([H.at[d, s] if pd.notna(d) and d in H.index else np.nan for d, s in zip(e['entry_date'], e['isin'])], index=e.index); print(' entry price over 0.5% apart', ((ep / e['entry_price'] - 1).abs() > .005).sum(), 'of', ep.notna().sum())
            for h, n in {'1W': 5, '1M': 21, '3M': 63, '6M': 126}.items():
                j = ses.get_indexer(e['entry_date']) ; mine = pd.Series([(F.iat[a + n, F.columns.get_loc(s)] / F.iat[a, F.columns.get_loc(s)] - 1) * 100 if a >= 0 and a + n < len(ses) else np.nan for a, s in zip(j, e['isin'])], index=e.index)
                cost = np.where(e['signal'].isin(['promoter_sell', 'officer_sell']), 0, .5); d = (mine - cost - num(e[f'ret_{h}'])).abs(); b = d > 1; print(' ', h, 'tested', d.notna().sum(), 'over 1 point apart', b.sum(), 'mine only', (mine.notna() & e[f'ret_{h}'].isna()).sum(), 'theirs only', (mine.isna() & e[f'ret_{h}'].notna()).sum())
                if b.sum(): print(e.assign(mine=mine)[b][['signal', 'isin', 'day', 'entry_date', 'entry_price', f'ret_{h}', 'mine']].head(6).to_string(index=False))
            print(e.groupby('signal').size().to_dict())
        s = read('artifacts/track_summary.parquet'); print(s[[c for c in ('signal', 'horizon', 'cases', 'mean_peer', 'median_peer', 'mean_excess', 'median_return', 'low', 'high') if c in s]].to_string(index=False))
    ask('RETURNS after a signal', track)

    def trades():
        print('kinds of security in market trades counted', M['security_type_raw'].astype(str).value_counts().head(12).to_dict())
        g = M30.sort_values(['b', 'seen', 'holding_before']).groupby(['isin', 'p']); z = g.agg(sym=('nse_symbol', 'last'), n=('s', 'size'), q=('quantity', 'sum'), lo=('holding_before', 'min'), hi=('holding_after', 'max'), sides=('side', 'nunique'), v=('value', 'sum')).reset_index()
        z = z[z['sides'].eq(1)]; one = M30.groupby(['isin', 'p'])['side'].first(); z['side'] = [one[(a, b)] for a, b in zip(z['isin'], z['p'])]; s = z['side'].eq('SELL')
        sl = g.agg(a=('holding_after', 'min'), b=('holding_before', 'max')).reset_index(); z['moved'] = np.where(s, sl['b'].reindex(z.index) - sl['a'].reindex(z.index), z['hi'] - z['lo'])
        z = z[z['moved'].notna()]; f = z[((z['q'] - z['moved']).abs() > .02 * z['q']) & ((z['q'] - z['moved']).abs() > 100)]; print('one person, 30 days, one side: shares added up against first and last holding; tested', len(z), 'apart', len(f)); print(f.sort_values('v', ascending=False).head(30).drop(columns=['p', 'lo', 'hi']).to_string(index=False))
        y = M[M['seen'] > ref - pd.Timedelta(days=90)]; k = ['isin', 'side', 'quantity', 'a', 'b']; d = y[y.duplicated(k, keep=False) & y.groupby(k)['p'].transform('nunique').gt(1) & y['value'].ge(10e5)].sort_values(k); print('same shares, same days, two people, 90 days, 10 lakh and over:', len(d)); print(d[['nse_symbol', 'exchange', 'p', 'person_role', 'side', 'quantity', 'value', 'a', 'b', 'holding_before', 'holding_after']].tail(40).to_string(index=False))
        # the same trade in overlapping filings: one person's dated ranges that overlap with the same total
        dm = ideas.decisions(ctx.eligible, ref, 'BUY', ctx.shareholding, 30); mine = M30[~((M30['side'] == 'BUY') & (M30['value'] < 25e5) & (num(M30['market_cap_at_trade']).fillna(num(M30['market_cap'])) > 5000e7) & M30['person_role'].isin(['promoter', 'promoter_group']))]
        # my own net of everybody per company against the page's buying side
        nn = (mine['value'] * mine['s']).groupby(mine['isin']).sum(); pg = dm.groupby('isin')['value'].sum(); c = pd.DataFrame({'page': pg, 'mine_net': nn.reindex(pg.index)}); c['sym'] = c.index.map(sym); c['gap'] = c['page'] - c['mine_net']; q = c[c['gap'].abs() > 1e5]; print('page buying of 30 days against everybody net:', len(c), 'tested,', len(q), 'apart by over 1 lakh'); print(q.sort_values('gap', key=abs, ascending=False).head(30).to_string())
        # owners who sold in named large deals not in an insider filing
        D = R('deals'); D = D[D['isin'].isin(inu) & D['is_primary'].astype(bool) & D['client_is_promoter'].astype('boolean').fillna(False) & D['side'].eq('SELL') & (day(D['date']) > ref - pd.Timedelta(days=60))].assign(d=lambda x: day(x['date']))
        fs = M[M['side'].eq('SELL')].groupby('isin')['quantity'].sum(); r = D.groupby('isin').agg(sym=('nse_symbol', 'last'), q=('quantity', 'sum'), v=('value', 'sum'), last=('d', 'max'), pct=('pct_of_mcap', 'sum')); r['filed_90'] = M[M['side'].eq('SELL') & (M['seen'] > ref - pd.Timedelta(days=90))].groupby('isin')['quantity'].sum().reindex(r.index).fillna(0); b = r[r['filed_90'] < .5 * num(r['q'])]; print('owners sold in named deals of 60 days:', len(r), 'companies; under half of it in insider filings:', len(b)); print(b.assign(buying=b.index.isin(buyers)).sort_values('v', ascending=False).head(30).to_string())
    ask('TRADES', trades)

    def dep():
        D = R('depository_trades').copy(); D['d'] = day(D['trade_date']); D['n'] = num(D['shares']); D = D[D['isin'].isin(inu)]
        a = D[D['route'].eq('market') & D['is_promoter'].astype('boolean').fillna(False)]; k = lambda x, dt, q, r=1: x.groupby([x[dt].dt.to_period('M'), 'side'])[q].agg(['size', 'sum']).unstack()
        pm = M[M['person_role'].isin(['promoter', 'promoter_group'])]
        print(pd.concat({'dep': a.groupby([a['d'].dt.to_period('M'), 'side'])['isin'].nunique().unstack(), 'pit': pm.groupby([pm['b'].dt.to_period('M'), 'side'])['isin'].nunique().unstack()}, axis=1).to_string())
        # by company and month, both sources there: do shares agree
        ms = pd.period_range('2025-11', '2026-11', freq='M'); x = a[a['d'].dt.to_period('M').isin(ms)].groupby(['isin', a['d'].dt.to_period('M'), 'side'])['n'].sum(); y = pm[pm['b'].dt.to_period('M').isin(ms)].groupby(['isin', pm['b'].dt.to_period('M'), 'side'])['quantity'].sum()
        z = pd.concat([x.rename('dep'), y.rename('pit')], axis=1); print('company-months: both', z.dropna().shape[0], 'only depository', (z['pit'].isna()).sum(), 'only insider filings', z['dep'].isna().sum()); b = z.dropna(); print('within 5%', ((b['dep'] / b['pit'] - 1).abs() < .05).mean())
        # sold on the market by an owner in the depositories' reports, 90 days, nothing in insider filings, while the page shows owners as buyers
        s = a[a['side'].eq('SELL') & (a['d'] > ref - pd.Timedelta(days=90))].groupby('isin').agg(n=('n', 'sum'), last=('d', 'max'), pct=('pct_of_company', 'sum')); s = s[num(s['pct']) >= .25]; s['pit_sold'] = M[M['side'].eq('SELL') & (M['seen'] > ref - pd.Timedelta(days=100))].groupby('isin')['quantity'].sum().reindex(s.index).fillna(0); q = s[s['pit_sold'] < .5 * s['n']]; q = q.assign(sym=[sym.get(i) for i in q.index], buying=q.index.isin(buyers)); print('owners sold 0.25%+ by the depositories, 90 days:', len(s), 'under half of it in our insider filings:', len(q)); print(q.sort_values('pct', ascending=False).head(45).to_string())
    ask('DEPOSITORIES', dep)

    def agree():
        from screens.plain import evidence as ev, common as c
        for r in [r for r in ev._insider_rows(ctx, c.key(ctx)) if r['tag'] == 'agree']: print(r['sym'], r['isin'], r['right'], 'funds' if 'funds' in r['a'] else '', 'stake' if 'stake' in r['a'] else '', 'deal' if 'large deal' in r['a'] else '')
        q = ev._deals(ctx, c.key(ctx))
        for t in ('split', 'q'):
            for r in [r for r in q['rows'] if r['tag'] == t][:15]: print(t, r.get('sym'), r.get('right'))
        from insiders_clean import week
        x = [facts.one(ctx, i) for i in (set(ctx.trades['isin'].dropna()) & inu)]; b = [f for f in x if num(pd.Series([f.get('sales_yoy')]))[0] < 0 and f.get('loss') and f.get('profit_yoy') is None]
        rs = []
        for f in b:
            pr = f.get('profits') or []; rs.append((f['symbol'], round(f['sales_yoy'], 1), [round(v / 1e7, 2) for v in pr[-5:]], bool(f.get('money')), 'both fell' if week._biz(f) == 0 else ''))
        less = [r for r in rs if len(r[2]) == 5 and r[2][-1] > r[2][0]]; print('losing money, sales down:', len(rs), 'with a smaller loss than four quarters before (page rule still says sales and profit both fell):', len(less)); print(less[:25])
    ask('FUNDS BOUGHT TOO, DISAGREE, LOSSES', agree)
