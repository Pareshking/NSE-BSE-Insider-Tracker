"""The site's own tables set side by side: every place where two of them say different things about the same event (1 Jan 2027).

Vedanta Aluminium, 1 January 2027: `buybacks` had the offer open from 1 to 7 January and `coming_offers` called it over, and nothing
noticed. Each check here takes two tables that describe one thing and returns the rows where they cannot both be right, or where one
has an event the other should have and does not. Pure functions on the clean tables: no fetching, nothing written, nothing mended.

A row: `check`, `isin`, `symbol`, `day`, `first` and `second` (what each table says), `kind`: 'differs' (both speak, and disagree) or
'missing' (one is silent). Never a person's name: the results are printed in public logs.
"""
from __future__ import annotations

import pandas as pd

COLUMNS = ['check', 'kind', 'isin', 'symbol', 'day', 'first', 'second']
CHECKS: dict = {}


def check(fn):
    CHECKS[fn.__name__] = fn
    return fn


def _n(x):
    return pd.to_numeric(x, errors='coerce')


def _d(x):
    x = pd.Series(x)
    if str(x.dtype).startswith('datetime64'):
        t = x
    else:
        t = pd.to_datetime(x.astype('string').str.slice(0, 19), errors='coerce', format='mixed')
    return (t.dt.tz_localize(None) if getattr(t.dt, 'tz', None) is not None else t).dt.normalize()


def _yes(x):
    return x.astype('boolean').fillna(False).astype(bool)


def _rows(x: pd.DataFrame, kind: str, first, second, day) -> pd.DataFrame:
    if x.empty:
        return pd.DataFrame(columns=COLUMNS[1:])
    return pd.DataFrame({'kind': kind, 'isin': x['isin'].values, 'symbol': x['symbol'].values if 'symbol' in x else None, 'day': pd.to_datetime(x[day]).values,
                         'first': [first(r) for r in x.to_dict('records')], 'second': [second(r) for r in x.to_dict('records')]})


def _day(v) -> str:
    return '-' if v is None or pd.isna(v) else f'{pd.Timestamp(v):%d %b %Y}'


def _join(parts) -> pd.DataFrame:
    parts = [p for p in parts if len(p)]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COLUMNS[1:])


def _differ(m: pd.DataFrame, a: str, b: str, label: str, day: str, tol: float = 0.0) -> pd.DataFrame:
    """Rows of `m` whose columns a and b both have a value and disagree (a figure: by more than `tol` of the larger)."""
    if str(m[a].dtype).startswith('datetime') or str(m[b].dtype).startswith('datetime'):
        bad, show = m[a].notna() & m[b].notna() & m[a].ne(m[b]), _day
    else:
        x, y = _n(m[a]), _n(m[b])
        bad, show = x.notna() & y.notna() & ((x - y).abs() > tol * pd.concat([x.abs(), y.abs()], axis=1).max(axis=1) + 1e-9), lambda v: f'{float(v):g}'
    return _rows(m[bad], 'differs', lambda r: f'{label} {show(r[a])}', lambda r: f'{label} {show(r[b])}', day)


# ---- offers ----------------------------------------------------------------------------------------------------------------------

def _windows(t) -> pd.DataFrame:
    """Every tender buyback's window and price, from `buybacks`."""
    b = t('buybacks')
    b = b[b['route'].eq('tender offer') & b['isin'].notna()]
    return b.assign(_o=_d(b['offer_open']).values, _c=_d(b['offer_close']).values, _r=_d(b['record_date']).values)


@check
def offer_state_and_window(t, today):
    """A buyback by tender: its state in `coming_offers` against the days it is open in `buybacks`."""
    c, b = t('coming_offers'), _windows(t).dropna(subset=['_o', '_c'])
    c = c[c['kind'].eq('buyback') & ~c['route'].eq('market')].assign(_a=lambda d: _d(d['announced_on']))
    m = c.merge(b[['isin', '_o', '_c', '_r', 'offer_price']], on='isin')
    m = m[(m['_o'] >= m['_a']) & (m['_o'] <= m['_a'] + pd.Timedelta(days=120))]
    m['day'] = m['_o']
    open_now, done = (m['_o'] <= today) & (m['_c'] >= today), m['_c'] < today
    bad = open_now & ~m['state'].eq('hand_in') | done & m['state'].isin(('coming', 'hand_in')) | (m['_o'] > today) & m['state'].isin(('over', 'dropped'))
    say = lambda r: f'open {_day(r["_o"])} to {_day(r["_c"])}'  # noqa: E731
    m = m.assign(_r1=_d(m['record_date']).values)
    return _join([_rows(m[bad], 'differs', lambda r: f'state {r["state"]}', say, 'day'), _differ(m, 'price', 'offer_price', 'price', 'day', .001), _differ(m, '_r1', '_r', 'record date', 'day')])


