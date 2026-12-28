"""Investor, run 1: what the main pages say now (our page code, on a temp copy), and the raw facts to recompute it from. No names of people."""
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

PRICE = {}
def run(read, keys):
    site(read)
    out = {}
    def load():
        from screens import ctx as C, facts
        out['ctx'] = C.load(); out['facts'] = facts
        x = out['ctx']; print('ref', x.ref, 'trades', len(x.trades), 'eligible', len(x.eligible))
    ask('load', load)
    ctx = out['ctx']; ref = pd.Timestamp(ctx.ref)
    top = {}
    def wk():
        p = out['facts'].this_week(ctx)
        print('from', p['from'], 'to', p['to'], 'counted', p['counted'])
        for tag in ('first', 'look', 'weak', 'stopped'):
            for f in ([p['first']] if tag == 'first' and p['first'] else [] if tag == 'first' else p[tag]):
                top.setdefault(f['isin'], tag); print(tag.upper(), say(f))
        print('CAREFUL')
        for r in p['careful']: print('  ', r['symbol'], r['kind'], r['big'], r.get('pct'), r.get('when'), r.get('kinds'))
        out['week'] = p
    ask('WEEK as the page shows it', wk)
    def ins():
        from screens.plain import evidence as ev, common as c
        d = ev._insiders(ctx, c.key(ctx)); out['ins'] = d
        for k, v in d.items():
            if isinstance(v, pd.DataFrame):
                print('--', k, len(v))
                cols = ['nse_symbol', 'isin', 'promoter_group', 'owner', 'value', 'shares', 'pct_of_company', 'pct_basis', 'days', 'first', 'last', 'trade_from', 'trade_to', 'filings', 'avg_price', 'move', 'other_value', 'before_other_value', 'prior_months', 'split_adjusted']
                print(v[[q for q in cols if q in v]].assign(n=v['people'].map(len) if len(v) else 0).head(45 if k in ('buy', 'month') else 15).to_string(index=False))
            elif k in ('days', 'months'): print(k, [(a, round(b, 1)) for a, b in v])
            else: print(k, v)
        print('HEAD', ev.insiders_head(ctx))
    ask('INSIDERS page', ins)
    def heads():
        from screens.plain import evidence as ev, common as c
        for n in ('funds_head', 'deals_head', 'warnings_head', 'stakes_head', 'foreign_head'):
            if hasattr(ev, n):
                try: print(n, getattr(ev, n)(ctx))
                except Exception as e: print(n, 'ERR', repr(e)[:300])
        d = ev._funds(ctx, c.key(ctx)); print('funds', d['month'], d['net'], [(a, round(b)) for a, b in d['months']])
        for t in ('buy', 'sell', 'new', 'exit'):
            for r in [r for r in d['rows'] if r['tag'] == t][:15]: print(t, r['sym'], r['isin'], r['Net (Rs Cr)'], r['% of company'], r['Houses buying'], r['Houses selling'], r['b'])
        s = ev._stakes(ctx, c.key(ctx)); print('cross', s['cross'], s['up'], s['down'])
        for t in ('down', 'up', 'cross', 'own'):
            for r in [r for r in s['rows'] if r['tag'] == t][:15]: print(t, r['sym'], r['isin'], r['Before, %'], r['After, %'], r['How'], r['Made public'], r['b'])
        w = ev._warnings(ctx, c.key(ctx)); print('n90', w['n90'])
        for t in ('pledge', 'sold', 'new', 'two'):
            for r in [r for r in w['rows'] if r['tag'] == t][:15]: print(t, r['sym'], r['right'], '|', r['a'][:90] if t != 'new' else '', '|', r.get('b'))
        q = ev._deals(ctx, c.key(ctx)); print('deals', q['from'], q['to'], q['who'])
        for t in ('all', 'own', 'split', 'q'):
            for r in [r for r in q['rows'] if r['tag'] == t][:12]: print(t, r['sym'], r['right'], r['a'], r['b'])
    ask('OTHER pages', heads)

    # ---------- my own work from the clean tables
    T = read('clean/current/insider_trades.parquet').copy()
    T['seen'], T['a'], T['b'] = day(T['broadcast_date']), day(T['trade_date_from']), day(T['trade_date_to'])
    for c in ('quantity', 'value', 'price', 'holding_before', 'holding_after', 'pct_of_mcap', 'market_cap'): T[c] = num(T[c])
    T['p'] = pd.factorize(T['person_id'])[0]; T['g'] = T['promoter_group_id'].map(lambda v: isinstance(v, str) and bool(v))
    P = T[T['is_primary'].astype('boolean').fillna(False)]
    names = list(top)
    if 'ins' in out and isinstance(out['ins'].get('buy'), pd.DataFrame) and len(out['ins']['buy']):
        names += [i for i in out['ins']['buy'].sort_values('value', ascending=False)['isin'].tolist() if i not in names]
    names = names[:28]
    out['names'] = names
    def raw():
        x = P[P['isin'].isin(names) & (P['seen'] > ref - pd.Timedelta(days=120)) & ~P['person_role'].isin(['employee'])].sort_values(['nse_symbol', 'seen', 'p'])
        x = x[(x['seen'] > ref - pd.Timedelta(days=31)) | ~x['is_market'].astype(bool) | x['side'].eq('SELL')]
        for r in x.itertuples():
            print('|'.join(str(v) for v in (r.nse_symbol, r.exchange, r.p, r.person_role, 'G' if r.g else '', r.side, r.kind, 'M' if r.is_market else '-', str(r.mode_raw)[:22], str(r.security_type_raw)[:12], int(r.quantity) if r.quantity == r.quantity else None, r.value, round(r.price, 2) if r.price == r.price else None,
                                            r.day_low, r.day_high, r.holding_before, r.holding_after, str(r.a)[:10], str(r.b)[:10], str(r.seen)[:10], 'HELD' if r.needs_review else '', r.flags or '', r.marks or '')))
    ask('RAW filings of the names, 30 days all, 120 days of sales and off-market', raw)
    def dep():
        D = read('clean/current/depository_trades.parquet').copy(); D['d'] = day(D['trade_date']); D['h'] = pd.factorize(D['holder_id'])[0]
        sy = dict(zip(T['isin'], T['nse_symbol']))
        x = D[D['isin'].isin(names) & (D['d'] > ref - pd.Timedelta(days=45))]
        g = x.groupby(['isin', 'h', 'is_promoter', 'side', 'route']).agg(n=('shares', 'size'), shares=('shares', 'sum'), first=('d', 'min'), last=('d', 'max'), pct=('pct_of_company', 'sum'), after=('pct_after', 'last'), grp=('group_pct_after', 'last')).reset_index()
        g.insert(0, 'sym', g['isin'].map(sy)); print(g.drop(columns='isin').to_string(index=False))
    ask('DEPOSITORY rows of the names, 45 days', dep)
    def rest():
        S = pd.concat([read('clean/current/shareholding.parquet').assign(src='n'), read('clean/current/bse_shareholding.parquet').assign(src='b')])
        x = S[S['isin'].isin(names)].sort_values(['isin', 'quarter_end'])
        for i, g in x.groupby('isin'):
            print(g.tail(3)[['src', 'symbol', 'quarter_end', 'total_shares', 'promoter_pct', 'promoter_pledge_pct', 'mf_pct', 'fpi_pct', 'categories_check', 'figures_doubt']].to_string(index=False, header=False))
        S2 = read('artifacts/prices_summary_slim.parquet'); print(S2[S2['isin'].isin(names)].to_string(index=False))
        R = pd.concat([read('clean/current/results.parquet'), read('clean/current/bse_results.parquet')]); 
        z = R[R['isin'].isin(names)].sort_values(['isin', 'consolidated', 'period_end', 'broadcast_at'])
        for (i, c), g in z.groupby(['isin', 'consolidated']):
            for r in g.tail(6).itertuples(): print(r.symbol, str(c)[:5], str(r.period_end)[:10], *(None if num(pd.Series([v])).isna()[0] else round(float(v) / 1e7, 2) for v in (r.quarter_revenue, r.quarter_profit, r.quarter_profit_owners, r.ytd_revenue, r.ytd_profit)), r.superseded, r.ytd_disagrees, r.revenue_basis, str(r.broadcast_at)[:16])
        M = read('clean/current/mf_changes.parquet'); M = M[M['isin'].isin(names) & M['house_kind'].fillna('mf').eq('mf')]
        M = M[M['month'] == M['month'].max()]; print('mf month', M['month'].max())
        sm = read('clean/current/mf_stock_month.parquet'); sm = sm[sm['isin'].isin(names)].sort_values('month').groupby(['isin', 'house_kind']).tail(1)
        ch = M.groupby('isin').agg(up=('change', lambda v: (num(v) > 0).sum()), dn=('change', lambda v: (num(v) < 0).sum()), net=('change', 'sum'), hold=('shares', lambda v: (num(v) > 0).sum()))
        print(sm[['isin', 'name', 'month', 'house_kind', 'all_houses_adding', 'all_houses_cutting', 'all_net', 'all_net_cr', 'all_houses_holding', 'price', 'placed_cr', 'new_issue']].merge(ch.reset_index(), on='isin', how='left').to_string(index=False))
        E = pd.concat([read('clean/current/encumbrances.parquet'), read('clean/current/bse_encumbrances.parquet')]); e = E[E['isin'].isin(names)]
        print(e[['symbol', 'event_type', 'encumbrance_type', 'event_from', 'broadcast_date', 'shares', 'pct_of_company', 'encumbered_pct', 'post_event_holding_pct']].to_string(index=False))
        A = pd.concat([read('clean/current/actions.parquet'), read('clean/current/bse_actions.parquet')]); a = A[A['isin'].isin(names) & A['purpose'].isin(['bonus', 'split', 'rights', 'demerger']) ]
        print(a[['symbol', 'purpose', 'ex_date', 'ratio', 'rights_issue_price']].drop_duplicates().to_string(index=False))
        L = read('clean/current/deals.parquet'); l = L[L['isin'].isin(names) & (day(L['date']) > ref - pd.Timedelta(days=45)) & L['is_primary'].astype(bool)]
        print(l[['nse_symbol', 'exchange', 'date', 'side', 'quantity', 'price', 'pct_of_mcap', 'client_type', 'client_is_promoter', 'client_is_market_maker', 'feeds']].sort_values(['nse_symbol', 'date']).to_string(index=False))
    ask('REST: shareholding, price, results, funds, pledge, actions, deals', rest)
