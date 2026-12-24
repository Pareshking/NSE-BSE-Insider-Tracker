"""Periods of the charts that carry their own period tabs (owner, 24 Dec 2026: "Can we have 1D, 1W, Month, quarter, YTD
views"): pure functions, no Streamlit. The tabs themselves are `ui/dates.period_tabs`.

The tabs follow each source's release (owner, 24 Dec 2026: "Keep monthly for such cases, our charts should be based on
source data release or structure"), so a source is cut only as fine as it is published:
  * NSDL's sector report is one figure per fortnight: no day or week; the page opens on a month (two reports);
  * NSDL, SEBI and NSE flows are daily, so they group by day, week, month or quarter;
  * fund portfolios are month-ends, shareholding patterns quarter ends.
A period the data does not reach back over is not offered, and a gap inside one is counted and named, never filled.
"""
from __future__ import annotations

import pandas as pd
from ui import dates

# ---- NSDL's fortnights, by sector ---------------------------------------------------------------------------------

SECTOR_PERIODS = {'fn': 'Fortnight', '1m': '1M', '3m': '3M', '6m': '6M', 'ytd': 'YTD', '1y': '1Y'}
SECTOR_DEFAULT = '1m'   # the page opens on a month; the latest report alone when only one is held
_FORTNIGHTS = {'fn': 1, '1m': 2, '3m': 6, '6m': 12, '1y': 24}


def fortnight_ends(last, code: str) -> list[pd.Timestamp]:
    """The fortnight ends (the 15th and the month-end) a period holds, up to `last`, oldest first. YTD: from 1 January."""
    last = pd.Timestamp(last).normalize()
    n = _FORTNIGHTS.get(code) or (last.month - 1) * 2 + (1 if last.day <= 15 else 2)
    out, d = [], last
    for _ in range(n):
        out.append(d)
        d = d.replace(day=1) - pd.Timedelta(days=1) if d.day <= 15 else d.replace(day=15)
    return out[::-1]


def _sector_rows(df: pd.DataFrame | None) -> pd.DataFrame:
    """One row per fortnight and sector (Grand Total out), `net` as the next fortnight's report restates it where that
    report is held: NSDL prints the previous fortnight again, revised, beside the new one."""
    if df is None or df.empty or not {'fortnight_end', 'sector', 'net_equity_cr'} <= set(df.columns):
        return pd.DataFrame(columns=['end', 'sector', 'net'])
    f = df.assign(end=pd.to_datetime(df['fortnight_end'], errors='coerce').dt.normalize(),
                  sector=df['sector'].astype(str).str.strip(), net=pd.to_numeric(df['net_equity_cr'], errors='coerce'))
    f = f[f['end'].notna() & ~f['sector'].str.lower().eq('grand total')].drop_duplicates(['end', 'sector'], keep='last')
    if {'prev_period_end', 'prev_net_equity_cr'} <= set(f.columns):
        p = pd.DataFrame({'end': pd.to_datetime(f['prev_period_end'], errors='coerce').dt.normalize(), 'sector': f['sector'],
                          'restated': pd.to_numeric(f['prev_net_equity_cr'], errors='coerce')}).dropna()
        f = f.merge(p.drop_duplicates(['end', 'sector'], keep='last'), on=['end', 'sector'], how='left')
        f['net'] = f['restated'].fillna(f['net'])
    return f[['end', 'sector', 'net']].dropna(subset=['net']).reset_index(drop=True)


def sector_periods(df: pd.DataFrame | None) -> dict:
    """{code: label} of the periods the stored fortnights reach back over."""
    f = _sector_rows(df)
    if f.empty:
        return {}
    first, last = f['end'].min(), f['end'].max()
    return {c: t for c, t in SECTOR_PERIODS.items() if fortnight_ends(last, c)[0] >= first}


def sector_window(df: pd.DataFrame | None, code: str = 'fn') -> dict | None:
    """Net FPI equity by sector over a period: `x` (sector, net_equity_cr; largest buying first), `start`, `end`, `held`
    of `n` fortnights and the `missing` ones. None with no rows."""
    f = _sector_rows(df)
    if f.empty:
        return None
    ends = fortnight_ends(f['end'].max(), code)
    w = f[f['end'].isin(ends)]
    have = set(w['end'])
    x = (w.groupby('sector', as_index=False)['net'].sum().rename(columns={'net': 'net_equity_cr'})
         .sort_values('net_equity_cr', ascending=False, kind='stable').reset_index(drop=True))
    first = ends[0]
    return {'x': x, 'start': first.replace(day=1 if first.day <= 15 else 16), 'end': ends[-1], 'n': len(ends), 'held': len(have),
            'missing': [d for d in ends if d not in have]}


