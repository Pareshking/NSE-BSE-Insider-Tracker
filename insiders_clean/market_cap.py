"""NSE's daily market-cap file (`mcap{DDMMYYYY}.csv` inside the PR zip).

VERIFIED (09 Oct 2026): present for 2025-01-15 and 2026-10-08 with the same columns: trade date, symbol,
series, name, category, face value, issue size (shares in issue that day), close, market cap = issue size x close.
That makes shares outstanding point in time for NSE-listed names; no static snapshot is needed.
The file name's case differs between years (`MCAP15012025.csv`, `mcap08102026.csv`).
"""
from __future__ import annotations

import io
import json
import re
import zipfile

import numpy as np
import pandas as pd

COLUMNS = ['date', 'symbol', 'series', 'name', 'category', 'face_value', 'issue_size', 'close', 'market_cap']
_MAP = {'trade date': 'date', 'symbol': 'symbol', 'series': 'series', 'security name': 'name', 'category': 'category',
        'face value(rs.)': 'face_value', 'issue size': 'issue_size', 'close price/paid up value(rs.)': 'close',
        'market cap(rs.)': 'market_cap'}


def mcap_member(z: zipfile.ZipFile) -> str:
    names = [n for n in z.namelist() if n.lower().startswith('mcap') and n.lower().endswith('.csv')]
    if len(names) != 1:
        raise ValueError(f'expected one mcap file in the PR zip, found {names}')
    return names[0]


def parse_mcap(body: bytes) -> pd.DataFrame:
    """Parse a PR zip or a bare mcap CSV. Raises ValueError if the layout is not the known one."""
    if body[:2] == b'PK':
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            body = z.read(mcap_member(z))
    raw = pd.read_csv(io.BytesIO(body), dtype=str, keep_default_na=False)
    raw.columns = [c.strip().lower() for c in raw.columns]
    missing = [c for c in _MAP if c not in raw.columns]
    if missing:
        raise ValueError(f'not an NSE mcap file, missing columns: {missing}')
    df = raw[list(_MAP)].rename(columns=_MAP)
    for c in ('symbol', 'series', 'name', 'category'):
        df[c] = df[c].str.strip()
    df['date'] = pd.to_datetime(df['date'].str.strip(), format='%d %b %Y', errors='coerce')
    for c in ('face_value', 'issue_size', 'close', 'market_cap'):
        df[c] = pd.to_numeric(df[c].str.strip().str.replace(',', '', regex=False).replace('', pd.NA), errors='coerce')
    return df[df['symbol'] != ''][COLUMNS].reset_index(drop=True)


# Every member of the PR zip, line by line (owner, 21 Nov 2026: nothing may exist only in raw). The zip holds the mcap
# file read above and a dozen others (bc: book closures / corporate actions, an: announcements text, pd/pr: prices,
# gl/hl/tt: gainers, highs and lows, top traded, etf, sme, corporate bonds, ...); scripts/storage_trim.py deletes the
# zips after 30 days. Each member goes to archive/nse_pr/{kind}/{YYYY-MM}.parquet, `kind` its name without the digits
# and with its extension ('bc_csv', 'an_txt', 'mcap_csv'): one row per line, `date` the session, `member` the file
# name, `line` from 0, `text` the line exactly as filed (decoded as Latin-1, which maps every byte, so nothing is
# lost), and for a CSV member the header's fields as columns (text, stripped header names; a line with more fields
# than the header keeps them in `extra_fields`). The mcap member is here too, with the columns parse_mcap leaves out.
PR_MEMBERS_KEY = 'archive/nse_pr/{kind}/{month}.parquet'
PR_MEMBERS_ID = ['date', 'member', 'line']


def pr_kind(name: str) -> str:
    base = name.rsplit('/', 1)[-1]
    stem, _, ext = base.rpartition('.')
    stem = stem if _ else base
    return re.sub(r'[^a-z_]+', '', re.sub(r'\d+', '', stem.lower())).strip('_') + (f'_{ext.lower()}' if _ else '') or 'unnamed'


