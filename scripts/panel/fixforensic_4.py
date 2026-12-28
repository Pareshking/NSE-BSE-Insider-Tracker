import pandas as pd, numpy as np
from insiders_clean import public_holders as PH, results as RS, deals as DL
from insiders_clean.public_holders import *
from insiders_clean.public_holders import respelled
from insiders_clean.results import *
from insiders_clean.results import _moments, IST, ADDITIVE
from insiders_clean import adjust
SUM_LEAST = 3e5
C = 'clean/current/'
def num(s): return pd.to_numeric(s, errors='coerce').astype(float)
def mark_superseded(df: pd.DataFrame) -> pd.DataFrame:
    """`superseded`: another filing of the same company, period end and basis (standalone or consolidated) stands for the
    quarter: the latest one, a revision mostly (audit 22 Oct: 1,639 rows share a company, period and basis, 891 of them
    revisions; HCL Tech's 31 Mar 2026 standalone result was listed twice on the Company page). Kept, not dropped:
    a card dated before the revision still reads the filing it could have seen (insiders_clean/context.py).
    A later filing whose quarter is plainly another figure (its own year to date, the same quarter of another year, the other basis's) is
    held back (`_choose`, 28 Dec 2026): it is kept with its reason in `replacement_held`, and the row that stands says so in
    `later_not_used`. Any other later filing stands, and `replacement_doubt` says where the year's sums bear out the earlier one."""
    df = df.copy()
    df['superseded'], df['revision_unread'] = False, False
    df['replacement_held'], df['later_not_used'], df['replacement_doubt'], df['period_end_filed'] = None, None, None, None
    if df.empty or not {'symbol', 'period_end', 'consolidated', 'broadcast_at'} <= set(df.columns):
        return df
    at = _moments(df['broadcast_at'])
    df = _right_quarter(df, at)
    key = [df['symbol'].astype(str).str.upper(), df['period_end'].astype(str),
           df['consolidated'].astype(str).str.strip().str.lower()]
    # A filing nothing could be read from does not replace one that was read (L&T, March 2025: filed again in July 2025 with no data
    # file at NSE, and the May filing's figures vanished with it); `revision_unread` says a later filing exists (28 Dec 2026).
    read = df[[c for c in df.columns if c.startswith(('quarter_', 'ytd_')) and c not in ('ytd_start', 'ytd_disagrees', 'quarter_derived')]].notna().any(axis=1)
    latest = at.where(read).groupby(key).transform('max').fillna(at.groupby(key).transform('max'))
    df['superseded'] = ((at < latest) | (at.gt(latest) & ~read)).fillna(False).astype(bool)
    df['revision_unread'] = (at.eq(latest) & read & at.groupby(key).transform('max').gt(latest)).fillna(False).astype(bool)
    # sent twice at the same moment (28 Dec 2026, 16 rows of BSE's): the one with more figures read stays, then the last by id
    last = df[~df['superseded'] & at.notna()]
    if 'event_id' in df and len(last):
        figures = last[[c for c in last.columns if c.startswith(('quarter_', 'ytd_'))]].notna().sum(axis=1)
        k = pd.DataFrame({'a': key[0], 'b': key[1], 'c': key[2]}).loc[last.index].assign(n=figures, e=last['event_id'].astype(str)).sort_values(['n', 'e'])
        df.loc[k.index[k.duplicated(['a', 'b', 'c'], keep='last')], 'superseded'] = True
    return _choose(df, at, read, key)



def _same(a, b, tol: float = .005, least: float = SUM_LEAST) -> bool:
    return a == a and b == b and abs(a - b) <= max(tol * abs(b), least)


