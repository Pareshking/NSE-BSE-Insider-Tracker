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
def split_since(df: pd.DataFrame, prices: pd.DataFrame, date_col='trade_date_to', of: str = 'price') -> pd.Series:
    """Per row, the factor that puts a price of `date_col`'s day (a trade, an allotment, a buyback offer) on the basis of
    today's adjusted close (price x factor): 1 when nothing came after that day, blank when something may have and the date
    is unreadable. `of='shares'`: the factor for a share count (shares / factor), which splits and bonuses change and a
    demerger or rights issue does not. `date_col` may be a list: the first readable date per row is used. `prices` is the
    price summary (COLUMNS); one written before 29 Dec 2026 has no steps, and its last split alone is used, as before (blank
    when more than one may have come after).
    (Moved here from streamlit_app/screens/ctx.py on 17 Dec 2026 so the nightly cards step uses the same rule.)"""
    one = pd.Series(1.0, index=df.index)
    if df.empty or prices is None or prices.empty or 'isin' not in df:
        return one
    p = prices.drop_duplicates('isin').set_index('isin')
    when = pd.Series(pd.NaT, index=df.index)
    for c in [date_col] if isinstance(date_col, str) else date_col:
        if c in df:
            when = when.fillna(pd.to_datetime(df[c], errors='coerce'))
    col = 'share_steps' if of == 'shares' else 'price_steps'
    if col in p:
        steps = p[col].dropna()
        steps = steps[steps.ne('')]
        mine = df['isin'].map(steps)
        for isin, days in when[mine.notna()].groupby(df['isin']):
            one.loc[days.index] = _since(steps[isin], days)
        return one
    if 'last_split_date' not in p:
        return one
    split = pd.to_datetime(df['isin'].map(p['last_split_date']), errors='coerce')
    n = pd.to_numeric(df['isin'].map(p['n_splits']), errors='coerce').fillna(0)
    f = pd.to_numeric(df['isin'].map(p['last_split_factor']), errors='coerce')
    after = split.notna() & (when.isna() | (when < split))
    return one.where(~after, f).where(~(after & (when.isna() | (n > 1))))


def _since(steps: str, days: pd.Series) -> pd.Series:
    out = pd.Series(1.0, index=days.index)
    for part in steps.split(';'):
        d, x = part.split('=')
        out = out.where(~(days < pd.Timestamp(d)), out * float(x))
    return out.where(days.notna())



def _share_basis(now: pd.DataFrame, before: pd.DataFrame, last: pd.Series, prev: pd.Series, prices) -> pd.DataFrame:
    """Per company, how many of the latest filing's shares one share of the filing before became (`times`: 2 after a 1:1 bonus, 1 where
    nothing split), and `sure`. Two judges (28 Dec 2026: Tech Mahindra's holders all "added" half their shares, which was its bonus):
    the splits and bonuses in the price summary (slim.split_since), and the holders' own lines, whose shares over their % give the
    company's whole share count at each quarter end (`whole`: its rise). A rise neither explains is a fresh issue when the holders' shares
    stand still, and a split we hold no record of when they all rose with it; `sure` is False when they did neither."""
    isins = last.index.intersection(prev.index)
    q = pd.DataFrame({'isin': isins, 'a': last.reindex(isins).to_numpy(), 'b': prev.reindex(isins).to_numpy()})
    step = (split_since(q, prices, 'a', of='shares') / split_since(q, prices, 'b', of='shares')) if prices is not None else pd.Series(1.0, index=q.index)
    whole = lambda d: (d['shares'] / d['pct_of_company'] * 100).where(d['pct_of_company'].gt(0) & d['shares'].gt(0)).groupby(d['isin']).median()  # noqa: E731
    rise = q['isin'].map(whole(now) / whole(before))
    both = now[['isin', 'holder_key', 'shares']].merge(before[['isin', 'holder_key', 'shares']], on=['isin', 'holder_key'], suffixes=('', '_b'))
    both = both[both['shares'].gt(0) & both['shares_b'].gt(0)]
    held = (both['shares'] / both['shares_b']).groupby(both['isin'])
    ratio, n = q['isin'].map(held.median()), q['isin'].map(held.size()).fillna(0)
    out = []
    for k, w, m, c in zip(step, rise, ratio, n):
        close = lambda a, b, t: a == a and b == b and b > 0 and abs(a / b - 1) <= t  # noqa: E731
        if w != w:
            out.append((k if k == k else 1.0, k == k))
        elif close(w, 1, .1) or close(w, k, .04):
            out.append((1.0 if close(w, 1, .1) else k, True))
        elif close(m, w, .02) and c >= 2:
            out.append((w, True))
        else:       # a fresh issue, with a split or without: the nearer of the two, and proven by holders who did not move
            t = k if close(w, k, abs(w - 1)) else 1.0
            out.append((t, close(w, t, .15) or close(m, t, .02)))
    q['times'], q['sure'], q['whole'] = [a for a, _ in out], [b for _, b in out], rise
    return q.set_index('isin')[['times', 'sure', 'whole']]