def pr_members(body: bytes, day) -> dict:
    """{kind: rows} for every member of a PR zip (see above). `day` is the session the zip was fetched for."""
    import csv
    out: dict = {}
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for name in z.namelist():
            if name.endswith('/'):
                continue
            text = z.read(name).decode('latin-1')
            lines = text.split('\n')        # on newlines only, so each line comes back exactly ('\r' kept)
            if lines and lines[-1] == '':
                lines.pop()
            rows = [{'date': pd.Timestamp(day), 'member': name, 'line': i, 'text': ln} for i, ln in enumerate(lines)]
            if name.lower().endswith('.csv') and lines:
                parsed = [next(csv.reader([ln.rstrip('\r')]), []) for ln in lines]
                header = [h.strip() for h in parsed[0]]
                cols = [h if h and h not in ('date', 'member', 'line', 'text', 'extra_fields') else f'field_{i}'
                        for i, h in enumerate(header)]
                cols = [c if cols.index(c) == i else f'{c}_{i}' for i, c in enumerate(cols)]
                for r, values in zip(rows[1:], parsed[1:]):
                    r.update({c: v for c, v in zip(cols, values)})
                    if len(values) > len(cols):
                        r['extra_fields'] = json.dumps(values[len(cols):])
            frame = pd.DataFrame(rows)
            kind = pr_kind(name)
            out[kind] = pd.concat([out[kind], frame], ignore_index=True) if kind in out else frame
    return out


def validate(df: pd.DataFrame) -> dict:
    """Market cap should equal issue size x close; count rows that do not (the rows stay)."""
    ok = (df['issue_size'] * df['close'] - df['market_cap']).abs() <= 0.01 * df['market_cap'].abs() + 1
    return {'rows': int(len(df)), 'unreadable_date': int(df['date'].isna().sum()),
            'no_issue_size': int(df['issue_size'].isna().sum()), 'mcap_not_size_x_close': int((~ok & df['market_cap'].notna()).sum()),
            'listed': int((df['category'] == 'Listed').sum())}


# --- Market cap at the trade date (clean step, read only) -------------------------------------------------------

DAILY_KEY = 'marketcap/daily/nse/{month}.parquet'
READ_COLUMNS = ['date', 'symbol', 'series', 'market_cap', 'issue_size']
# Equity series, in the order a symbol's row is chosen when it prints in more than one on a day.
EQUITY_SERIES = ('EQ', 'BE', 'BZ', 'SM', 'ST', 'SZ')
# A trade takes the market cap of its own session, or of the last session before it within this many calendar
# days (a weekend, a holiday, a long Diwali break). Further back than that, or after the last day the layer holds
# (it is extended by the Price backfill workflow), there is no dated figure and the latest market cap is used.
MAX_STALE_DAYS = 10
BASES = ('trade_date', 'previous_session', 'shares_x_close', 'latest', 'none', 'filed_shares')   # filed_shares: NSE's close on the company's own later count


def daily_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    """Parsed mcap rows -> one row per symbol and date (an equity series first), market cap > 0."""
    cols = ['symbol', 'date', 'market_cap', 'issue_size']
    if df is None or df.empty:
        return pd.DataFrame(columns=cols)
    d = df[[c for c in READ_COLUMNS if c in df.columns]].copy()
    d['symbol'] = d['symbol'].astype('string').str.strip().str.upper()
    d['date'] = pd.to_datetime(d['date'], errors='coerce').dt.normalize()
    d['market_cap'] = pd.to_numeric(d['market_cap'], errors='coerce')
    d['issue_size'] = pd.to_numeric(d['issue_size'], errors='coerce') if 'issue_size' in d else np.nan
    d = d[d['symbol'].fillna('').ne('') & d['date'].notna() & (d['market_cap'] > 0)]
    series = d['series'].astype('string').str.strip().str.upper() if 'series' in d else pd.Series('', index=d.index)
    rank = {s: i for i, s in enumerate(EQUITY_SERIES)}
    d['_rank'] = [rank.get(s, len(rank)) if isinstance(s, str) else len(rank) for s in series]
    d = d.sort_values(['symbol', 'date', '_rank']).drop_duplicates(['symbol', 'date'])
    d['symbol'] = d['symbol'].astype(object)
    return d[cols].reset_index(drop=True)


