"""Investor, run 3: raw cases behind the faults of run 2. No names of people."""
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


    from insiders_clean import week
    D = R('deals'); D = D[D['isin'].isin(inu) & D['is_primary'].astype(bool)].assign(d=lambda x: day(x['date']), n=lambda x: num(x['quantity']), v=lambda x: num(x['value']), pr=lambda x: x['client_is_promoter'].astype('boolean').fillna(False).astype(bool)); D = D[~D['client_is_market_maker'].astype('boolean').fillna(False)]
    DT = R('depository_trades').copy(); DT['d'] = day(DT['trade_date']); DT['n'] = num(DT['shares'])
    SH = pd.concat([R('shareholding').assign(src='nse'), R('bse_shareholding').assign(src='bse')], ignore_index=True)

    def ownersold():
        x = D[D['pr'] & (D['d'] > ref - pd.Timedelta(days=365))]; g = x.assign(sn=x['n'] * x['side'].map({'BUY': -1, 'SELL': 1}), sv=x['v'] * x['side'].map({'BUY': -1, 'SELL': 1})).groupby('isin').agg(net=('sn', 'sum'), cr=('sv', 'sum'), last=('d', 'max'), both=('side', 'nunique'))
        g['cr'] /= 1e7; g = g[(g['net'] > 0) & (g['cr'] >= 1)]; g['sym'] = [sym.get(i) for i in g.index]; g['co'] = [r['net'] / float((hold.get(i) or {}).get('total_shares') or np.nan) * 100 for i, r in g.iterrows()]; g = g[g['co'] >= .1]
        first, others, warn, bought_, own_dep, oldq, newq = [], [], [], [], [], [], []
        for i, r in g.iterrows():
            f = facts.one(ctx, i); t = w.say(f); first.append('NOBODY SOLD said' if t.startswith('No owner, director') else 'sold said' if ' sold ' in t.split('.')[0] else 'net bought said' if 'bought' in t.split('. ')[0] else 'other'); b = dict(w.bad(f))
            others.append('Others sold' if 'Big sellers' in b else ''); warn.append('+'.join(k for k in b if k in ('Owners sold', 'Owner sold'))); bought_.append(bool(f.get('money')))
            z = DT[DT['isin'].eq(i) & DT['is_promoter'].astype('boolean').fillna(False) & DT['side'].eq('SELL') & (DT['d'] > ref - pd.Timedelta(days=365))]; own_dep.append(z['n'].sum() / float((hold.get(i) or {}).get('total_shares') or np.nan) * 100)
        g['headline'], g['big'], g['warn'], g['buying'], g['dep_sold'] = first, others, warn, bought_, own_dep
        print('owners net sellers of 0.1% / 1 Cr or more in named deals, 12 months:', len(g)); print(g['headline'].value_counts().to_dict()); h = g[g['headline'].isin(['NOBODY SOLD said', 'net bought said'])]
        print('page says nobody sold or net bought:', len(h), 'worth Cr', h['cr'].sum(), 'of 1% or more', (h['co'] >= 1).sum(), 'with "Others sold"', h['big'].ne('').sum()); print(h.sort_values('cr', ascending=False).head(60).to_string())
        for i in list(h.sort_values('cr', ascending=False).index[:9]):
            print('---', sym.get(i)); print(D[D['isin'].eq(i) & D['pr']].sort_values('d').tail(6)[['d', 'exchange', 'side', 'n', 'price', 'pct_of_mcap', 'client_type']].to_string(index=False))
            z = DT[DT['isin'].eq(i) & DT['is_promoter'].astype('boolean').fillna(False)].sort_values('d').tail(5); print(z[['d', 'side', 'route', 'n', 'pct_before', 'pct_after', 'group_pct_after', 'regulation']].to_string(index=False))
            tt = T[T['isin'].eq(i)].sort_values('seen').tail(5); print(tt[['seen', 'b', 'person_role', 'side', 'is_market', 'is_primary', 'needs_review', 'quantity', 'mode' if 'mode' in tt else 'exchange']].to_string(index=False)); q = SH[SH['isin'].eq(i)].sort_values('quarter_end').drop_duplicates('quarter_end').tail(3); print(q[['quarter_end', 'promoter_pct', 'total_shares']].to_string(index=False))
    ask('OWNERS SOLD IN NAMED DEALS, what the company page says', ownersold)

    def enc():
        s = SH.sort_values('quarter_end').drop_duplicates('isin', keep='last'); s = s[s['isin'].isin(inu)]; a, b = num(s['promoter_encumbered_pct']), num(s['promoter_pledge_pct']); k = s[(a - b.fillna(0) >= 20)]
        said = [dict(w.good(facts.one(ctx, i))).get('Warnings') or '' for i in k['isin']]; k = k.assign(said=[bool(x) for x in said], co=num(k['promoter_encumbered_shares']) / num(k['total_shares']) * 100, cap=[(px.get(i) or {}).get('market_cap') for i in k['isin']], buying=k['isin'].isin(buyers))
        print('encumbered 20+ points more than pledged at the last quarter:', len(k), 'page says No pledge found:', k['said'].sum()); print(k[k['said'] | k['buying']].sort_values('cap', ascending=False)[['symbol', 'isin', 'quarter_end', 'promoter_pct', 'promoter_pledge_pct', 'promoter_encumbered_pct', 'co', 'cap', 'said', 'buying']].to_string(index=False))
        E = pd.concat([R('encumbrances').assign(src='n'), R('bse_encumbrances').assign(src='b')], ignore_index=True); E['pub'] = day(E['broadcast_date']); E['p'] = pd.factorize(E['promoter_id'])[0]
        for i in ('INE740D01017', 'INE0ATZ01017', 'INE629B01032', 'INE012A01025', 'INE0APB01032', 'INE0VOV01021', 'INE084Q01012', 'INE680Z01018', 'INE498Q01014', 'INE0BJS01011', 'INE356A01018', 'INE694L01019', 'INE677D01037'):
            f = facts.one(ctx, i); b_, g_ = dict(w.bad(f)), dict(w.good(f)); print('---', sym.get(i), 'pledge shown', f.get('pledge'), '| says', g_.get('Warnings') or b_.get('Pledged') or 'nothing on pledges', '| unread', f.get('unread'))
            print(E[E['isin'].eq(i)].sort_values('pub').tail(7)[['src', 'p', 'event_type', 'encumbrance_type', 'event_from', 'pub', 'shares', 'pct_of_company', 'encumbered_pct', 'post_event_holding_pct']].to_string(index=False)); q = SH[SH['isin'].eq(i)].sort_values('quarter_end').tail(3); print(q[['src', 'quarter_end', 'promoter_pct', 'promoter_pledge_pct', 'promoter_encumbered_pct', 'total_shares']].to_string(index=False))
            z = DT[DT['isin'].eq(i) & DT['route'].astype(str).str.contains('pledge|invoc', case=False)].sort_values('d').tail(4); print(z[['d', 'side', 'route', 'is_promoter', 'n', 'pct_of_company']].to_string(index=False) if len(z) else '   no depository pledge rows')
    ask('ENCUMBERED AND PLEDGE CASES', enc)

    def cap():
        S = R('securities').drop_duplicates('isin').set_index('isin'); rows = []
        for i in inu:
            p, h = px.get(i) or {}, hold.get(i) or {}; rows.append((sym.get(i), i, p.get('market_cap'), p.get('latest_close'), h.get('total_shares'), h.get('quarter_end')))
        x = pd.DataFrame(rows, columns=['sym', 'isin', 'page', 'close', 'shares', 'q']).merge(U[['isin', 'market_cap']], on='isin').set_index('isin')
        for c in ('nse_market_cap', 'bse_market_cap'): x[c] = num(S[c]).reindex(x.index)
        for c in ('page', 'market_cap', 'close', 'shares', 'nse_market_cap', 'bse_market_cap'): x[c] = num(x[c])
        y = x[x['page'].notna()].copy(); y['r'] = y['market_cap'] / y['page']; b = y[(y['r'] - 1).abs() > .05]; print('page size against the universe table: tested', len(y), 'over 5% apart', len(b), 'over 20%', ((y['r'] - 1).abs() > .2).sum()); hist = {i: SH[SH['isin'].eq(i)].sort_values('quarter_end').drop_duplicates('quarter_end').tail(3)[['quarter_end', 'total_shares']].to_numpy().tolist() for i in b.index}
        yr = []
        for i in b.index: f = facts.one(ctx, i); yr.append((round(w.years(f) or 0, 1), round((w.years(f) or 0) * b.at[i, 'r'], 1), bool(f.get('money'))))
        for c in ('page', 'market_cap', 'nse_market_cap', 'bse_market_cap'): b[c] = (b[c] / 1e7).round(0)
        b['implied_sh'] = (b['page'] / b['close'] * 1e7).round(0); b['years_page,right,buying'] = yr; print(b.sort_values('market_cap', ascending=False).drop(columns=['q']).to_string())
        for i in b.sort_values('market_cap', ascending=False).index[:16]: print(sym.get(i), hist[i])
        n = x[x['page'].isna() & (x['market_cap'] >= 500e7)]; e = [facts.one(ctx, i) for i in n.index]; print('BSE-only, 500 Cr or more, no size on the page', len(n), 'with insider buying of 30 days', sum(bool(f.get('money')) for f in e), 'with owners selling', sum(bool(f.get('money_sold')) for f in e))
        from screens.plain import evidence as ev, common as c
        r = ev._insider_rows(ctx, c.key(ctx)); held = [q for q in r if q['tag'] == 'held']; k = {q['isin'] for q in held}; m = x.reindex(list(k)); print('Insiders "tiny or risky" companies', len(k), 'without a size on the page', m['page'].isna().sum(), 'of those really 100 Cr or more', (m['page'].isna() & m['market_cap'].ge(100e7)).sum(), '500 Cr or more', (m['page'].isna() & m['market_cap'].ge(500e7)).sum()); print(m[m['page'].isna()][['sym', 'market_cap', 'close']].sort_values('market_cap', ascending=False).head(15).to_string())
        print(sorted({(q['tag']) for q in r}))
    ask('SIZE CASES', cap)

    def rest():
        for i in ('INE01FR01028', 'INE717W01049', 'INE0MHO01029', 'INE0NG701011'):
            H = R('mf_changes'); h = H[H['isin'].eq(i)].sort_values('month').tail(6); print(sym.get(i)); print(h[[c for c in ('month', 'amc', 'kind', 'shares', 'shares_before', 'change') if c in h]].to_string(index=False)); m = R('mf_stock_month'); print(m[m['isin'].eq(i)].sort_values('month').tail(3).reindex(columns=['month', 'all_houses_holding', 'all_net', 'all_net_cr', 'price', 'total_shares']).to_string(index=False))
            z = D[D['isin'].eq(i) & (D['d'] > pd.Timestamp('2026-10-25'))]; print(z[['d', 'side', 'client_type', 'n', 'price']].tail(8).to_string(index=False))
        # large deals: 90-day line of the page
        x = D[(D['d'] > ref - pd.Timedelta(days=90)) & D['side'].eq('BUY')]; x = x.assign(pc=[n / float((hold.get(i) or {}).get('total_shares') or np.nan) * 100 for n, i in zip(x['n'], x['isin'])], pg=num(x['pct_of_mcap'])); g = x.groupby('isin').agg(mine=('pc', 'sum'), page=('pg', 'sum'), n=('pc', 'size'), v=('v', 'sum')); g['sym'] = [sym.get(i) for i in g.index]; g['cap'] = [num(pd.Series([U.set_index('isin').at[i, 'market_cap']]))[0] / 1e7 for i in g.index]
        b = g[((g['mine'] / g['page'] - 1).abs() > .2) & (g['page'] > 1)]; print('90-day deals: tested', len(g), 'share of company 20%+ apart from shares/total shares:', len(b)); print(b.sort_values('page', ascending=False).head(25).to_string()); print(g.sort_values('page', ascending=False).head(12).to_string()); i = g['page'].idxmax(); print(D[D['isin'].eq(i)].sort_values('d').tail(14)[['d', 'exchange', 'side', 'n', 'price', 'v', 'pct_of_mcap', 'market_cap' if 'market_cap' in D else 'client_type']].to_string(index=False))
        for i in ('INE1B6101010', 'INE870H01013'):
            print(sym.get(i)); print(T[T['isin'].eq(i) & (T['seen'] > ref - pd.Timedelta(days=90))][['seen', 'a', 'b', 'p', 'person_role', 'side', 'is_market', 'is_primary', 'needs_review', 'quantity', 'value', 'holding_before', 'holding_after']].to_string(index=False)); z = DT[DT['isin'].eq(i) & (DT['d'] > ref - pd.Timedelta(days=90))]; print(z.sort_values('d')[['d', 'side', 'route', 'is_promoter', 'n', 'pct_before', 'pct_after']].tail(12).to_string(index=False)); f = facts.one(ctx, i); print({k: f.get(k) for k in ('money_sold', 'pct_sold', 'sold_deals', 'sold_deals_pct', 'bought_deals')})
        for i in (k for k, v in sym.items() if v in ('PKTEA', 'SINCLAIR')):
            f = facts.one(ctx, i); c_ = week.checks(f); print(sym.get(i), 'sales', f.get('sales_yoy'), 'profit', f.get('profit_yoy'), 'profits', [round(v / 1e7, 2) for v in (f.get('profits') or [])[-5:]], 'biz', week._biz(f), 'weak', week.weak(f) if hasattr(week, 'weak') else '')
    ask('FUND EXITS, DEALS, OTHERS', rest)

    def sells():
        # the selling side and the buyers: page against own sums; share of the company by today's count
        for side, n in (('SELL', 30), ('BUY', 90), ('SELL', 90)):
            dm = ideas.decisions(ctx.eligible, ref, side, ctx.shareholding, n); m = M[M['seen'] > ref - pd.Timedelta(days=n)]; sg = 1 if side == 'BUY' else -1; nn = (m['value'] * m['s'] * sg).groupby(m['isin']).sum(); pg = dm.groupby('isin').agg(v=('value', 'sum'), pc=('pct_of_company', 'sum'), sh=('shares', 'sum')); pg['mine'] = nn.reindex(pg.index); pg['tot'] = [float((hold.get(i) or {}).get('total_shares') or np.nan) for i in pg.index]; pg['mypc'] = pg['sh'] / pg['tot'] * 100; pg['sym'] = [sym.get(i) for i in pg.index]
            q = pg[(pg['v'] - pg['mine']).abs() > 1e5]; z = pg[(pg['pc'] / pg['mypc'] - 1).abs() > .05]; print(side, n, 'days: companies', len(pg), 'net money apart', len(q), 'share of company 5%+ apart', len(z)); print(q.head(20).to_string()); print(z.sort_values('pc', ascending=False).head(12).to_string())
            miss = nn[(nn > 25e5) & ~nn.index.isin(pg.index)]; print(' my net over 25 lakh, not on the page:', len(miss), [(sym.get(i), round(v / 1e7, 2)) for i, v in miss.sort_values(ascending=False).head(25).items()])
    ask('NET BUYING AND SELLING', sells)

    def stakes():
        s = R('sast').copy(); s['d'] = day(s[next(c for c in ('broadcast_date', 'seen_date', 'announced_at', 'date', 'broadcast_ts') if c in s)]); s = s[s['d'] > ref - pd.Timedelta(days=30)]; print(list(s.columns)); a = [c for c in s.columns if 'pct' in c]; print(s[a].describe().to_string())
        x = s.dropna(subset=['pct_before', 'pct_after']) if 'pct_before' in s else s; print(len(s), len(x))
        n = R('company_snapshot') if False else read('artifacts/company_snapshot.parquet'); k = M[M['seen'] > ref - pd.Timedelta(days=90)]; b = k[k['s'].eq(1)].groupby('isin')['value'].sum(); c = k[k['s'].eq(-1)].groupby('isin')['value'].sum(); n = n.set_index('isin'); u = pd.DataFrame({'b': num(n['insider_buy_90d']), 'mb': b.reindex(n.index).fillna(0), 's': num(n['insider_sell_90d']), 'ms': c.reindex(n.index).fillna(0)}); e = u[((u['b'].fillna(0) - u['mb']).abs() > 1e5) | ((u['s'].fillna(0) - u['ms']).abs() > 1e5)]; print('company_snapshot 90-day buys and sales: tested', len(u), 'apart', len(e)); e['sym'] = [sym.get(i) for i in e.index]; print(e.head(25).to_string())
    ask('STAKES, SNAPSHOT', stakes)