CHANGE_COLUMNS = ['isin', 'symbol', 'holder_key', 'holder_name', 'type', 'quarter_end', 'prev_quarter_end',
                  'shares', 'prev_shares', 'pct_of_company', 'prev_pct', 'change', 'shares_change', 'pct_change', 'prev_shares_now']
def changes(holders: pd.DataFrame, prices: pd.DataFrame | None = None) -> pd.DataFrame:
    """Each company's latest quarter against its previous one, per holder_key: `new` (named now, not in the previous
    list: crossed 1%), `exited` (named before, not now: under 1% or sold out; the filing does not say which),
    `added`, `cut`, `same`, each after splits and bonuses (`_share_basis`, from the price summary `prices` and the holders' own %);
    `unknown` when the company's share count changed for a reason we cannot tell and the shares and the % point opposite ways;
    `no_previous` when the company has only one quarter here (nothing to compare, not new).
    shares_change in shares of the latest quarter (`prev_shares` as filed, `prev_shares_now` on the latest quarter's basis), pct_change in points of the company (an exited holder's now is blank, the change is
    then minus the previous holding). One holder_key named twice in a list (two schemes filed under one name) is
    summed."""
    if holders is None or holders.empty:
        return pd.DataFrame(columns=CHANGE_COLUMNS)
    h = holders.dropna(subset=['isin', 'holder_key', 'quarter_end']).copy()
    h['quarter_end'] = pd.to_datetime(h['quarter_end'], errors='coerce')
    # "SBI Focused Equity Fund Various Scheme" and "... Various Schemes" in Hatsun read as one gone and one new (27 Dec 2026)
    h['holder_key'] = h['holder_key'].astype(str).str.replace(r'\bschemes\b', 'scheme', regex=True)
    qs = h.drop_duplicates(['isin', 'quarter_end'])[['isin', 'quarter_end']].sort_values(['isin', 'quarter_end'])
    qs['rank'] = qs.groupby('isin').cumcount(ascending=False)
    last = qs[qs['rank'] == 0].set_index('isin')['quarter_end']
    prev = qs[qs['rank'] == 1].set_index('isin')['quarter_end']
    agg = (h.groupby(['isin', 'quarter_end', 'holder_key'], as_index=False)
             .agg(symbol=('symbol', 'first'), holder_name=('holder_name', 'first'), type=('type', 'first'),
                  shares=('shares', 'sum'), pct_of_company=('pct_of_company', 'sum')))
    now = agg[agg['quarter_end'].eq(agg['isin'].map(last))]
    before = agg[agg['quarter_end'].eq(agg['isin'].map(prev))]
    key = lambda d: pd.MultiIndex.from_frame(d[['isin', 'holder_key']])  # noqa: E731
    same = respelled(before[~key(before).isin(key(now))], now[~key(now).isin(key(before))])
    if same:
        before = before.assign(holder_key=[same.get(k, k[1]) for k in zip(before['isin'], before['holder_key'])])
    out = now.merge(before[['isin', 'holder_key', 'holder_name', 'type', 'symbol', 'shares', 'pct_of_company']]
                    .rename(columns={'shares': 'prev_shares', 'pct_of_company': 'prev_pct', 'holder_name': 'prev_name',
                                     'type': 'prev_type', 'symbol': 'prev_symbol'}),
                    on=['isin', 'holder_key'], how='outer')
    out['quarter_end'] = out['isin'].map(last)
    out['prev_quarter_end'] = out['isin'].map(prev)
    for c, p in (('holder_name', 'prev_name'), ('type', 'prev_type'), ('symbol', 'prev_symbol')):
        out[c] = out[c].where(out[c].notna(), out[p])
    has_now, has_prev = out['shares'].notna(), out['prev_shares'].notna()
    basis = _share_basis(now, before, last, prev, prices)
    times = out['isin'].map(basis['times']).astype(float).fillna(1.0)
    out['prev_shares_now'] = out['prev_shares'] * times
    s, ps = out['shares'].fillna(0.0), out['prev_shares_now'].fillna(0.0)
    points = out['pct_of_company'].fillna(0.0) - out['prev_pct'].fillna(0.0)
    # a bonus share count is rounded, and one read off the percentages is rounder still
    alike = has_now & has_prev & times.ne(1) & (((s - ps).abs() <= ps * .0005) | (((s - ps).abs() <= ps * .02) & points.abs().lt(.05)))
    ps = ps.where(~alike, s)
    out['change'] = 'same'
    out.loc[has_now & has_prev & (s > ps), 'change'] = 'added'
    out.loc[has_now & has_prev & (s < ps), 'change'] = 'cut'
    lost = has_now & has_prev & out['isin'].map(basis['sure']).eq(False) & (((s > ps) & (points < -.05)) | ((s < ps) & (points > .05)))
    out.loc[lost, 'change'] = 'unknown'
    out.loc[has_now & ~has_prev, 'change'] = 'new'
    out.loc[~has_now & has_prev, 'change'] = 'exited'
    out.loc[out['prev_quarter_end'].isna(), 'change'] = 'no_previous'
    out['shares_change'] = (s - ps).round().where(out['prev_quarter_end'].notna() & ~lost)
    out['pct_change'] = (out['pct_of_company'].fillna(0.0) - out['prev_pct'].fillna(0.0)).round(4) \
        .where(out['prev_quarter_end'].notna())
    # largest holding first, the holders that left the list after them
    out = out.assign(_o=out['change'].eq('exited'), _p=out['pct_of_company'].fillna(out['prev_pct']))
    return out.sort_values(['isin', '_o', '_p'], ascending=[True, True, False])[CHANGE_COLUMNS].reset_index(drop=True)