def load_daily(get, months) -> tuple[pd.DataFrame | None, dict]:
    """Read `marketcap/daily/nse/{month}.parquet` through `get(key) -> bytes | None`. A missing month is listed, an
    unreadable one is listed with its error; neither stops the clean step (those rows fall back to the latest cap)."""
    frames, found, missing, unreadable = [], [], [], {}
    for m in months:
        key = DAILY_KEY.format(month=m)
        try:
            body = get(key)
            if body is None:
                missing.append(key)
                continue
            frames.append(daily_frame(pd.read_parquet(io.BytesIO(body), columns=READ_COLUMNS)))
            found.append(key)
        except Exception as e:  # noqa: BLE001 -- one bad month must not stop the clean step
            unreadable[key] = f'{type(e).__name__}: {e}'
    info = {'months_read': len(found), 'months_missing': missing, 'months_unreadable': unreadable}
    frames = [f for f in frames if len(f)]
    if not frames:
        return None, info
    daily = daily_frame(pd.concat(frames, ignore_index=True))
    info.update(sessions=int(daily['date'].nunique()), first=str(daily['date'].min().date()),
                last=str(daily['date'].max().date()))
    return daily, info


def at_trade_date(symbols: pd.Series, days: pd.Series, daily: pd.DataFrame | None, latest: pd.Series,
                  fallback_symbols: pd.Series | None = None) -> pd.DataFrame:
    """Per row: `market_cap_at_trade` = NSE's market cap of that symbol on `days` (as of: the session itself, else
    the last one before it within MAX_STALE_DAYS), `market_cap_date` (the session used) and `market_cap_basis`
    (BASES). `fallback_symbols` is tried where `symbols` finds no dated figure (a symbol renamed since the trade).
    With no dated figure the row takes `latest` (basis 'latest'), or nothing ('none'). `shares_at_trade`: the shares in issue in
    the same file, kept only for the trade's own session (a split between two sessions changes the count, not the market cap)."""
    idx = symbols.index
    out = pd.DataFrame({'market_cap_at_trade': np.nan, 'market_cap_date': pd.NaT, 'shares_at_trade': np.nan}, index=idx)
    day = pd.to_datetime(days, errors='coerce').dt.normalize()
    if daily is not None and not daily.empty:
        if 'issue_size' not in daily:
            daily = daily.assign(issue_size=np.nan)
        right = daily.rename(columns={'date': '_mdate'})[['symbol', '_mdate', 'market_cap', 'issue_size']].sort_values('_mdate')
        for syms in (symbols, fallback_symbols):
            if syms is None:
                continue
            todo = out['market_cap_at_trade'].isna().to_numpy()
            s = syms.astype('string').str.strip().str.upper()
            left = pd.DataFrame({'symbol': s.to_numpy(), '_day': day.to_numpy(), '_i': np.arange(len(idx))})[todo]
            left = left.dropna(subset=['symbol', '_day'])
            if left.empty:
                continue
            left['symbol'] = left['symbol'].astype(object)
            hit = pd.merge_asof(left.sort_values('_day'), right, left_on='_day', right_on='_mdate', by='symbol',
                                direction='backward', tolerance=pd.Timedelta(days=MAX_STALE_DAYS))
            hit = hit.dropna(subset=['market_cap'])
            rows = idx[hit['_i'].to_numpy()]
            out.loc[rows, 'market_cap_at_trade'] = hit['market_cap'].to_numpy()
            out.loc[rows, 'market_cap_date'] = hit['_mdate'].to_numpy()
            out.loc[rows, 'shares_at_trade'] = hit['issue_size'].to_numpy()
    dated = out['market_cap_at_trade'].notna().to_numpy()
    same_day = (out['market_cap_date'] == day).to_numpy()
    out['shares_at_trade'] = out['shares_at_trade'].where(same_day & (out['shares_at_trade'] > 0).to_numpy())
    lat = pd.to_numeric(latest, errors='coerce')
    lat = lat.where(lat > 0)
    use_latest = ~dated & lat.notna().to_numpy()
    out.loc[use_latest, 'market_cap_at_trade'] = lat[use_latest]
    out['market_cap_basis'] = np.select([dated & same_day, dated, use_latest],
                                        ['trade_date', 'previous_session', 'latest'], 'none')
    return out