class _Sums:
    """The year's own sums, for the filings of one company and basis. `rows`: a dict per filing with `end`, `start` (of its year to date;
    of the quarter when it has none) and, for revenue `r` and profit `p`, the quarter `q` and the year to date `y`."""

    def __init__(self, rows: list[dict]):
        self.rows = rows

    def near(self, x: dict, days: int) -> list[dict]:
        """The filings a quarter before (-) or after (+) in the same financial year."""
        want = lambda o: 80 <= (o['end'] - x['end']).days * days <= 100  # noqa: E731
        early = lambda a, b: a['start'] == b['start']  # noqa: E731
        return [o for o in self.rows if want(o) and early(o, x)]

    def misses(self, x: dict, k: str, rival: dict) -> int:
        """How many of the year's sums filing `x` breaks in line `k`. A sum that needs a filing we lack is not counted. Its own sum
        (quarter = year to date less the one before) counts only where `rival` files a quarter with the same year to date, or where it leaves nothing
        for the months before: a merger restates those months too, and that is no slip (Orchid Pharma, March 2026)."""
        q, y, first = x['q' + k], x['y' + k], x['first']
        before = [o['y' + k] for o in self.near(x, -1) if o['y' + k] == o['y' + k]]
        after = [o['y' + k] - o['q' + k] for o in self.near(x, 1) if o['y' + k] == o['y' + k] and o['q' + k] == o['q' + k] and not o['typed_twice']]
        n = 0
        if q != q and y == y and before and not first:     # a year to date alone: its quarter is what is left
            left = [y - b for b in before]
            if k == 'r' and all(v < -SUM_LEAST for v in left):
                return 1
            q = min(left, key=lambda v: abs(v))
        # less revenue in the year to date than in the months before it: the two were not drawn up alike, and say nothing of the quarter
        unlike = any(v['yr'] - o['yr'] < -SUM_LEAST for o in self.near(x, -1) for v in (x, *self.near(x, 1)))
        # where the rival gives no quarter, what is left of its year to date is no evidence against a quarter that was filed
        rated = rival['qr'] == rival['qr'] or rival['qp'] == rival['qp']
        if after and y == y:
            n += not any(_same(y, a) for a in after)
        if q != q or first or unlike:
            return n
        if after and before and rated:
            n += not any(_same(q, a - b) for a in after for b in before)
        if before and y == y and (rated and _same(y, rival['y' + k]) or x['typed_twice'] and all(abs(b) > SUM_LEAST for b in before)
                                  or k == 'r' and y - q < SUM_LEAST and min(before) > 2 * SUM_LEAST):
            n += not any(_same(q, y - b) for b in before)
        return n


def _copied(x: dict, rival: dict, others: list[dict], any_quarter: bool = False) -> str:
    """Whose figures `x` repeats to the rupee, when `rival` gives a quarter that does not: those of the same quarter a year apart, or the
    other basis's; `any_quarter`: of any quarter.
    A company with no subsidiary files the same figures under both, so the other basis's must be its own: all it filed there."""
    if rival['qr'] != rival['qr']:
        return ''
    alike = lambda a, o: a['qr'] > SUM_LEAST and _same(a['qr'], o['qr'], 1e-6, 1e4) and _same(a['qp'], o['qp'], 1e-6, 1e4)  # noqa: E731
    for o in others:
        if o['key'] != x['key'] and (o['end'] == x['end'] or any_quarter or abs(abs((o['end'] - x['end']).days) - 365) <= 1) and alike(x, o) and not alike(rival, o) and all(alike(m, o) for m in others if m['key'] == o['key']):
            return f'the figures of {o["end"]:%d %b %Y}' if o['end'] != x['end'] else f'the {o["basis"]} figures'
    return ''