def mark_superseded(df: pd.DataFrame) -> pd.DataFrame:
    """`superseded`: another filing of the same company, period end and basis (standalone or consolidated) stands for the
    quarter: the latest one, a revision mostly (audit 22 Oct: 1,639 rows share a company, period and basis, 891 of them
    revisions; HCL Tech's 31 Mar 2026 standalone result was listed twice on the Company page). Kept, not dropped:
    a card dated before the revision still reads the filing it could have seen (insiders_clean/context.py).
    A later filing the company's own sums contradict does not replace the one they bear out (`_choose`, 28 Dec 2026): it is
    kept with its reason in `replacement_rejected`, and the row that stands says so in `later_not_used`."""
    df = df.copy()
    df['superseded'], df['revision_unread'] = False, False
    df['replacement_rejected'], df['later_not_used'], df['period_end_filed'] = None, None, None
    if df.empty or not {'symbol', 'period_end', 'consolidated', 'broadcast_at'} <= set(df.columns):
        return df
    at = _moments(df['broadcast_at'])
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
        self.rows, self.out = rows, set()

    def near(self, x: dict, days: int) -> list[dict]:
        """The filings a quarter before (-) or after (+) in the same financial year."""
        want = lambda o: 80 <= (o['end'] - x['end']).days * days <= 100 and o['i'] not in self.out  # noqa: E731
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


def _copied(x: dict, rival: dict, others: list[dict]) -> str:
    """Whose figures `x` repeats to the rupee, when `rival` gives a quarter that does not: another quarter's, or the other basis's.
    A company with no subsidiary files the same figures under both, so the other basis's must be its own: all it filed there."""
    if rival['qr'] != rival['qr']:
        return ''
    alike = lambda a, o: a['qr'] > SUM_LEAST and _same(a['qr'], o['qr'], 1e-6, 1e4) and _same(a['qp'], o['qp'], 1e-6, 1e4)  # noqa: E731
    for o in others:
        if o['key'] != x['key'] and alike(x, o) and not alike(rival, o) and all(alike(m, o) for m in others if m['key'] == o['key']):
            return f'the figures of {o["end"]:%d %b %Y}' if o['end'] != x['end'] else f'the {o["basis"]} figures'
    return ''