def share_of_company(quantity: pd.Series, value: pd.Series, at: pd.DataFrame, counted: pd.Series | None = None) -> pd.Series:
    """% of the company traded: shares over the shares in issue that day; where that count is not known, rupees over the market cap.
    Rupees are at the deal's own price and the market cap at the day's close, so a deal away from the close read wrong
    (Raghav Productivity, 23 Dec 2026: 3.23% of the shares sold at 1,720 against a close of 2,000 showed as 2.78%). The share count is
    used only where the trade's price is within half to twice that day's close, so a mistyped quantity cannot make a share; or
    where `counted` is true, the filing's own holding before and after confirming the shares: a gift or a transfer has no price of its own (TBZ,
    30 Oct 2026: 50.06% of the company passed at 209 and showed as 17.2%; Jyothy Labs' gift of 39.1% showed 0)."""
    by_value = (value / at['market_cap_at_trade'] * 100).where(at['market_cap_at_trade'] > 0)
    n = pd.to_numeric(at['shares_at_trade'], errors='coerce') if 'shares_at_trade' in at else pd.Series(np.nan, index=at.index)
    q = pd.to_numeric(quantity, errors='coerce')
    against_close = (value / q) / (at['market_cap_at_trade'] / n)
    sure = against_close.between(0.5, 2.0) | (counted.fillna(False).astype(bool) & (q <= n) if counted is not None else False)
    return (q / n * 100).where((n > 0) & (q > 0) & sure, by_value)


# --- Market cap at the trade date for a company NSE does not list (BSE-only), from shares and the BSE close ----------

BSE_PRICE_KEY = 'prices/daily/bse/{month}.parquet'


def split_steps(actions: pd.DataFrame | None) -> pd.DataFrame:
    """The filed splits and bonuses as (line, ex_date, times): a share count before `ex_date` is multiplied by `times`. `line` is the
    ISIN's first nine characters (company and class), as a split gives a new ISIN. One step filed with both exchanges counts once."""
    from .adjust import expected_factors
    e = expected_factors(actions)
    e = e[e['split_bonus'].astype(bool) & (e['expected'] > 0)] if len(e) else e
    if not len(e):
        return pd.DataFrame(columns=['line', 'ex_date', 'times'])
    out = pd.DataFrame({'line': e['isin'].astype(str).str[:9], 'ex_date': e['ex_date'], 'times': (1 / e['expected']).round(6)})
    return out.drop_duplicates().reset_index(drop=True)


def grown(isins: pd.Series, counted: pd.Series, day: pd.Series, steps: pd.DataFrame | None) -> np.ndarray:
    """Per row, what a share count taken on `counted` is multiplied by to be `day`'s: the splits and bonuses with an ex-date after the
    one and on or before the other (data panel, 28 Dec 2026: Galaxy Agrico's 63.8 lakh shares of 20 Nov read as 40.15% of the company
    over the count before its split; 4.02% is right)."""
    out = pd.Series(1.0, index=range(len(isins)))
    if steps is None or steps.empty or not len(out):
        return out.to_numpy()
    left = pd.DataFrame({'line': isins.astype(str).str[:9].to_numpy(), '_from': pd.to_datetime(counted).to_numpy(),
                         '_to': pd.to_datetime(day).to_numpy(), '_i': out.index})
    x = left.merge(steps, on='line')
    x = x[(x['ex_date'] > x['_from']) & (x['ex_date'] <= x['_to'])]
    by = x.groupby('_i')['times'].prod()
    out.loc[by.index] = by
    return out.to_numpy()