def _choose(df: pd.DataFrame, at: pd.Series, read: pd.Series, key: list) -> pd.DataFrame:
    """The filing that stands for a quarter filed more than once with other figures: the latest, unless `_held` says its quarter is not that
    quarter (28 Dec 2026: Astra Microwave's half year typed as its September 2026 quarter, TAJ GVK's September 2026 result under September
    2025, Rajesh Exports' standalone June 2026 under consolidated). The year's sums alone never put an earlier filing back: a merger
    restates the months before too, and Allcargo's September 2025 would have shown sales of -2,789 Cr. They are told (`_doubt`)."""
    need = ['quarter_revenue', 'quarter_profit', 'ytd_revenue', 'ytd_profit', 'ytd_start']
    if not set(need) <= set(df.columns):
        return df
    num = {k: pd.to_numeric(df[c], errors='coerce') for k, c in (('qr', need[0]), ('qp', need[1]), ('yr', need[2]), ('yp', need[3]))}
    end = pd.to_datetime(df['period_end'], errors='coerce')
    ys = pd.to_datetime(df['ytd_start'], errors='coerce')
    use = read & at.notna() & end.notna()
    group = pd.Series(list(zip(*key)), index=df.index)
    many = use & group.map(group[use].value_counts()).fillna(0).gt(1)
    if not many.any():
        return df
    ids = df['event_id'].astype(str) if 'event_id' in df else pd.Series(df.index.astype(str), index=df.index)
    figures = pd.DataFrame(num).notna().sum(axis=1)
    firms = key[0]
    for firm, all_i in df.index[use & firms.isin(set(firms[many]))].to_series().groupby(firms):
        rows = []
        for i in all_i:
            v = {k: float(s[i]) for k, s in num.items()}
            first = v['yr'] != v['yr'] and v['yp'] != v['yp']
            if v['qr'] == v['qp'] == 0 and (v['yr'] or v['yp']):     # noughts typed where the quarter is not given
                v['qr'] = v['qp'] = float('nan')
            if first:
                v['yr'], v['yp'] = v['qr'], v['qp']
            rows.append({'i': i, 'key': group[i], 'basis': 'consolidated' if key[2][i].startswith('consolidated') else 'standalone', 'end': end[i], 'first': first,
                         'start': (end[i] - pd.DateOffset(months=3) + pd.offsets.MonthEnd(0) + pd.Timedelta(days=1)) if first else ys[i],
                         'typed_twice': not first and all(_same(v['q' + k], v['y' + k], 1e-6, 1e4) for k in ('r', 'p')), 'at': at[i], 'n': int(figures[i]), 'id': ids[i], **v})
        rows.sort(key=lambda x: (x['at'], x['n'], x['id']))
        again: dict = {}
        for x in rows:
            again.setdefault(x['key'], []).append(x)
        again = {k: g for k, g in again.items() if len(g) > 1}
        held: set = set()
        for k, g in again.items():
            stands = g[0]
            for x in g[1:]:
                why = _held(x, stands, rows)
                df.at[x['i'], 'replacement_held'] = why or None
                if why:
                    held.add(x['i'])
                else:
                    stands = x
            for x in g:
                df.at[x['i'], 'superseded'] = x is not stands
            late = [x for x in g if x['i'] in held and x['at'] >= stands['at']]
            if late:
                df.at[stands['i'], 'later_not_used'] = f'filed again on {late[-1]["at"].tz_convert(IST):%d %b %Y}, not used: ' + df.at[late[-1]['i'], 'replacement_held']
        for k, g in again.items():      # once every company's quarters are chosen: a held filing is no neighbour to check by
            stands = next(x for x in g if not df.at[x['i'], 'superseded'])
            sums = _Sums([x for x in rows if x['key'][2] == k[2] and x['i'] not in held and not df.at[x['i'], 'superseded']])
            before = [x for x in g if x['i'] not in held and x['at'] <= stands['at'] and x is not stands]
            df.at[stands['i'], 'replacement_doubt'] = next((d for d in (_doubt(stands, x, sums) for x in reversed(before)) if d), None)
    return df



def _held(x: dict, stands: dict, rows: list[dict]) -> str:
    """Why the quarter `x` gives, filed after `stands`, is not that quarter ('' when it takes over): it is the year to date (a June quarter
    is its own year to date), or another filing's figures. Not where `stands` gives no better: no quarter, or one that leaves negative sales."""
    if all(_same(x[k], stands[k]) or (x[k] != x[k] and stands[k] != stands[k]) for k in ('qr', 'qp', 'yr', 'yp')):
        return ''
    before = [o for o in rows if o['key'][2] == x['key'][2] and 80 <= (x['end'] - o['end']).days <= 100 and o['start'] == x['start']]
    earlier = any(abs(o['y' + k]) > SUM_LEAST for o in before for k in 'rp')
    # ...or the quarter is right and its total was the slip (Dhanlaxmi Bank, September 2025): the next filing's total less its quarter says so
    total = any(_same(a['yr'] - a['qr'], o['yr'] + x['qr']) for o in before for a in rows
                if a['key'][2] == x['key'][2] and a['start'] == x['start'] and 80 <= (a['end'] - x['end']).days <= 100)
    if x['typed_twice'] and earlier and not total and not any(x['yr'] - o['yr'] < -SUM_LEAST for o in before) and not (_same(stands['qr'], x['qr']) and _same(stands['qp'], x['qp'])):
        return 'its quarter is the year to date'
    copy = _copied(x, stands, rows)
    return f'it repeats {copy}' if copy else ''