@check
def offers_without_an_announcement(t, today):
    """A tender buyback in `buybacks` or `tenders` opened within 90 days that `coming_offers` never had, and the other way round."""
    c = t('coming_offers')
    c = c[c['kind'].eq('buyback')].assign(_a=lambda d: _d(d['announced_on']), _r=lambda d: _d(d['record_date']))
    b = _windows(t)
    b = b[(b['_o'] >= today - pd.Timedelta(days=90)) & (b['_o'] <= today)]
    lost = b[~b['isin'].isin(c['isin'])]
    told = c[c['_r'].notna() & (c['_r'] < today - pd.Timedelta(days=14)) & ~c['route'].eq('market') & ~c['state'].eq('dropped') & ~c['isin'].isin(_windows(t)['isin'])]
    return _join([_rows(lost, 'missing', lambda r: 'not in coming_offers', lambda r: f'open {_day(r["_o"])} to {_day(r["_c"])}', '_o'),
                  _rows(told, 'missing', lambda r: f'record date {_day(r["_r"])}', lambda r: 'not in buybacks', '_r')])


@check
def tenders_and_buybacks(t, today):
    """NSE's own list of offers against `buybacks`: price and days."""
    a = t('tenders')
    a = a[a['offer_type'].eq('buyback') & a['isin'].notna()].assign(_o1=lambda d: _d(d['offer_open']), _c1=lambda d: _d(d['offer_close']))
    a = a[a['_o1'] >= pd.Timestamp('2025-10-08')]
    b = _windows(t)
    m = a.merge(b[['isin', '_o', '_c', 'offer_price']].rename(columns={'offer_price': 'price_b'}), on='isin', how='left')
    near = m[m['_o'].isna() | ((m['_o1'] - m['_o']).abs() <= pd.Timedelta(days=30))]
    gone = a[~a['event_id'].isin(near.loc[near['_o'].notna(), 'event_id'])]
    near = near[near['_o'].notna()]
    return _join([_rows(gone, 'missing', lambda r: f'open {_day(r["_o1"])}', lambda r: 'not in buybacks', '_o1'), _differ(near, '_o1', '_o', 'opens', '_o1'), _differ(near, '_c1', '_c', 'closes', '_o1'), _differ(near, 'offer_price', 'price_b', 'price', '_o1', .001)])


@check
def takeover_offers_and_nses_list(t, today):
    """A takeover offer read from the filings against NSE's own list, which has it from the day it opens: the price, the days, and one we missed."""
    c, n = t('takeover_offers'), t('tenders')
    if 'opens' not in c:
        return _join([])
    n = n[n['offer_type'].eq('takeover') & n['isin'].notna()].assign(_o1=lambda d: _d(d['offer_open']), _c1=lambda d: _d(d['offer_close'])).rename(columns={'offer_price': 'price_n'})
    n = n[n['_c1'] >= today - pd.Timedelta(days=60)]
    c = c.assign(_o=lambda d: _d(d['opens']), _c=lambda d: _d(d['closes']))
    m = n[['isin', 'symbol', '_o1', '_c1', 'price_n']].merge(c[['isin', '_o', '_c', 'price', 'dates_firm']], on='isin')
    lost, firm = n[~n['isin'].isin(c['isin'])], m[m['dates_firm'].astype('boolean').fillna(False).astype(bool) & ((m['_o'] - m['_o1']).abs() <= pd.Timedelta(days=60))]
    return _join([_rows(lost, 'missing', lambda r: 'not in takeover_offers', lambda r: f'open {_day(r["_o1"])} to {_day(r["_c1"])}', '_o1'),
                  _differ(m, 'price', 'price_n', 'price', '_o1', .001), _differ(firm, '_o', '_o1', 'opens', '_o1'), _differ(firm, '_c', '_c1', 'closes', '_o1')])