def _choose(df: pd.DataFrame, at: pd.Series, read: pd.Series, key: list) -> pd.DataFrame:
    """The filing that stands for a quarter filed more than once with other figures. The filings are taken in the order they came; the
    next one takes over unless it breaks more of the year's sums than the one it would replace (`_Sums`), a repeat of another quarter's or
    the other basis's figures counting as one broken sum. One without quarter figures takes over only where it breaks fewer.
    (28 Dec 2026: Astra Microwave's half year typed as its September 2026 quarter, Zee Learn's consolidated figures under standalone,
    TAJ GVK's September 2026 result under September 2025; Axis Bank, PFC and Hatsun put a real slip right and still take over.)"""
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
        sums = {b: _Sums([x for x in rows if x['key'][2] == b]) for b in {x['key'][2] for x in rows}}
        again: dict = {}
        for x in rows:
            again.setdefault(x['key'], []).append(x)
        again = {k: g for k, g in again.items() if len(g) > 1}
        for _ in range(3):      # a filing found wrong is no longer a neighbour to check the next one by
            was = {b: set(s.out) for b, s in sums.items()}
            for k, g in again.items():
                s, stands = sums[k[2]], g[0]
                for x in g[1:]:
                    why = _not_a_replacement(x, stands, s, rows)
                    s.out.discard(x['i'])
                    df.at[x['i'], 'replacement_rejected'] = why or None
                    if why:
                        s.out.add(x['i'])
                    else:
                        stands = x
                for x in g:
                    df.at[x['i'], 'superseded'], df.at[x['i'], 'later_not_used'] = x is not stands, None
                # said on the page only where the refused filing gives another figure, not where it gives fewer
                late = [x for x in g if x['i'] in s.out and x['at'] >= stands['at'] and any(x[c] == x[c] and not _same(x[c], stands[c]) for c in ('qr', 'qp', 'yr', 'yp'))]
                if late:
                    df.at[stands['i'], 'later_not_used'] = f'filed again on {late[-1]["at"].tz_convert(IST):%d %b %Y}, not used: ' + df.at[late[-1]['i'], 'replacement_rejected']
            if was == {b: set(s.out) for b, s in sums.items()}:
                break
    return _right_quarter(df, end, ys, num, at, key)



def _not_a_replacement(x: dict, stands: dict, s: _Sums, rows: list[dict]) -> str:
    """Why `x`, filed after `stands` for the same quarter, does not take its place ('' when it does)."""
    alike = lambda k: _same(x[k], stands[k]) or (x[k] != x[k] and stands[k] != stands[k])  # noqa: E731
    if all(alike(k) for k in ('qr', 'qp', 'yr', 'yp')):
        return ''
    copy = _copied(x, stands, [o for o in rows if o['i'] not in s.out])
    broken = sum(s.misses(x, k, stands) for k in 'rp') + bool(copy)
    held = sum(s.misses(stands, k, x) for k in 'rp') + bool(_copied(stands, x, rows))
    if x['qr'] != x['qr'] and x['qp'] != x['qp'] and (stands['qr'] == stands['qr'] or stands['qp'] == stands['qp']):
        return 'it gives no figures for the quarter' if held <= broken else ''
    if stands['qr'] != stands['qr'] and stands['qp'] != stands['qp'] and not x['typed_twice'] and _same(stands['yr'], x['qr']) and _same(stands['yp'], x['qp']) \
            and x['yr'] >= x['qr'] - SUM_LEAST:
        return ''       # the first gave the quarter as the year to date, and this one gives both
    if broken <= held:
        return ''
    if copy:
        return f'it repeats {copy}'
    return 'its quarter is the year to date' if x['typed_twice'] else 'it does not agree with the year\'s own sums'