def _doubt(x: dict, was: dict, s: _Sums) -> str:
    """What is said of a later filing `x` that stands though the year's sums bear out the one before it, `was`."""
    has = lambda o: o['qr'] == o['qr'] or o['qp'] == o['qp']  # noqa: E731
    if has(was) and not has(x):
        if _same(x['yr'], was['yr']) and _same(x['yp'], was['yp']) and s.near(x, -1):
            return ''       # the quarter is worked out from the same total
        return 'the filing before it gave the quarter, this one does not'
    copy = _copied(x, was, s.rows, any_quarter=True)
    if copy:
        return f'it repeats {copy}, the filing before it did not'
    changed = [w for k, w in (('r', 'revenue'), ('p', 'profit')) if not (_same(x['q' + k], was['q' + k]) and (_same(x['y' + k], was['y' + k]) or x['first']))
               and s.misses(x, k, was) > s.misses(was, k, x)]
    return f'the {" and ".join(changed)} filed before it agreed with the year’s other filings, this one’s does not' if changed else ''



def _right_quarter(df: pd.DataFrame, at: pd.Series) -> pd.DataFrame:
    """A second filing for a quarter that is the same quarter of the next year with last year's date typed on it goes to its own quarter,
    `period_end_filed` keeping the date it carries (TAJ GVK's June 2026 result, filed on 31 Jul 2026 under June 2025). Proof asked: no
    filing for that quarter is held, it was filed within 100 days after that quarter closed, and the next quarter's filing of the same
    basis says, to half a percent, that the year to that point was this revenue and this profit."""
    if not {'quarter_revenue', 'quarter_profit', 'ytd_revenue', 'ytd_profit', 'ytd_start'} <= set(df.columns):
        return df
    num = {k: pd.to_numeric(df[c], errors='coerce') for k, c in (('qr', 'quarter_revenue'), ('qp', 'quarter_profit'), ('yr', 'ytd_revenue'), ('yp', 'ytd_profit'))}
    end, ys = pd.to_datetime(df['period_end'], errors='coerce'), pd.to_datetime(df['ytd_start'], errors='coerce')
    who = df['symbol'].astype(str).str.upper() + '|' + df['consolidated'].astype(str).str.strip().str.lower()
    late = (who + '|' + df['period_end'].astype(str)).duplicated(keep=False) & (at.dt.tz_convert(IST).dt.tz_localize(None) - end).dt.days.gt(330)
    for i in df.index[late]:
        to = end[i] + pd.DateOffset(years=1) + pd.offsets.MonthEnd(0)
        mine = who == who[i]
        if not 0 <= (at[i].tz_convert(IST).tz_localize(None) - to).days <= 100 or (mine & (end == to)).any():
            continue
        r, p = (num['yr'][i], num['yp'][i]) if pd.notna(ys[i]) else (num['qr'][i], num['qp'][i])
        after = df.index[mine & (end - to).dt.days.between(80, 100)]
        if r > SUM_LEAST and any(_same(r, num['yr'][j] - num['qr'][j]) and _same(p, num['yp'][j] - num['qp'][j]) for j in after):
            df.at[i, 'period_end_filed'], df.at[i, 'period_end'] = df.at[i, 'period_end'], to.date().isoformat()
            for c in ('ytd_start', 'period_start'):
                if c in df and pd.notna(pd.to_datetime(df.at[i, c], errors='coerce')):
                    df.at[i, c] = (pd.Timestamp(df.at[i, c]) + pd.DateOffset(years=1)).date().isoformat()
    return df