@check
def share_sales_to_institutions(t, today):
    """A QIP read from the filings against the exchange's record of it: the price paid, and one that is still 'open' after its allotment."""
    c, q = t('coming_offers'), t('qip')
    c = c[c['kind'].eq('qip')].assign(_a=lambda d: _d(d['announced_on']))
    q = q[q['isin'].notna()].assign(_al=lambda d: _d(d['allotment_date']), paid=lambda d: _n(d['issue_price'])).dropna(subset=['_al']).drop_duplicates(['isin', '_al', 'paid'])
    m = c.merge(q[['isin', '_al', 'paid']], on='isin')
    m = m[(m['_al'] >= m['_a']) & (m['_al'] <= m['_a'] + pd.Timedelta(days=20))]
    still = m[m['state'].eq('open') & (m['_al'] <= today)]
    old = c[c['state'].eq('over') & (c['_a'] <= today - pd.Timedelta(days=30)) & ~c['offer_id'].isin(m['offer_id'])]
    new = q[(q['_al'] >= today - pd.Timedelta(days=90)) & ~q['isin'].isin(c['isin'])]
    return _join([_rows(still, 'differs', lambda r: 'open', lambda r: f'allotted {_day(r["_al"])}', '_al'), _differ(m, 'issue_price', 'paid', 'price', '_al', .002),
                  _rows(old, 'missing', lambda r: f'opened {_day(r["_a"])}', lambda r: 'no allotment in qip', '_a'), _rows(new, 'missing', lambda r: 'not in coming_offers', lambda r: f'allotted {_day(r["_al"])}', '_al')])


# ---- dividends, splits, rights, meetings -----------------------------------------------------------------------------------------

@check
def actions_on_both_exchanges(t, today):
    """One dividend, split or bonus on NSE's list and on BSE's: its day, its amount, its ratio."""
    key = ['isin', 'purpose']
    a = pd.concat([t('actions'), t('coming_actions')], ignore_index=True)
    b = pd.concat([t('bse_actions'), t('bse_coming_actions')], ignore_index=True)
    a, b = (x[x['isin'].notna() & x['ex_date'].notna()].assign(_x=lambda d: _d(d['ex_date'])).drop_duplicates([*key, '_x', 'dividend_per_share', 'ratio', 'subject']) for x in (a, b))
    b = b[b['_x'] >= pd.Timestamp('2025-10-08')]
    a = a[a['_x'] >= pd.Timestamp('2025-10-01')]
    m = a.merge(b, on=key, suffixes=('', '_b'))
    m = m[(m['_x'] - m['_x_b']).abs() <= pd.Timedelta(days=10)].copy()
    m['gap'] = (m['_x'] - m['_x_b']).abs()
    same = m[m['gap'].eq(pd.Timedelta(0))]
    # two dividends on one day are paired by amount: only a day's whole total is compared
    tot = lambda x, c: x.assign(_v=_n(x['dividend_per_share']), _s=x['subject'].astype(str)).drop_duplicates([*key, '_x', '_v', '_s']).groupby([*key, '_x'])['_v'].sum(min_count=1).rename(c)  # noqa: E731
    d = pd.concat([tot(a, 'one'), tot(b, 'two')], axis=1, join='inner').reset_index()
    d['symbol'] = d['isin'].map(a.drop_duplicates('isin').set_index('isin')['symbol'])
    days = set(zip(same['isin'], same['purpose'], same['_x']))
    moved = m[[(i, p, x) not in days for i, p, x in zip(m['isin'], m['purpose'], m['_x'])] & m['gap'].gt(pd.Timedelta(0))].drop_duplicates([*key, '_x'])
    r = same[same['purpose'].isin(('split', 'bonus')) & same['ratio'].notna() & same['ratio_b'].notna()]
    r = r[r['ratio'].astype(str).str.replace(' ', '') != r['ratio_b'].astype(str).str.replace(' ', '')]
    return _join([_differ(d, 'one', 'two', 'dividend', '_x', .001), _rows(moved, 'differs', lambda r: f'{r["purpose"]} {_day(r["_x"])}', lambda r: f'{r["purpose"]} {_day(r["_x_b"])}', '_x'),
                  _rows(r, 'differs', lambda r: f'{r["purpose"]} {r["ratio"]}', lambda r: f'{r["purpose"]} {r["ratio_b"]}', '_x')])