def counted_after(shares: pd.DataFrame, steps: pd.DataFrame | None, days: int = 100) -> pd.DataFrame:
    """Share counts filed on or after a split or bonus that are still the count before it, put on the new basis (Gujarat Inject, Triton Valves,
    IRB): the filing equals the last one before the ex-date to 2%, and a later filing shows the step (a step no later filing shows is left)."""
    if shares is None or shares.empty or steps is None or steps.empty:
        return shares
    out = shares.reset_index(drop=True)
    out['total_shares'] = out['total_shares'].astype(float)
    line = out['isin'].astype(str).str[:9]
    for s in steps[steps['line'].isin(set(line)) & ~steps['times'].between(0.95, 1.05)].itertuples():
        g = out[line.eq(s.line)].sort_values('quarter_end')
        before, after = g[g['quarter_end'] < s.ex_date], g[g['quarter_end'] >= s.ex_date]
        if before.empty or after.empty:
            continue
        r = after['total_shares'] / before['total_shares'].iloc[-1]
        old = r.between(0.98, 1.02) & (after['quarter_end'] <= s.ex_date + pd.Timedelta(days=days))
        moved = (r / s.times).between(0.85, 1.15)
        if old.any() and moved.any() and after.loc[moved, 'quarter_end'].min() > after.loc[old, 'quarter_end'].max():
            out.loc[old.index[old], 'total_shares'] *= s.times
    return out


FAR = 1.5     # a filed count this many times the one the company's own earnings per share are worked on is not believed


def counted_by_results(shares: pd.DataFrame, results: pd.DataFrame | None, steps: pd.DataFrame | None, caps: pd.DataFrame | None, closes: pd.DataFrame | None) -> pd.DataFrame:
    """Share counts a shareholding filing gives that the company's own results deny, put on the results' count (`by_results`). HMT files 120.4
    crore shares every quarter; its loss of Rs 57.62 Cr is Rs 1.62 a share, so 35.6 crore (its equity capital is Rs 356 Cr; owner's finding, 29 Dec
    2026: the site said Rs 6,140 Cr, right is about 1,797). Only where three quarters' owners' profit / earnings per share (50 paise or more) agree
    to 5%, there is no split or bonus, the filed count of those quarters is FAR times that, and neither exchange's own size agrees with the filing
    (`caps`: isin, nse_market_cap, bse_market_cap): one source against three. Counts filed for a later day (a new issue) are left."""
    if any(x is None or x.empty for x in (shares, results, caps, closes)) or 'quarter_eps_basic' not in results:
        return shares
    n = lambda c, d=results: pd.to_numeric(d[c], errors='coerce').astype(float) if c in d else pd.Series(float('nan'), index=d.index)  # noqa: E731
    r = pd.DataFrame({'isin': results['isin'], 'end': pd.to_datetime(results['period_end'], errors='coerce'),
                      'n': n('quarter_profit_owners').fillna(n('quarter_profit')) / n('quarter_eps_basic').where(lambda x: x.abs().ge(.5))})
    if 'superseded' in results:
        r = r[~results['superseded'].astype('boolean').fillna(False).astype(bool)]
    r = r[r['n'].gt(0) & r['end'].notna()]
    r = r[r['end'] >= r['end'].max() - pd.Timedelta(days=400)]
    g = r.groupby('isin').agg(n=('n', 'median'), low=('n', 'min'), high=('n', 'max'), quarters=('end', 'nunique'), first=('end', 'min'), last=('end', 'max'))
    g = g[g['quarters'].ge(3) & g['high'].le(1.05 * g['n']) & g['low'].ge(.95 * g['n'])]
    if steps is not None and len(steps):
        g = g[~g.index.str[:9].isin(set(steps['line']))]
    price = closes.sort_values('date').drop_duplicates('isin', keep='last').set_index('isin')['close']
    own = caps.drop_duplicates('isin').set_index('isin')
    out = shares.reset_index(drop=True).assign(by_results=False)
    out['total_shares'] = out['total_shares'].astype(float)
    day = out['quarter_end']
    of = lambda c: out['isin'].map(g[c])  # noqa: E731
    denied = out['total_shares'].ge(FAR * of('n')) & day.ge(of('first') - pd.Timedelta(days=100)) & day.le(of('last') + pd.Timedelta(days=15))
    for c in ('nse_market_cap', 'bse_market_cap'):
        times = out['total_shares'] * out['isin'].map(price) / out['isin'].map(n(c, own))
        denied &= ~times.between(1 / 1.15, 1.15) & times.notna()
    out.loc[denied, 'total_shares'], out.loc[denied, 'by_results'] = of('n')[denied], True
    return out