def derive_quarters(df: pd.DataFrame) -> pd.DataFrame:
    """A filing that reports only its year to date (a half year, R13) gets its quarter as that year to date less the
    company's previous filing on the same basis that covers the same year to the quarter before: its own year to date,
    or its quarter when that quarter starts the year (Emami: 1 Apr - 30 Sep less 1 Apr - 30 Jun is the Sep quarter).
    Marked `quarter_derived` (the site says so); left blank where the earlier filing is missing, superseded only,
    or its end is not about three months before. EPS is not derived."""
    df = df.copy()
    df['quarter_derived'] = False
    need = {'symbol', 'consolidated', 'period_end', 'ytd_start', 'quarter_revenue', 'period_start'}
    if df.empty or not need <= set(df.columns):
        return df
    end = pd.to_datetime(df['period_end'], errors='coerce')
    ystart = pd.to_datetime(df['ytd_start'], errors='coerce')
    qstart = pd.to_datetime(df['period_start'], errors='coerce')
    blank = df[[f'quarter_{k}' for k in ADDITIVE]].isna().all(axis=1)
    todo = blank & ystart.notna() & end.notna() & ~df['ytd_disagrees'].astype('boolean').fillna(False)
    if not todo.any():
        return df
    live = ~df['superseded'].astype('boolean').fillna(False) if 'superseded' in df else pd.Series(True, index=df.index)
    basis = df['consolidated'].astype(str).str.strip().str.lower()
    # and the same revenue line (results.TOP_LINE): a bank's total income is never set against a company revenue
    top = df['revenue_basis'].fillna('').astype(str) if 'revenue_basis' in df else pd.Series('', index=df.index)
    sym = df['symbol'].astype(str).str.upper()
    for i in df.index[todo]:
        lo, hi = end[i] - pd.Timedelta(days=95), end[i] - pd.Timedelta(days=85)
        cand = df.index[live & (sym == sym[i]) & (basis == basis[i]) & (top == top[i]) & end.between(lo, hi)]
        prior = None
        for j in cand:
            if ystart[j] == ystart[i]:
                prior = {k: df.at[j, f'ytd_{k}'] for k in ADDITIVE}
            elif pd.isna(ystart[j]) and qstart[j] == ystart[i]:
                prior = {k: df.at[j, f'quarter_{k}'] for k in ADDITIVE}
            if prior is not None:
                break
        if prior is None or pd.isna(prior.get('revenue')) or pd.isna(df.at[i, 'ytd_revenue']):
            continue
        if df.at[i, 'ytd_revenue'] - prior['revenue'] < -SUM_LEAST:     # the months before were not drawn up alike (a demerger): sales below nil are no quarter
            continue
        for k in ADDITIVE:
            a, b = df.at[i, f'ytd_{k}'], prior.get(k)
            df.at[i, f'quarter_{k}'] = a - b if pd.notna(a) and pd.notna(b) else None
        df.at[i, 'quarter_derived'] = True
    return df



def year_to_date_worked_out(df: pd.DataFrame) -> pd.DataFrame:
    """A year to date both neighbours contradict (Tech Mahindra, December 2025: nine months of 14,393 Cr, which is the quarter alone): the
    filing before gives a year to date, this one a quarter, and the next filing's year to date less its own quarter is their sum, to half a
    percent. That sum takes the place of the typed total, each line on its own proof; `ytd_worked_out` names what was
    worked out and `ytd_revenue_filed`, `ytd_profit_filed` and so on keep the filed figures."""
    df = df.copy()
    df['ytd_worked_out'] = None
    need = {'symbol', 'consolidated', 'period_end', 'ytd_start', 'superseded', 'quarter_derived', 'quarter_revenue', 'quarter_profit', 'ytd_revenue', 'ytd_profit'}
    if df.empty or not need <= set(df.columns):
        return df
    live = df[~df['superseded'].astype(bool)]
    end, ys = pd.to_datetime(live['period_end'], errors='coerce'), pd.to_datetime(live['ytd_start'], errors='coerce')
    start = ys.where(ys.notna(), end - pd.DateOffset(months=3) + pd.offsets.MonthEnd(0) + pd.Timedelta(days=1))
    given = ~live['quarter_derived'].astype(bool)
    for k in [k for k in ADDITIVE if {f'quarter_{k}', f'ytd_{k}'} <= set(df.columns)]:
        q = pd.to_numeric(live[f'quarter_{k}'], errors='coerce')
        y = pd.to_numeric(live[f'ytd_{k}'], errors='coerce').where(ys.notna(), q)
        filed = pd.to_numeric(df[f'ytd_{k}'], errors='coerce')
        now = filed.copy()
        x = pd.DataFrame({'sym': live['symbol'].astype(str).str.upper(), 'c': live['consolidated'].astype(str).str.strip().str.lower(), 'start': start,
                          'm': end.dt.year * 12 + end.dt.month, 'q': q, 'y': y, 'given': given})
        at = {(a, b, c, m): i for i, a, b, c, m in zip(x.index, x['sym'], x['c'], x['start'], x['m'])}
        for i in x.index[ys.notna() & given & q.notna() & y.notna()]:
            r = x.loc[i]
            b, a = (at.get((r['sym'], r['c'], r['start'], r['m'] + d)) for d in (-3, 3))
            if b is None or a is None or not x.at[a, 'given'] or pd.isna(x.at[b, 'y']):
                continue
            total = x.at[b, 'y'] + r['q']
            if _same(x.at[a, 'y'] - x.at[a, 'q'], total) and not _same(r['y'], total):
                now[i] = total
                df.at[i, 'ytd_worked_out'] = f'{df.at[i, "ytd_worked_out"]}, {k}' if df.at[i, 'ytd_worked_out'] else k
        if k in ('revenue', 'profit') or not now.equals(filed):
            df[f'ytd_{k}'], df[f'ytd_{k}_filed'] = now, filed
    if 'ytd_disagrees' in df:      # the quarter was right and the year's total was the slip
        df['ytd_disagrees'] = df['ytd_disagrees'].astype(bool) & ~df['ytd_worked_out'].fillna('').str.contains('revenue')
    return df