@check
def actions_on_one_exchange_only(t, today):
    """A dividend, split or bonus on one exchange's list, of a company on both, that the other never lists."""
    sec = t('securities')
    both = set(sec.loc[sec['nse_symbol'].notna() & sec['bse_code'].notna(), 'isin']) & set(t('universe').query('in_universe == True')['isin'])
    kinds = ('dividend', 'split', 'bonus')
    a = pd.concat([t('actions'), t('coming_actions')], ignore_index=True)
    b = pd.concat([t('bse_actions'), t('bse_coming_actions')], ignore_index=True)
    a, b = (x[x['isin'].isin(both) & x['purpose'].isin(kinds)].assign(_x=lambda d: _d(d['ex_date'])).drop_duplicates(['isin', 'purpose', '_x']) for x in (a, b))
    lo = max(a['_x'].min(), b['_x'].min(), pd.Timestamp('2025-10-08')) if len(a) and len(b) else today
    hi = min(a['_x'].max(), b['_x'].max()) if len(a) and len(b) else today
    def alone(x, y):
        m = x.reset_index(drop=True).reset_index().merge(y[['isin', 'purpose', '_x']], on=['isin', 'purpose'], suffixes=('', '_y'))
        hit = set(m.loc[(m['_x'] - m['_x_y']).abs() <= pd.Timedelta(days=10), 'index'])
        x = x.reset_index(drop=True)
        return x[~x.index.isin(hit) & x['_x'].between(lo, hi)]
    return _join([_rows(alone(a, b), 'missing', lambda r: f'{r["purpose"]} {_day(r["_x"])}', lambda r: 'not on BSE’s list', '_x'), _rows(alone(b, a), 'missing', lambda r: 'not on NSE’s list', lambda r: f'{r["purpose"]} {_day(r["_x"])}', '_x')])


@check
def ahead_and_past(t, today):
    """An event in the list of those still ahead whose day has passed, or one ahead that sits with the past ones."""
    out = []
    for name in ('coming_actions', 'bse_coming_actions'):
        x = t(name).assign(_x=lambda d: _d(d['ex_date']))
        out.append(_rows(x[x['_x'] < today], 'differs', lambda r, n=name: f'ahead in {n}', lambda r: f'its day was {_day(r["_x"])}', '_x'))
    for name in ('actions', 'bse_actions'):
        x = t(name).assign(_x=lambda d: _d(d['ex_date']))
        out.append(_rows(x[x['_x'] > today], 'differs', lambda r, n=name: f'past in {n}', lambda r: f'its day is {_day(r["_x"])}', '_x'))
    return _join(out)


@check
def rights_and_their_record_dates(t, today):
    """A rights issue's record date and price in `rights` against the exchange's corporate actions."""
    r = t('rights')
    r = r[r['isin'].notna()].assign(_r=lambda d: _d(d['record_date'])).dropna(subset=['_r']).sort_values('_r').drop_duplicates(['isin', '_r'], keep='last')
    a = pd.concat([t('actions'), t('coming_actions')], ignore_index=True)
    a = a[a['purpose'].eq('rights')].assign(_x=lambda d: _d(d['record_date']).fillna(_d(d['ex_date'])))
    m = r.merge(a[['isin', '_x', 'ratio', 'rights_issue_price']].rename(columns={'ratio': 'ratio_a'}), on='isin', how='left')
    near = m[m['_x'].notna() & ((m['_r'] - m['_x']).abs() <= pd.Timedelta(days=45))]
    lone = r[(r['_r'] >= pd.Timestamp('2025-10-08')) & (r['_r'] <= today) & ~r['event_id'].isin(near['event_id'])]
    near = near.assign(price_r=_n(near['offer_price']), price_a=_n(near['rights_issue_price']))
    a = a[(a['_x'] >= pd.Timestamp('2025-10-08')) & (a['_x'] <= today - pd.Timedelta(days=45))]   # an issue is allotted within weeks of its record date
    k = a.reset_index(drop=True).reset_index().merge(r[['isin', '_r']], on='isin')
    a = a.reset_index(drop=True)
    gone = a[~a.index.isin(k.loc[(k['_r'] - k['_x']).abs() <= pd.Timedelta(days=45), 'index'])]
    return _join([_rows(gone, 'missing', lambda r: 'not in rights', lambda r: f'record date {_day(r["_x"])}', '_x'), _differ(near, '_r', '_x', 'record date', '_r'), _differ(near, 'price_r', 'price_a', 'price', '_r', .005), _rows(lone, 'missing', lambda r: f'record date {_day(r["_r"])}', lambda r: 'not in actions', '_r')])