def span_text(start, end) -> str:
    """'01 Dec to 15 Dec 2026'; both years when they differ."""
    a, b = pd.Timestamp(start), pd.Timestamp(end)
    return f'{a:%d %b} to {b:%d %b %Y}' if a.year == b.year else f'{a:%d %b %Y} to {b:%d %b %Y}'


def sector_span(w: dict) -> str:
    """The dates a sector period covers, how many fortnights are added up, and any not held."""
    s = span_text(w['start'], w['end'])
    if w['n'] > 1:
        s += f', {w["held"]} fortnights added up'
    if w['missing']:
        s += f'; {len(w["missing"])} of {w["n"]} not held (to {", ".join(f"{d:%d %b %Y}" for d in w["missing"])})'
    return s


# ---- Daily flows, grouped ------------------------------------------------------------------------------------------

GRAINS = {'day': 'Daily', 'week': 'Weekly', 'month': 'Monthly', 'quarter': 'Quarterly'}
GRAIN_BARS = {'day': 20, 'week': 13, 'month': 12, 'quarter': 8}
_FREQ = {'day': 'D', 'week': 'W-SUN', 'month': 'M', 'quarter': 'Q'}   # weeks run Monday to Sunday


def bucket_label(start, grain: str) -> str:
    """The name under a bar: '23 Dec' (a day, or the Monday a week starts), 'Dec 26', 'Oct–Dec 26'."""
    t = pd.Timestamp(start)
    if grain in ('day', 'week'):
        return f'{t:%d %b}'
    return f'{t:%b %y}' if grain == 'month' else f'{t:%b}–{t + pd.DateOffset(months=2):%b %y}'


def when_text(start, grain: str) -> str:
    """The latest bucket in words: 'on 23 Dec', 'in the week from 21 Dec so far', 'in December so far'."""
    t = pd.Timestamp(start)
    return {'day': f'on {t:%d %b}', 'week': f'in the week from {t:%d %b} so far', 'month': f'in {t:%B} so far',
            'quarter': f'in {bucket_label(t, "quarter")} so far'}[grain]


def flow_buckets(days: pd.DataFrame | None, grain: str = 'month') -> pd.DataFrame:
    """Daily rows (date, net_cr) summed per bucket, oldest first: `start`, `net_cr`, `days` reported, `first` and `last`
    day, `label`, and `part`: the bucket the data starts inside, so it holds only the rest of its period."""
    if days is None or days.empty:
        return pd.DataFrame(columns=['start', 'net_cr', 'days', 'first', 'last', 'label', 'part'])
    d = pd.to_datetime(days['date'])
    g = days.assign(start=d.dt.to_period(_FREQ[grain]).dt.start_time, date=d).groupby('start', as_index=False)
    out = g.agg(net_cr=('net_cr', 'sum'), days=('date', 'nunique'), first=('date', 'min'), last=('date', 'max'))
    return out.assign(label=out['start'].map(lambda t: bucket_label(t, grain)),
                      part=out['start'].eq(out['start'].min()) & (part_first(days, out.head(1)) is not None))


def cut_buckets(parts: pd.DataFrame, grain: str) -> pd.DataFrame:
    """The last GRAIN_BARS buckets over every series together, in date order (the chart's axis follows the rows)."""
    keep = sorted(parts['start'].unique())[-GRAIN_BARS[grain]:]
    return parts[parts['start'].isin(keep)].sort_values('start', kind='stable').reset_index(drop=True)


def part_first(days: pd.DataFrame, shown: pd.DataFrame) -> pd.Timestamp | None:
    """The first day held when the first bar shown starts before it (that bar is part of a period), else None."""
    if days is None or days.empty or shown.empty:
        return None
    first = pd.Timestamp(days['date'].min())
    # a bucket that opens on a weekend or a holiday is whole: only a gap longer than that is said
    return first if first - pd.Timestamp(shown['start'].min()) > pd.Timedelta(days=5) else None


def part_note(shown: pd.DataFrame, grain: str) -> str:
    """The key to the chart's pale bars (dashboard.flows_chart), '' when none is shown."""
    return f'A pale, outlined bar holds only part of its {grain}, from where the data starts. ' if len(shown) and shown['part'].any() else ''