def tryit(f):
    try: f()
    except Exception as e:
        import traceback; print('ERR', f.__name__, repr(e)[:300]); print(traceback.format_exc()[-900:])
def run(read, keys):
    def a2():
        for t in ('results','bse_results'):
            R = read(C + t + '.parquet').sort_values('event_id').reset_index(drop=True); R['symbol'] = R.symbol.astype(str); R0 = R.copy(); D0 = R0.quarter_derived.fillna(False).astype(bool); was0 = R0.superseded.fillna(False).astype(bool)
            for q in ('revenue','profit'): R['quarter_'+q] = num(R['quarter_'+q+'_filed'])
            R['ytd_profit'] = num(R.ytd_profit_filed); D = R.quarter_derived.fillna(False).astype(bool)
            for kk in ADDITIVE: R.loc[D, 'quarter_'+kk] = np.nan
            was = R.superseded.fillna(False).astype(bool); n = derive_quarters(same_result_twice(mark_superseded(R))); n = year_to_date_worked_out(n)
            print(t, len(n), 'superseded', was.sum(), n.superseded.sum(), 'rejected', n.replacement_held.notna().sum(), 'moved', n.period_end_filed.notna().sum(), 'choice changed, groups', n[was != n.superseded].groupby(['symbol','period_end','consolidated']).ngroups, 'ytd worked out', n.ytd_worked_out.notna().sum(), n[n.ytd_worked_out.notna()].symbol.nunique())
            c = n[(was != n.superseded)]; print(c[['symbol','period_end','consolidated','broadcast_date','quarter_revenue','quarter_profit','ytd_revenue','ytd_profit','superseded','replacement_held']].sort_values(['symbol','period_end','consolidated','broadcast_date']).to_string(index=False))
            z = n[~n.superseded.astype(bool)]; print('doubt', z.replacement_doubt.notna().sum(), 'live quarters without revenue', z.quarter_revenue.isna().sum(), 'before', num(read(C+t+'.parquet').query('superseded == False').quarter_revenue).isna().sum()); print('negative derived sales before', (num(R0.quarter_revenue).lt(-3e5) & D0 & ~was0).sum(), 'after', (num(z.quarter_revenue).lt(-3e5) & z.quarter_derived.fillna(False).astype(bool)).sum())
            E = n[~n.superseded.astype(bool)]; own = owners_profit(E.quarter_profit, E.quarter_profit_owners); e = num(E.quarter_eps_basic)
            s = pd.DataFrame({'isin':E['isin'],'symbol':E.symbol,'c':E.consolidated.astype(str).str[:1],'pe':E.period_end,'n':own/e.where(e.abs().ge(.1)),'p':own}).sort_values('pe').drop_duplicates(['isin','c'], keep='last'); px = read('artifacts/prices_summary_slim.parquet').drop_duplicates('isin').set_index('isin')
            s['x'] = s.n / (s['isin'].map(px.market_cap) / s['isin'].map(px.latest_close)); print('profit spread over 2x the shares counted or more'); print(s[s.x.ge(2) & s.p.gt(0)][['symbol','c','pe','x']].to_string(index=False))
    tryit(a2)
