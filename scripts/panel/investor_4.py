"""Investor, run 4: stakes, buyers that hide a sale, the words on the page, the 43 of this week. No names of people."""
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

    def nobody():
        z = own_d[own_d['d'] > ref - pd.Timedelta(days=365)]; g = (z['n'] * z['side'].map({'BUY': -1, 'SELL': 1})).groupby(z['isin']).sum(); g = pd.DataFrame({'co': [v / tot(i) * 100 for i, v in g.items()]}, index=g.index); g = g[g['co'] >= .5]
        g['sym'] = [sym.get(i) for i in g.index]; t = [w.say(facts.one(ctx, i)) for i in g.index]; g['nobody'] = [x.startswith('No owner, director') for x in t]; q = {i: SH[SH['isin'].eq(i)].sort_values('quarter_end').drop_duplicates('quarter_end').tail(5)['promoter_pct'].tolist() for i in g.index}
        g['fell'] = [round(max(q[i][:-1] or [np.nan]) - q[i][-1], 2) if q[i] else np.nan for i in g.index]; k = g[g['nobody']]; print('owners net sold 0.5%+ on the market by the depositories, 12 months:', len(g), 'page says nobody sold:', len(k), 'and the owners share fell 0.5+ points:', (k['fell'] >= .5).sum()); print(k.sort_values('co', ascending=False).head(40).to_string())
        from screens.plain import evidence as ev, common as c
        W, I = ev._warnings(ctx, c.key(ctx)), ev._insider_rows(ctx, c.key(ctx)); ws = {(r['isin'], r['tag']) for r in W['rows']}; ins = {(r['isin'], r['tag']) for r in I}
        for i, sy in sym.items():
            if sy in ('APLAPOLLO', 'IIFLCAPS', 'SANSERA', 'AZAD', 'GLAND', 'SAGILITY', 'MPHASIS', 'ADANIPORTS'):
                f = facts.one(ctx, i); b = dict(w.bad(f)); print(sy, '|', w.say(f).split('. ')[0], '|', b.get('Big sellers'), '| warnings tags', [t for a, t in ws if a == i], '| insiders tags', [t for a, t in ins if a == i])
    ask('NOBODY SOLD', nobody)

    def hides():
        # a company whose insiders are shown as buyers: did an owner sell more in the 90 or 365 days, by deals or the depositories
        out = []
        for i in buyers:
            f = facts.one(ctx, i); r = {'sym': sym.get(i), 'bought_co': f.get('pct')}
            for n in (90, 365):
                z = own_d[own_d['isin'].eq(i) & (own_d['d'] > ref - pd.Timedelta(days=n))]; r[f'dep{n}'] = (z['n'] * z['side'].map({'BUY': -1, 'SELL': 1})).sum() / tot(i) * 100; y = D[D['isin'].eq(i) & D['pr'] & (D['d'] > ref - pd.Timedelta(days=n))]; r[f'deal{n}'] = (y['n'] * y['side'].map({'BUY': -1, 'SELL': 1})).sum() / tot(i) * 100
            m = M[M['isin'].eq(i) & M['s'].eq(-1) & (M['seen'] > ref - pd.Timedelta(days=365))]; r['pit_sold365'] = m['quantity'].sum() / tot(i) * 100; q = SH[SH['isin'].eq(i)].sort_values('quarter_end').drop_duplicates('quarter_end').tail(5)['promoter_pct'].tolist(); r['owners'] = [round(x, 1) for x in q]; r['says'] = '+'.join(k for k in dict(w.bad(f)) if 'old' in k or 'sell' in k); out.append(r)
        o = pd.DataFrame(out); print('buyers of 30 days', len(o)); print(o[(o[['dep90', 'deal90', 'dep365', 'deal365']].max(axis=1) > .3)].sort_values('dep365', ascending=False).to_string(index=False))
        for sy in ('POCL', '544291', 'MGEL'):
            i = next(k for k, v in sym.items() if str(v) == sy); print('---', sy); print(own_d[own_d['isin'].eq(i)].sort_values('d').tail(9)[['d', 'side', 'n', 'pct_before', 'pct_after', 'regulation']].to_string(index=False)); print(D[D['isin'].eq(i) & D['pr']].sort_values('d').tail(6)[['d', 'side', 'n', 'price']].to_string(index=False)); print(T[T['isin'].eq(i) & T['is_primary'].astype('boolean').fillna(False)].sort_values('seen').tail(9)[['seen', 'b', 'p', 'person_role', 'side', 'mode_raw', 'quantity', 'value', 'holding_before', 'holding_after']].to_string(index=False))
    ask('BUYERS THAT HIDE A SALE', hides)

    def stake():
        from screens.plain import evidence as ev, common as c
        d = ev._stakes(ctx, c.key(ctx)); r = [x for x in d['rows'] if x['tag'] in ('up', 'down')]; print('rows', len(r), 'up', d['up'], 'down', d['down'])
        z = DT[DT['d'] > ref - pd.Timedelta(days=60)]; ok = bad = no = 0; ex = []
        for x in r:
            y = z[z['isin'].eq(x['isin'])]; a, b = num(y['pct_after']), num(y['pct_before']); g = num(y['group_pct_after']); A, B = float(x['After, %']), float(x['Before, %'])
            if y.empty: no += 1; continue
            hit = ((a - A).abs() < .15) | ((g - A).abs() < .15); same = y['side'].eq('BUY' if A > B else 'SELL')
            if (hit & same).any(): ok += 1
            else: bad += 1; ex.append((x['sym'], B, A, str(x['date'])[:10], str(x.get('How'))[:25], [(str(e.d)[:10], e.side, e.route, e.pct_before, e.pct_after, e.group_pct_after) for e in y.itertuples()][:4]))
        print('against the depositories: agrees', ok, 'differs', bad, 'company not there', no); [print(e) for e in ex[:35]]
        # levels crossed with the holder at zero before or after; and the same stake counted twice
        k = pd.DataFrame(r); print('same company and same before/after within 0.3:', sum(1 for i, g in k.groupby('isin') if len(g) > 1 and (g['After, %'].round(0).duplicated() & g['Before, %'].round(0).duplicated()).any()))
        lot = [(x['sym'], x['Before, %'], x['After, %']) for x in r if x['Before, %'] < -.05 or x['After, %'] < 0 or x['After, %'] > 100]; print('impossible stakes', lot[:10])
    ask('STAKES', stake)

    def words():
        from screens.plain import evidence as ev, common as c
        W = facts._week(ctx, str(ctx.ref)); print(list(W) if isinstance(W, dict) else type(W))
        for sy in ('GANDHAR', 'PKTEA', 'SINCLAIR', 'AURUM', 'HMT', 'MGEL', 'VARMORA', 'KRONOX', '543920'):
            i = next((k for k, v in sym.items() if str(v) == sy), None)
            if not i: continue
            f = facts.one(ctx, i); print('---', sy, 'points', week.checks(f), 'owners pct', f.get('owners_pct'), 'mcap', f.get('mcap'), 'years', w.years(f)); print('  bad', [(k, v) for k, v in w.bad(f) if k not in ('Same two sides', 'Owners sold')]); print('  good', w.good(f))
            for n in ('verdict', 'judge', 'weak'):
                if hasattr(week, n):
                    try: print('  ', n, getattr(week, n)(f))
                    except Exception as e: print('  ', n, type(e).__name__)
        # my own count of distinct buyers against the page's words
        n = 0; off = []; num_ = {'A': 1, 'An': 1, 'Two': 2, 'Three': 3, 'Four': 4, 'Five': 5, 'Six': 6, 'Seven': 7, 'Eight': 8, 'Nine': 9, 'Ten': 10}
        for i in buyers:
            f = facts.one(ctx, i); m = M30[M30['isin'].eq(i) & M30['s'].eq(1)]; mine = m['p'].nunique(); y = num_.get(str(f.get('who')).split(' ')[0])
            if y is None: continue
            n += 1
            if y != mine: off.append((sym.get(i), y, mine, sorted(m['person_role'].unique())))
        print('number of buyers in words: tested', n, 'apart', len(off), off[:25])
        # paid against today: my own average and move
        t = 0; o = []
        for i in buyers:
            f = facts.one(ctx, i); m = M30[M30['isin'].eq(i) & M30['s'].eq(1)]; a = m['value'].sum() / m['quantity'].sum()
            if f.get('move') is None: continue
            t += 1; mv = (f['close'] / a - 1) * 100
            if abs(mv - f['move']) > 1.5: o.append((sym.get(i), round(f['move'], 1), round(mv, 1), m['p'].nunique()))
        print('price paid against today: tested', t, 'over 1.5 points apart', len(o), o[:25])
    ask('WORDS', words)

    def basket():
        H = read('artifacts/price_history.parquet').assign(date=lambda x: pd.to_datetime(x['date'])).pivot(index='date', columns='isin', values='close').sort_index(); p = read('artifacts/basket_positions.parquet'); v = read('artifacts/basket_nav.parquet'); print(len(p), p['status'].value_counts().to_dict(), v.tail(1).to_string()); F = H.ffill(); e = pd.to_datetime(p['entry_date']); x = pd.Series([F.iloc[-1].get(i, np.nan) if s == 'open' else F.at[pd.Timestamp(q), i] for i, s, q in zip(p['isin'], p['status'], p['exit_date'])]); y = pd.Series([H.at[d, i] for d, i in zip(e, p['isin'])]); print('basket positions over 0.5 point apart', (((x / y - 1) * 100 - .25 - p['ret'].reset_index(drop=True)).abs() > .5).sum())
    ask('BASKET', basket)