def shares_frame(*tables) -> pd.DataFrame:
    """Shares in issue by ISIN and quarter end, from shareholding tables (`total_shares` of each filing's XBRL)."""
    parts = [t[['isin', 'quarter_end', 'total_shares']] for t in tables
             if t is not None and not t.empty and {'isin', 'quarter_end', 'total_shares'} <= set(t.columns)]
    if not parts:
        return pd.DataFrame(columns=['isin', 'quarter_end', 'total_shares'])
    d = pd.concat(parts, ignore_index=True)
    d = d.assign(quarter_end=pd.to_datetime(d['quarter_end'], errors='coerce').dt.normalize(),
                 total_shares=pd.to_numeric(d['total_shares'], errors='coerce'))
    d = d[d['isin'].notna() & d['quarter_end'].notna() & (d['total_shares'] > 0)]
    return d.sort_values('quarter_end').drop_duplicates(['isin', 'quarter_end'], keep='last').reset_index(drop=True)


def load_bse_closes(get, months) -> tuple[pd.DataFrame | None, dict]:
    """BSE's printed close per ISIN and session from the price layer (`prices/daily/bse/YYYY-MM.parquet`), read only. A
    missing or unreadable month is listed; those days have no close."""
    frames, found, missing, unreadable = [], 0, [], {}
    for m in months:
        key = BSE_PRICE_KEY.format(month=m)
        try:
            body = get(key)
            if body is None:
                missing.append(key)
                continue
            f = pd.read_parquet(io.BytesIO(body), columns=['date', 'isin', 'close'])
            frames.append(f)
            found += 1
        except Exception as e:  # noqa: BLE001 -- one bad month must not stop the clean step
            unreadable[key] = f'{type(e).__name__}: {e}'
    info = {'months_read': found, 'months_missing': missing, 'months_unreadable': unreadable}
    if not frames:
        return None, info
    d = pd.concat(frames, ignore_index=True)
    d = d.assign(date=pd.to_datetime(d['date'], errors='coerce').dt.normalize(), close=pd.to_numeric(d['close'], errors='coerce'))
    d = d[d['isin'].notna() & d['date'].notna() & (d['close'] > 0)]
    d = d.sort_values('date').drop_duplicates(['isin', 'date'], keep='last').reset_index(drop=True)
    info.update(rows=int(len(d)), last=str(d['date'].max().date()) if len(d) else None)
    return d, info


def from_shares(at: pd.DataFrame, isins: pd.Series, days: pd.Series, shares: pd.DataFrame | None,
                closes: pd.DataFrame | None, only: pd.Series | None = None, steps: pd.DataFrame | None = None) -> pd.DataFrame:
    """Fill `at` (from at_trade_date) for the rows (those in `only`, when given) that have no dated NSE figure, a company on BSE alone or
    one NSE listed later (John Cockerill, SpiceJet): shares in issue at the latest
    quarter end on or before the trade day x the BSE close of that day (or of the last session before it within
    MAX_STALE_DAYS). `market_cap_date` is the session of the close and the basis 'shares_x_close'. The shares are the
    quarter's, multiplied by a split or bonus since (`steps`, split_steps); another issue since then is not in them. A row without both inputs keeps what it had."""
    if shares is None or shares.empty or closes is None or closes.empty:
        return at
    from .day_range import on_todays_isin
    closes = on_todays_isin(closes, isins).drop_duplicates(['isin', 'date'], keep='last')
    out = at.copy()
    day = pd.to_datetime(days, errors='coerce').dt.normalize()
    todo = (out['market_cap_basis'].isin(['latest', 'none']).to_numpy() & (True if only is None else only.to_numpy()) & isins.notna().to_numpy() & day.notna().to_numpy())
    if not todo.any():
        return out
    left = pd.DataFrame({'isin': isins.to_numpy(), '_day': day.to_numpy(), '_i': np.arange(len(out))})[todo]
    left = left.sort_values('_day')
    sh = pd.merge_asof(left, shares.rename(columns={'quarter_end': '_q'})[['isin', '_q', 'total_shares']].dropna().sort_values('_q'),
                       left_on='_day', right_on='_q', by='isin', direction='backward')
    px = pd.merge_asof(sh.sort_values('_day'), closes.rename(columns={'date': '_cdate'}).sort_values('_cdate'),
                       left_on='_day', right_on='_cdate', by='isin', direction='backward',
                       tolerance=pd.Timedelta(days=MAX_STALE_DAYS))
    px = px.dropna(subset=['total_shares', 'close'])
    px['total_shares'] = px['total_shares'] * grown(px['isin'], px['_q'], px['_day'], steps)
    rows = out.index[px['_i'].to_numpy()]
    out.loc[rows, 'market_cap_at_trade'] = (px['total_shares'] * px['close']).to_numpy()
    out.loc[rows, 'market_cap_date'] = px['_cdate'].to_numpy()
    out.loc[rows, 'shares_at_trade'] = px['total_shares'].to_numpy()
    out.loc[rows, 'market_cap_basis'] = 'shares_x_close'
    return out