@check
def results_promised_and_filed(t, today):
    """A board met to approve results and no result is in our tables five days later."""
    m = t('meetings')
    m = m[_yes(m['results']) & m['isin'].notna()].assign(_m=lambda d: _d(d['meeting_date'])).drop_duplicates(['isin', '_m'])
    m = m[(m['_m'] >= today - pd.Timedelta(days=120)) & (m['_m'] <= today - pd.Timedelta(days=5))]
    got = pd.concat([t('results')[['isin', 'broadcast_date']], t('bse_results')[['isin', 'broadcast_date']], t('bse_results_filed')[['isin', 'broadcast_date']]], ignore_index=True).assign(_b=lambda d: _d(d['broadcast_date'])).dropna()
    num = pd.concat([t('results')[['isin', 'broadcast_date']], t('bse_results')[['isin', 'broadcast_date']]], ignore_index=True).assign(_b=lambda d: _d(d['broadcast_date'])).dropna()
    def has(y):
        x = m.reset_index(drop=True).reset_index().merge(y[['isin', '_b']], on='isin')
        return set(x.loc[(x['_b'] >= x['_m'] - pd.Timedelta(days=1)) & (x['_b'] <= x['_m'] + pd.Timedelta(days=45)), 'index'])
    m = m.reset_index(drop=True)
    any_, fig = has(got), has(num)
    none = m[~m.index.isin(any_ | fig)]
    word = m[m.index.isin(any_ - fig)]
    return _join([_rows(none, 'missing', lambda r: f'board met {_day(r["_m"])}', lambda r: 'no result filed', '_m'), _rows(word, 'missing', lambda r: f'board met {_day(r["_m"])}', lambda r: 'filed at BSE, its figures not read', '_m')])


# ---- who bought, who sold --------------------------------------------------------------------------------------------------------

def _trades(t) -> pd.DataFrame:
    x = t('insider_trades')
    return x[_yes(x['is_primary']) & x['isin'].notna()].assign(_t=lambda d: _d(d['trade_date_to']), _q=lambda d: _n(d['quantity']))


