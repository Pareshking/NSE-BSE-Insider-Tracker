"""Investor, run 5: confirmations. No names of people."""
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


    tot = lambda i: float((hold.get(i) or {}).get('total_shares') or np.nan)
    own_d = DT[DT['is_promoter'].astype('boolean').fillna(False) & DT['route'].eq('market') & DT['isin'].isin(inu)].drop_duplicates(['isin', 'holder_id', 'd', 'side', 'n'])


    def confirm():
        x = D[D['pr'] & (D['d'] > ref - pd.Timedelta(days=365))]; g = x.assign(sn=x['n'] * x['side'].map({'BUY': -1, 'SELL': 1}), sv=x['v'] * x['side'].map({'BUY': -1, 'SELL': 1})).groupby('isin').agg(net=('sn', 'sum'), cr=('sv', 'sum'), last=('d', 'max'), first=('d', 'min')); g['co'] = [v / tot(i) * 100 for i, v in g['net'].items()]; g = g[(g['net'] > 0) & (g['cr'] >= 1e7) & (g['co'] >= .1)]; r = []
        for i, a in g.iterrows():
            if not w.say(facts.one(ctx, i)).startswith('No owner, director'): continue
            z = own_d[own_d['isin'].eq(i) & own_d['side'].eq('SELL') & own_d['d'].between(a['first'] - pd.Timedelta(days=3), a['last'] + pd.Timedelta(days=10))]; dep = z['n'].sum() / tot(i) * 100; q = SH[SH['isin'].eq(i)].sort_values('quarter_end').drop_duplicates('quarter_end'); b, c_ = q[q['quarter_end'] < a['first']]['promoter_pct'], q[q['quarter_end'] >= a['last']]['promoter_pct']; fall = b.iloc[-1] - c_.iloc[0] if len(b) and len(c_) else np.nan
            r.append((sym.get(i), str(a['last'])[:10], round(a['cr'] / 1e7, 1), round(a['co'], 2), round(dep, 2), round(fall, 2), 'both' if dep >= .5 * a['co'] and fall >= .5 * a['co'] else 'depository' if dep >= .5 * a['co'] else 'quarter' if fall >= .5 * a['co'] else 'quarter not in yet' if np.isnan(fall) else 'NOT'))
        o = pd.DataFrame(r, columns=['sym', 'last', 'cr', 'co', 'dep', 'fall', 'confirmed']); print(len(o), 'Cr', o['cr'].sum(), o['confirmed'].value_counts().to_dict(), 'confirmed Cr', o[o['confirmed'].isin(['both', 'depository', 'quarter'])]['cr'].sum()); print(o.sort_values('cr', ascending=False).to_string(index=False))
    ask('NOBODY SOLD, CONFIRMED', confirm)

    def eb():
        i = next(k for k, v in sym.items() if v == 'EBGNG'); f = facts.one(ctx, i); print(w.say(f)); print({k: f.get(k) for k in ('value', 'pct', 'who', 'money_sold', 'before_sold', 'net_seller', 'year_net', 'year_sell')}, [k for k, v in w.bad(f)], week.judge(f)['place'], week.judge(f)['points'], week.judge(f)['weak'])
        print(M[M['isin'].eq(i) & (M['seen'] > ref - pd.Timedelta(days=100))].sort_values('seen')[['seen', 'b', 'p', 'person_role', 'side', 'quantity', 'value', 'holding_before', 'holding_after']].to_string(index=False)); print(D[D['isin'].eq(i) & D['pr']].tail(5)[['d', 'side', 'n', 'price']].to_string(index=False))
        # every 30-day buyer: insiders of the company net sellers over 90 days, and is it said
        o = []
        for j in buyers:
            m = M[M['isin'].eq(j) & (M['seen'] > ref - pd.Timedelta(days=90))]; n = (m['value'] * m['s']).sum()
            if n < 0: g = facts.one(ctx, j); o.append((sym.get(j), round(g['value'] / 1e7, 2), round(n / 1e7, 2), 'Sold before' in dict(w.bad(g)), week.judge(g)['place']))
        print('buyers of 30 days whose insiders sold more in 90 days', len(o), o)
    ask('EBGNG', eb)

    def pl():
        E = pd.concat([R('encumbrances').assign(src='n'), R('bse_encumbrances').assign(src='b')], ignore_index=True); E['pub'] = day(E['broadcast_date']); E['p'] = pd.factorize(E['promoter_id'])[0]
        for sy in ('SILGO', 'THEMISMED', 'RPPINFRA', 'SWANCORP', 'SYMBIOTEC', 'ANNAPURNA', 'AMBUJACEM'):
            i = next((k for k, v in sym.items() if v == sy), None); f = facts.one(ctx, i); print('---', sy, f.get('pledge'), 'unread', f.get('unread')); print(E[E['isin'].eq(i) & (E['pub'] > pd.Timestamp('2026-08-15'))].sort_values('pub').tail(8)[['src', 'p', 'event_type', 'encumbrance_type', 'event_from', 'pub', 'shares', 'pct_of_company', 'encumbered_pct', 'post_event_holding_pct']].to_string(index=False))
        n = [i for i in inu if num(pd.Series([(hold.get(i) or {}).get('promoter_pledge_pct')]))[0] == 0]; print('companies with pledge 0', len(n), 'pages saying "No pledge, watch list or late filing found"', sum('Warnings' in dict(w.good(facts.one(ctx, i))) for i in n))
    ask('PLEDGE CASES', pl)

    def basket():
        H = read('artifacts/price_history.parquet').assign(date=lambda x: pd.to_datetime(x['date'])).pivot(index='date', columns='isin', values='close').sort_index(); p = read('artifacts/basket_positions.parquet'); F = H.ffill(); k = p[p['isin'].isin(H.columns)]; y = np.array([F.at[pd.Timestamp(d), i] for d, i in zip(k['entry_date'], k['isin'])]); x = np.array([F[i].iloc[-1] for i in k['isin']]); d = np.abs((x / y - 1) * 100 - .25 - num(k['ret']).to_numpy()); print('basket positions', len(p), 'tested', len(k), 'over 0.5 point apart', (d > .5).sum())
    ask('BASKET', basket)