NET_PERIODS = {'day': '1D', '1w': '1W', '1m': '1M', '3m': '3M', '6m': '6M', 'ytd': 'YTD', '1y': '1Y'}


def period_nets(days: pd.DataFrame | None) -> list[dict]:
    """Net over each period ending on the last day held (`label`, `net_cr`, `start`, `end`, `days` reported), shortest
    first. A period that starts before the data does is left out: it would be a shorter one under a longer name."""
    if days is None or days.empty:
        return []
    d = pd.to_datetime(days['date']).dt.normalize()
    first, last = d.min(), d.max()
    out = []
    for code, label in NET_PERIODS.items():
        start = pd.Timestamp(dates.preset_range(code, '1990-01-01', last)[0])
        if start < first - pd.Timedelta(days=5):
            continue
        w = days[(d >= start) & (d <= last)]
        out.append({'code': code, 'label': label, 'net_cr': float(w['net_cr'].sum()), 'start': start, 'end': last,
                    'days': int(d[w.index].nunique())})
    return out


# ---- Fund month-ends ------------------------------------------------------------------------------------------------

def fund_window(s: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    """One row per stock over several month-ends: `active_net_cr` added up, and the months it was net bought and sold.
    Houses are not added up across months: one house buying three months running is one house. `s`: the dashboard's
    `mf_kind` rows. The frame reads like one month of `mf_stock_month` (month: the last of `months`)."""
    cols = ['isin', 'name', 'month', 'active_net_cr', 'months_bought', 'months_sold']
    if s is None or s.empty or not months:
        return pd.DataFrame(columns=cols)
    x = s[s['month'].isin(months)].sort_values('month')
    x = x.assign(active_net_cr=pd.to_numeric(x['active_net_cr'], errors='coerce'))
    x = x.assign(_b=x['active_net_cr'].gt(0), _s=x['active_net_cr'].lt(0))
    g = x.groupby('isin', sort=False)
    out = pd.DataFrame({'name': g['name'].last(), 'active_net_cr': g['active_net_cr'].sum(min_count=1),
                        'months_bought': g['_b'].sum().astype(int), 'months_sold': g['_s'].sum().astype(int)}).reset_index()
    return out.assign(month=max(months))[cols]


# ---- Shareholding quarters --------------------------------------------------------------------------------------------

HOLDING_PERIODS = {1: 'Quarter', 2: '2 quarters', 4: '1 year'}


def quarter_back(quarter, n: int) -> pd.Timestamp:
    return (pd.Period(pd.Timestamp(quarter), 'Q') - n).end_time.normalize()


def holding_moves(mv: pd.DataFrame, sh: pd.DataFrame | None, quarter, n: int) -> pd.DataFrame:
    """`fpi_logic.movers` rows with the change measured from the quarter end `n` quarters before `quarter`: the filed FPI %
    then, against the snapshot's now, both as filed (a percentage, so a split or bonus does not move it). A company with
    no FPI figure at that quarter end is left out, not read as zero. n = 1 is `mv` itself."""
    if n <= 1 or mv is None or mv.empty:
        return mv
    if sh is None or sh.empty or not {'isin', 'quarter_end', 'fpi_pct'} <= set(sh.columns):
        return mv.iloc[0:0]
    q = pd.to_datetime(sh['quarter_end'], errors='coerce').dt.normalize()
    then = sh.assign(_p=pd.to_numeric(sh['fpi_pct'], errors='coerce'))[q.eq(quarter_back(quarter, n))].dropna(subset=['isin', '_p'])
    then = then.drop_duplicates('isin', keep='last').set_index('isin')['_p']
    out = mv.assign(fpi_change_pts=mv['fpi'] - mv['isin'].map(then)).dropna(subset=['fpi_change_pts'])
    return out.assign(approx_cr=out['fpi_change_pts'] / 100 * out['market_cap'] / 1e7).reset_index(drop=True)


def holding_periods(mv: pd.DataFrame, sh: pd.DataFrame | None, quarter, share: float = 0.5) -> dict:
    """{n: label} of the holding periods at least `share` of the companies compared last quarter have a figure for."""
    if mv is None or mv.empty:
        return {1: HOLDING_PERIODS[1]}
    return {n: t for n, t in HOLDING_PERIODS.items() if n == 1 or len(holding_moves(mv, sh, quarter, n)) >= share * len(mv)}