@check
def owners_trades_and_the_depositories(t, today):
    """An owner's trade in the market as the insider list has it, against the depositories' own record: the side, and trades one lacks.
    Both are complete some days after the trade: only trades 15 days old or more are compared, by company and month, then by day."""
    a = _trades(t)
    a = a[_yes(a['is_market']) & a['person_role'].astype(str).str.contains('promoter', case=False) & a['side'].isin(('BUY', 'SELL'))]
    b = t('depository_trades')
    b = b[_yes(b['is_promoter']) & b['isin'].notna()].assign(_t=lambda d: _d(d['trade_date']), _q=lambda d: _n(d['shares']))
    lo, hi = max(a['_t'].min(), b['_t'].min()), today - pd.Timedelta(days=15)
    big = .1   # per cent of the company: smaller ones are below what the site calls out
    out = []
    route = b['route'].astype(str).str.lower()
    for side in ('BUY', 'SELL'):
        x = a[a['side'].eq(side) & a['_t'].between(lo, hi)].groupby(['isin', '_t'], as_index=False).agg(q=('_q', 'sum'), symbol=('symbol', 'first'), p=('pct_of_mcap', 'sum'))
        y = b[b['side'].astype(str).str.upper().str.startswith(side[0]) & b['_t'].between(lo, hi)]
        # any route: the depository's word for the route can differ from the filing's
        m = x[x['p'].ge(big)].reset_index(drop=True).reset_index().merge(y[['isin', '_t', '_q']].rename(columns={'_t': '_t2'}), on='isin', how='left')
        near = m[(m['_t'] - m['_t2']).abs() <= pd.Timedelta(days=7)].groupby('index')['_q'].sum()
        x = x[x['p'].ge(big)].reset_index(drop=True)
        x['got'] = x.index.map(near).fillna(0.0)
        out.append(_rows(x[x['got'] < .5 * x['q']], 'missing', lambda r, s=side: f'{s} {r["q"]:,.0f} ({r["p"]:.2f}%)', lambda r: f'depositories within 7 days: {r["got"]:,.0f}', '_t'))
        mk = y[route.reindex(y.index).str.contains('market') & ~route.reindex(y.index).str.contains('off')]
        # an owner buying what another owner sells is no trade with the market (Sudarshan Colorants, 17 Dec 2026)
        other = b[~b['side'].astype(str).str.upper().str.startswith(side[0])].groupby(['isin', '_t'])['_q'].sum()
        mine_ = mk.groupby(['isin', '_t'])['_q'].sum()
        inside = {k for k, v in mine_.items() if other.get(k, 0) >= .5 * v}
        mk = mk[[k not in inside for k in zip(mk['isin'], mk['_t'])]]
        z = mk.groupby(['isin', '_t'], as_index=False).agg(q=('_q', 'sum'), symbol=('symbol', 'first'), p=('pct_of_company', lambda v: _n(v).sum()))
        z = z[z['p'].ge(big)].reset_index(drop=True)
        ours = pd.concat([a.loc[a['side'].eq(side), ['isin', '_t', '_q']], _deals(t, side), _sast(t, side)], ignore_index=True).rename(columns={'_t': '_t2', '_q': '_o'})
        m = z.reset_index().merge(ours, on='isin', how='left')
        near = m[(m['_t'] - m['_t2']).abs() <= pd.Timedelta(days=7)].groupby('index')['_o'].sum()
        z['got'] = z.index.map(near).fillna(0.0)
        out.append(_rows(z[z['got'] < .5 * z['q']], 'missing', lambda r: f'insider list, large deals, takeover lists within 7 days: {r["got"]:,.0f}', lambda r, s=side: f'depositories: {s} {r["q"]:,.0f} ({r["p"]:.2f}%)', '_t'))
    got = _join(out)
    return got


def _deals(t, side) -> pd.DataFrame:
    d = t('deals')
    d = d[_yes(d['is_primary']) & _yes(d['client_is_promoter']) & d['side'].eq(side)]
    return d.assign(_t=_d(d['date']), _q=_n(d['quantity']))[['isin', '_t', '_q']]


def _sast(t, side) -> pd.DataFrame:
    x = pd.concat([t('sast'), t('bse_sast')], ignore_index=True)
    x = x[_yes(x['is_promoter']) & x['action_type'].eq('Acquisition' if side == 'BUY' else 'Disposal')]
    return x.assign(_t=_d(x['trade_date_to']), _q=_n(x['shares_traded']))[['isin', '_t', '_q']]


@check
def owners_in_large_deals(t, today):
    """An owner in the exchange's large deals with no filing of theirs, and the same company's filing with the other side that day."""
    d = t('deals')
    d = d[_yes(d['is_primary']) & _yes(d['client_is_promoter']) & d['isin'].notna()].assign(_t=lambda z: _d(z['date']), _q=lambda z: _n(z['quantity']), _p=lambda z: _n(z['pct_of_mcap']))
    g = d.groupby(['isin', '_t', 'side'], as_index=False).agg(q=('_q', 'sum'), p=('_p', 'sum'), symbol=('symbol', 'first'))
    g = g[(g['_t'] <= today - pd.Timedelta(days=15)) & g['p'].ge(.1)].reset_index(drop=True)
    tr = _trades(t)
    dep = t('depository_trades')
    dep = dep.assign(_t=_d(dep['trade_date']).values, side=dep['side'].astype(str).str.upper().str[:1].map({'B': 'BUY', 'S': 'SELL'}))
    sa = pd.concat([_sast(t, s).assign(side=s) for s in ('BUY', 'SELL')], ignore_index=True)
    f = pd.concat([tr[['isin', '_t', 'side']], dep[['isin', '_t', 'side']], sa[['isin', '_t', 'side']]], ignore_index=True).rename(columns={'_t': '_t2'}).drop_duplicates()
    m = g.reset_index().merge(f, on=['isin', 'side'])
    hit = set(m.loc[(m['_t'] - m['_t2']).abs() <= pd.Timedelta(days=7), 'index'])
    return _rows(g[~g.index.isin(hit)], 'missing', lambda r: f'large deal: owner {r["side"]} {r["q"]:,.0f} ({r["p"]:.2f}%)', lambda r: 'no filing by any owner', '_t')