def _right_quarter(df: pd.DataFrame, end: pd.Series, ys: pd.Series, num: dict, at: pd.Series, key: list) -> pd.DataFrame:
    """A filing refused for its quarter that is the same quarter of the next year with last year's date typed on it goes to its own quarter,
    `period_end_filed` keeping the date it carries (TAJ GVK's June 2026 result, filed on 31 Jul 2026 under June 2025). Proof asked: no
    filing for that quarter is held, it was filed within 100 days after that quarter closed, and the next quarter's filing of the same
    basis says, to half a percent, that the year to that point was this revenue and this profit."""
    nan = float('nan')
    for i in df.index[df['replacement_rejected'].notna()]:
        to = end[i] + pd.DateOffset(years=1) + pd.offsets.MonthEnd(0)
        mine = (key[0] == key[0][i]) & (key[2] == key[2][i])
        if not 0 <= (at[i].tz_convert(IST).tz_localize(None) - to).days <= 100 or (mine & (end == to)).any():
            continue
        y = [num['yr'][i], num['yp'][i]] if ys.notna()[i] else [num['qr'][i], num['qp'][i]]
        after = df.index[mine & (end - to).dt.days.between(80, 100)]
        if any(_same(y[0], num['yr'][j] - num['qr'][j]) and _same(y[1], num['yp'][j] - num['qp'][j]) for j in after if y[0] and y[0] != nan):
            df.at[i, 'period_end_filed'] = df.at[i, 'period_end']
            df.at[i, 'period_end'] = to.date().isoformat()
            for c in ('ytd_start', 'period_start'):
                if c in df and pd.notna(pd.to_datetime(df.at[i, c], errors='coerce')):
                    df.at[i, c] = (pd.Timestamp(df.at[i, c]) + pd.DateOffset(years=1)).date().isoformat()
            df.at[i, 'superseded'] = False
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
    def a1():
        px = read('artifacts/prices_summary_slim.parquet')
        P = pd.concat([read(C+'public_holders.parquet'), read(C+'bse_public_holders.parquet')], ignore_index=True)
        k = ['isin','holder_key']; o = PH.changes(P); n = changes(P, px); z = changes(P)
        print('before', o.change.value_counts().to_dict()); print('after', n.change.value_counts().to_dict()); print('after, no price summary', z.change.value_counts().to_dict())
        m = o.merge(n[k+['change','shares_change','prev_shares_now']], on=k, suffixes=('','_n')); print(pd.crosstab(m.change, m.change_n))
        ad = m[m.change.eq('added') & m['pct_change'].le(0)]; print('said added, share of company not up', len(ad), ad['isin'].nunique(), ad.change_n.value_counts().to_dict())
        x = m[m.change != m.change_n]; print('companies', x['isin'].nunique())
        x = x.assign(t=x.prev_shares_now / x.prev_shares, r=x.shares/x.prev_shares)
        print(x.groupby('symbol').agg(n=('t','size'), times=('t','first'), r=('r','median'), was=('change', lambda v: ','.join(sorted(set(v)))), now=('change_n', lambda v: v.value_counts().to_dict())).to_string())
        y = m[m.change_n.eq('unknown')]; print(y[['symbol','type','prev_shares','shares','prev_pct','pct_of_company']].to_string(index=False))
        w = m[m.change_n.isin(['added','cut']) & (m['pct_change'] * m.shares_change_n < 0) & m['pct_change'].abs().gt(.05)]; print('left: shares and points opposite', len(w)); print(w[['symbol','type','prev_shares','shares','prev_pct','pct_of_company','change_n','shares_change_n']].head(60).to_string(index=False))
    tryit(a1)
    def a2():
        for t in ('results','bse_results'):
            R = read(C + t + '.parquet').sort_values('event_id').reset_index(drop=True); R['symbol'] = R.symbol.astype(str)
            for q in ('revenue','profit'): R['quarter_'+q] = num(R['quarter_'+q+'_filed'])
            R['ytd_profit'] = num(R.ytd_profit_filed); D = R.quarter_derived.fillna(False).astype(bool)
            for kk in ADDITIVE: R.loc[D, 'quarter_'+kk] = np.nan
            was = R.superseded.fillna(False).astype(bool); n = derive_quarters(same_result_twice(mark_superseded(R))); n = year_to_date_worked_out(n)
            print(t, len(n), 'superseded', was.sum(), n.superseded.sum(), 'rejected', n.replacement_rejected.notna().sum(), 'moved', n.period_end_filed.notna().sum(), 'choice changed, groups', n[was != n.superseded].groupby(['symbol','period_end','consolidated']).ngroups, 'ytd worked out', n.ytd_worked_out.notna().sum(), n[n.ytd_worked_out.notna()].symbol.nunique())
            c = n[(was != n.superseded)]; print(c[['symbol','period_end','consolidated','broadcast_date','quarter_revenue','quarter_profit','ytd_revenue','ytd_profit','superseded','replacement_rejected']].sort_values(['symbol','period_end','consolidated','broadcast_date']).to_string(index=False))
            E = n[~n.superseded.astype(bool)]; own = owners_profit(E.quarter_profit, E.quarter_profit_owners); e = num(E.quarter_eps_basic)
            s = pd.DataFrame({'isin':E['isin'],'symbol':E.symbol,'c':E.consolidated.astype(str).str[:1],'pe':E.period_end,'n':own/e.where(e.abs().ge(.1)),'p':own}).sort_values('pe').drop_duplicates(['isin','c'], keep='last'); px = read('artifacts/prices_summary_slim.parquet').drop_duplicates('isin').set_index('isin')
            s['x'] = s.n / (s['isin'].map(px.market_cap) / s['isin'].map(px.latest_close)); print('profit spread over 2x the shares counted or more'); print(s[s.x.ge(2) & s.p.gt(0)][['symbol','c','pe','x']].to_string(index=False))
    def a3():
        fr = []
        for ex in ('nse','bse'):
            for cat in ('bulk_deals','block_deals'):
                A = pd.concat([read(k) for k in keys(f'archive/canonical/{ex}/{cat}/') if k.endswith('.parquet')], ignore_index=True); A['exchange'], A['category'] = ex, cat; fr.append(A)
        R = pd.concat(fr, ignore_index=True)
        if 'intraday_round_trip' in R: R = R[~R.intraday_round_trip.fillna(False).astype(str).str.lower().eq('true')]
        class Rep:
            def removed(self, *a): print('json copies', len(a[2]))
        R = DL._drop_json_copies(R, Rep()); d = pd.DataFrame({'ex':R.exchange,'feed':R.category,'sym':R.canonical_symbol.astype(str),'raw':R.canonical_client.astype(str).str.upper().str.replace(r'\W+',' ',regex=True).str.strip(),'client_raw':R.canonical_client,'side':R.canonical_side,'q':num(R.canonical_quantity),'p':num(R.canonical_price),'date':DL.parse_dates(R.canonical_event_date),'first':R.first_seen,'last':R.last_seen,'src':R.source.astype('string').fillna('') if 'source' in R else ''})
        d = DL.add_entity_columns(d, 'client_raw', prefix='client'); key = ['ex','sym','client_id','date','side','q','p']
        d['form'] = d.feed + '|' + (d.src + '|' + d['last'].astype(str)).where(d.ex.eq('nse'), d['last'].astype(str)); d['nth'] = d.groupby(key + ['form'], dropna=False).cumcount(); print('forms', d.form.nunique())
        e = d[d.duplicated(key + ['form'], keep=False)]; g = e.groupby(key + ['form'], dropna=False); s = g.agg(n=('raw','size'), names=('raw','nunique'), firsts=('first','nunique'), lasts=('last','nunique'), days=('last', lambda v: ','.join(sorted(set(v.astype(str)))))).reset_index()
        print('alike in one feed and form', len(s), 'extra lines', (s.n - 1).sum()); s['cr'] = s.q * s.p / 1e7; print(pd.crosstab([s.ex, s.names], [s.firsts, s.lasts])); print(s.sort_values('cr', ascending=False)[['ex','sym','date','side','q','p','cr','form','n','names','firsts','lasts','days']].head(5).to_string(index=False))
        def bal(k):
            u = d.sort_values('feed', kind='stable').drop_duplicates(k); b = d[d.feed.eq('block_deals')].drop_duplicates(k); w = b.assign(b=b.q.where(b.side.eq('BUY'),0), s=b.q.where(b.side.eq('SELL'),0)).groupby(['ex','sym','date'])[['b','s']].sum(); bad = (w.b - w.s).abs().gt(1); print('rows', len(u), 'value cr', round((u.q*u.p).sum()/1e7), 'block days bought is not sold', bad.groupby(level=0).agg(['sum','size']).to_dict()); return w[bad]
        a = bal(key); b = bal(key + ['nth']); print('put right'); print(a[~a.index.isin(b.index)].to_string()); print('newly out'); print(b[~b.index.isin(a.index)].to_string()); print('still out'); print(b[b.index.isin(a.index)].to_string())
    tryit(a3)