FILED_AHEAD = (1.15, 5.0)      # the company's own count over NSE's: below, the usual lag of a small issue; above, a slip in one of them
SPLIT_LIKE = (1.2, 1.25, 1.5, 2.0, 3.0, 4.0, 5.0)


def filed_ahead(at: pd.DataFrame, isins: pd.Series, days: pd.Series, shares: pd.DataFrame | None, steps: pd.DataFrame | None = None) -> pd.DataFrame:
    """NSE's file counts the shares listed on NSE. Where the company's own filing of a quarter end on or before the trade day counts over 15% more
    (shares issued in a merger and not listed yet: Aster DM, 19 Aug 2026, a deal of 6.7% of the company read as 11.2%), that count is used
    and the market cap grows with it. A gap that looks like a split or a bonus nobody listed is left alone."""
    if shares is None or shares.empty or 'shares_at_trade' not in at:
        return at
    out = at.copy()
    nse = pd.to_numeric(out['shares_at_trade'], errors='coerce')
    day = pd.to_datetime(days, errors='coerce').dt.normalize()
    todo = (out['market_cap_basis'].eq('trade_date') & nse.gt(0)).to_numpy() & isins.notna().to_numpy() & day.notna().to_numpy()
    if not todo.any():
        return out
    left = pd.DataFrame({'isin': isins.to_numpy(), '_day': day.astype('datetime64[ns]').to_numpy(), '_i': np.arange(len(out)), '_nse': nse.to_numpy()})[todo].sort_values('_day')
    q = shares.rename(columns={'quarter_end': '_q'})[['isin', '_q', 'total_shares']].dropna()
    m = pd.merge_asof(left, q.assign(_q=q['_q'].astype('datetime64[ns]')).sort_values('_q'),
                      left_on='_day', right_on='_q', by='isin', direction='backward').dropna(subset=['total_shares'])
    if m.empty:
        return out
    filed = m['total_shares'] * grown(m['isin'], m['_q'], m['_day'], steps)
    r = filed / m['_nse']
    like = pd.concat([(r / x - 1).abs().lt(0.01) for x in SPLIT_LIKE], axis=1).any(axis=1)
    # over five times: only a count two filings give (Indiabulls, Dec 2025: 232 crore shares after its merger, 10 crore on NSE's file)
    by = shares.groupby('isin')['total_shares'].agg(list)
    twice = pd.Series([sum(abs(x / n - 1) <= .05 for x in by.get(i, [])) >= 2 for i, n in zip(m['isin'], m['total_shares'])], index=m.index, dtype=bool)
    use = (r.between(*FILED_AHEAD) | r.gt(FILED_AHEAD[1]) & twice) & ~like
    rows = out.index[m.loc[use, '_i'].to_numpy()]
    out.loc[rows, 'shares_at_trade'] = filed[use].to_numpy()
    out.loc[rows, 'market_cap_at_trade'] = pd.to_numeric(out.loc[rows, 'market_cap_at_trade'], errors='coerce').to_numpy() * r[use].to_numpy()
    out.loc[rows, 'market_cap_basis'] = 'filed_shares'
    return out