# ---- pledges and holdings --------------------------------------------------------------------------------------------------------

@check
def pledges_and_the_quarters_filing(t, today):
    """The shares pledged after the last pledge filing before a quarter's end, against what the company filed for that quarter."""
    e = pd.concat([t('encumbrances'), t('bse_encumbrances')], ignore_index=True)
    e = e[e['isin'].notna()].assign(_e=lambda d: _d(d['event_to']).fillna(_d(d['event_from'])))
    s = pd.concat([t('shareholding'), t('bse_shareholding')], ignore_index=True)
    s = s[s['isin'].notna()].assign(_q=lambda d: _d(d['quarter_end'])).sort_values('_q').drop_duplicates('isin', keep='last')
    first = e.groupby('isin')['_e'].min()
    s = s.assign(_s=_n(s['promoter_encumbered_shares']).fillna(_n(s['promoter_pledged_shares'])), _total=_n(s['total_shares']))
    made = e[e['event_type'].eq('Creation')].assign(_n=lambda d: _n(d['shares']))
    made = made[made['_e'] >= today - pd.Timedelta(days=270)].groupby('isin').agg(n=('_n', 'sum'), last=('_e', 'max'), symbol=('symbol', 'last'))
    m = s.merge(made, left_on='isin', right_index=True, suffixes=('', '_p'))
    m = m[(m['last'] <= m['_q'] - pd.Timedelta(days=7)) & (m['last'] >= m['_q'] - pd.Timedelta(days=90)) & m['n'].div(m['_total']).ge(.005)]
    freed = e[e['event_type'].isin(('Release', 'Invocation'))].groupby('isin')['_e'].max()
    m = m[~(m['isin'].map(freed) >= m['last'])]
    m = m[m['isin'].map(first).notna() & m['_s'].fillna(0).eq(0)]
    return _rows(m, 'differs', lambda r: f'pledged {r["n"]:,.0f} by {_day(r["last"])}, none released', lambda r: f'quarter {_day(r["_q"])}: no shares pledged', 'last')


@check
def holders_and_the_category_totals(t, today):
    """One public holder's share against the whole public share of the same filing; an owner listed among the public holders too."""
    s = pd.concat([t('shareholding'), t('bse_shareholding')], ignore_index=True).drop_duplicates(['isin', 'quarter_end'], keep='first')
    h = pd.concat([t('public_holders'), t('bse_public_holders')], ignore_index=True)
    last = h.assign(_q=_d(h['quarter_end']).values).sort_values('_q')
    last = last[last['_q'].eq(last.groupby('isin')['_q'].transform('max'))]
    g = last.groupby(['isin', 'quarter_end'], as_index=False).agg(p=('pct_of_company', lambda v: _n(v).sum()), symbol=('symbol', 'first'))
    m = g.merge(s[['isin', 'quarter_end', 'public_holding_pct']], on=['isin', 'quarter_end'])
    m['day'] = _d(m['quarter_end']).values
    return _rows(m[m['p'] > _n(m['public_holding_pct']) + 1], 'differs', lambda r: f'holders over 1% add to {r["p"]:.1f}%', lambda r: f'the public holds {float(r["public_holding_pct"]):.1f}%', 'day')


@check
def new_shares_and_the_share_count(t, today):
    """Shares allotted (chosen buyers, institutions) a full quarter ago that the company's share count never shows."""
    s = pd.concat([t('shareholding'), t('bse_shareholding')], ignore_index=True)
    s = s[s['isin'].notna()].assign(_q=lambda d: _d(d['quarter_end']), _n=lambda d: _n(d['total_shares'])).dropna(subset=['_n']).sort_values('_q').drop_duplicates(['isin', '_q'], keep='last')
    p = pd.concat([t('preferential').assign(src='chosen buyers'), t('qip').assign(src='institutions')], ignore_index=True)
    p = p[p['stage'].eq('listing') & p['isin'].notna()].assign(_a=lambda d: _d(d['allotment_date']), _sh=lambda d: _n(d['shares_allotted'])).dropna(subset=['_a', '_sh']).drop_duplicates(['isin', '_a', '_sh'])
    out = []
    for r in p.to_dict('records'):
        x = s[s['isin'].eq(r['isin'])]
        before, after = x[x['_q'] < r['_a']], x[x['_q'] >= r['_a']]
        if before.empty or after.empty:
            continue
        b, a = before['_n'].iloc[-1], after['_n'].iloc[0]
        if r['_sh'] / b > .01 and a - b < .5 * r['_sh']:
            out.append({**r, 'day': r['_a'], 'b': b, 'a': a, 'q': after['_q'].iloc[0]})
    return _rows(pd.DataFrame(out, columns=[*p.columns, 'day', 'b', 'a', 'q']), 'differs', lambda r: f'{r["_sh"]:,.0f} new shares to {r["src"]}', lambda r: f'share count {r["b"]:,.0f}, then {r["a"]:,.0f} on {_day(r["q"])}', 'day')


# ---- the company itself ----------------------------------------------------------------------------------------------------------

@check
def one_company_one_name_and_symbol(t, today):
    """A symbol that stands for two companies, or an ISIN under two symbols, across every table."""
    sec = t('securities').dropna(subset=['isin', 'nse_symbol']).drop_duplicates('isin').set_index('isin')['nse_symbol']
    out = []
    for name in ('insider_trades', 'deals', 'sast', 'actions', 'coming_actions', 'meetings', 'preferential', 'rights', 'qip', 'shareholding', 'results', 'encumbrances', 'tenders', 'buybacks', 'coming_offers', 'takeover_offers', 'holder_offers', 'filed_stakes', 'filed_pledges', 'depository_trades'):
        x = t(name)
        col = 'nse_symbol' if 'nse_symbol' in x else 'symbol'
        x = x[x['isin'].notna() & x[col].notna()][['isin', col]].drop_duplicates()
        x = x[~x[col].astype(str).str.isdigit()].assign(now=lambda d: d['isin'].map(sec), symbol=lambda d: d[col], day=today, tab=name)
        out.append(_rows(x[x['now'].notna() & x['now'].ne(x[col])], 'differs', lambda r: f'{r["tab"]}: {r["symbol"]}', lambda r: f'today {r["now"]}', 'day'))
    return _join(out)


@check
def tables_as_fresh_as_each_other(t, today):
    """The last day each daily table reaches, against the newest of them: one left behind shows old news as the latest."""
    cols = {'insider_trades': 'broadcast_date', 'deals': 'date', 'filed_stakes': 'broadcast_date', 'bse_encumbrances': 'broadcast_date', 'depository_trades': 'made_public', 'results': 'broadcast_date', 'market_flows': 'date', 'announcement_reads': 'broadcast_date',
            'shareholding': 'submission_date', 'bse_sast': 'broadcast_date', 'bse_actions': 'first_seen', 'meetings': 'intimation_ts', 'bse_results_filed': 'broadcast_date', 'bse_reg31': 'broadcast_date'}
    last = {k: _d(t(k)[c]).max() for k, c in cols.items()}
    top = max(v for v in last.values() if pd.notna(v))
    x = pd.DataFrame([{'isin': None, 'symbol': k, 'day': v, 'top': top} for k, v in last.items()])
    return _rows(x[(x['top'] - x['day']).dt.days.gt(4) | x['day'].isna()], 'missing', lambda r: f'last day {_day(r["day"])}', lambda r: f'others reach {_day(r["top"])}', 'day')


def run(table, today, only=()) -> tuple[pd.DataFrame, dict]:
    """(every disagreement, check -> count or the error it stopped with). One check failing never hides the others."""
    today, out, n = pd.Timestamp(today).normalize(), [], {}
    for name, fn in CHECKS.items():
        if only and name not in only:
            continue
        try:
            x = fn(table, today)
            n[name] = len(x)
            out.append(x.assign(check=name))
        except Exception as exc:  # noqa: BLE001 -- said in the counts, and the run that prints them ends red
            n[name] = f'stopped: {type(exc).__name__}: {str(exc)[:160]}'
    got = pd.concat([x for x in out if len(x)], ignore_index=True) if any(len(x) for x in out) else pd.DataFrame(columns=COLUMNS)
    uni = table('universe')
    inside = set(uni.loc[_yes(uni['in_universe']), 'isin'])
    return got[got['isin'].isna() | got['isin'].isin(inside)].reindex(columns=COLUMNS).reset_index(drop=True), n
